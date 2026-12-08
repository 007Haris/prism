#!/usr/bin/env python3
"""Prism: make videos from Claude Code.

Python 3.8+ standard library, plus ffmpeg and Chrome/Chromium. No npm.
  render  HTML scene (three.js, canvas, SVG, GSAP...) -> MP4, frame-exact via Chrome DevTools
  voice   voiceover with Kokoro, a local voice model (no API key)
  music   generated music bed by mood (no API key)
  build   storyboard JSON -> finished video (voice, captions, music, transitions)
  review  contact sheet + checks (black frames, silence, clipping)
"""
import argparse
import base64
import hashlib
import json
import math
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from functools import lru_cache, partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

FORMATS = {"youtube": (1920, 1080), "shorts": (1080, 1920), "square": (1080, 1080),
           "portrait": (1080, 1350), "4k": (3840, 2160), "dci": (4096, 2160)}
TRANSITIONS = ["fade", "dissolve", "wipeleft", "wiperight", "slideleft", "slideup", "circleopen",
               "radial", "smoothleft", "zoomin", "fadeblack", "fadewhite"]
MOODS = ["calm", "upbeat", "tense", "dreamy", "epic", "sad", "mystery"]
AUDIO = Path(__file__).resolve().with_name("audio.py")
PRISM_HOME = Path(os.environ.get("PRISM_HOME", Path.home() / ".prism"))
# Final videos land here; previews, contact sheets and caches go to the temp dir.
OUT_DIR = Path(os.environ.get("PRISM_OUT_DIR", Path.home() / "Prism-Production"))
SCRATCH = Path(tempfile.gettempdir()) / "prism"


# ---------------------------------------------------------------- basics

def die(msg, code=1):
    print(f"prism: {msg}", file=sys.stderr)
    sys.exit(code)


def warn(msg):
    print(f"prism: warning: {msg}", file=sys.stderr)


def note(msg):
    print(f"prism: {msg}", file=sys.stderr, flush=True)


def need(tool):
    return shutil.which(tool) or die(f"{tool} not found. Install ffmpeg (Fedora: sudo dnf install ffmpeg-free, "
                                     f"Ubuntu: sudo apt install ffmpeg, macOS: brew install ffmpeg).", 2)


def lowprio():
    """Child processes run at nice 10 so the desktop stays responsive while rendering."""
    if hasattr(os, "nice"):
        os.nice(10)


def cpu_temp():
    """Hottest thermal zone in degrees C, or None where the OS doesn't expose it (macOS, Windows)."""
    temps = []
    for z in Path("/sys/class/thermal").glob("thermal_zone*/temp"):
        try:
            temps.append(int(z.read_text()) / 1000)
        except (OSError, ValueError):
            pass
    return max(temps) if temps else None


def cool_down(hot=float(os.environ.get("PRISM_MAX_TEMP", 85)), ok=None):
    """Pause before starting more work while the CPU is above `hot` C, until it drops 10 C."""
    t = cpu_temp()
    if t is None or t < hot:
        return
    note(f"CPU at {t:.0f} C, pausing until it cools")
    while (t := cpu_temp()) is not None and t > (ok or hot - 10):
        time.sleep(3)


def hw(args):
    """h264_vaapi encodes GPU frames: open the Intel GPU and upload the finished video at the end of the filters."""
    args = [str(a) for a in args]
    if "h264_vaapi" not in args:
        return args
    up = "format=nv12,hwupload"
    if "-vf" in args:
        args[args.index("-vf") + 1] += "," + up
    elif "-filter_complex" in args:
        i = args.index("-map") + 1  # the first -map is the video stream in every Prism call
        label = args[i] if args[i].startswith("[") else f"[{args[i]}]"
        args[args.index("-filter_complex") + 1] += f";{label}{up}[hwv]"
        args[i] = "[hwv]"
    else:
        args[-1:-1] = ["-vf", up]
    return ["-vaapi_device", VAAPI_DEV, *args]


def ff(*args, cwd=None):
    p = subprocess.run([need("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", *hw(args)],
                       capture_output=True, cwd=cwd)
    if p.returncode:
        die(f"ffmpeg failed ({p.returncode}): {p.stderr.decode('utf-8', 'replace').strip()}")


@lru_cache(None)
def ff_has(kind, name):
    out = subprocess.run([need("ffmpeg"), "-hide_banner", f"-{kind}"], capture_output=True, text=True).stdout
    return re.search(rf"^\s*\S+\s+{re.escape(name)}\s", out, re.M) is not None


@lru_cache(None)
def vcodec():
    env = os.environ.get("PRISM_VCODEC")
    if env:
        return tuple(env.split())
    if vaapi_ok():
        return VAAPI
    if ff_has("encoders", "libx264"):
        return ("-c:v", "libx264", "-preset", "medium", "-crf", "18")
    if ff_has("encoders", "libopenh264"):
        return ("-c:v", "libopenh264", "-b:v", "12M")
    return ("-c:v", "mpeg4", "-q:v", "2")


VAAPI_DEV = os.environ.get("PRISM_VAAPI_DEVICE", "/dev/dri/renderD128")
# low-power fixed-function encoder on the Intel GPU: ~2.6x faster than CPU H.264 and ~3x less CPU, same SSIM
VAAPI = ("-c:v", "h264_vaapi", "-low_power", "1", "-rc_mode", "CQP", "-qp", "20")


@lru_cache(None)
def vaapi_ok():
    """True if the Intel GPU really encodes H.264 here (needs intel-media-driver); PRISM_HWENC=0 turns it off."""
    if os.environ.get("PRISM_HWENC") == "0" or not os.path.exists(VAAPI_DEV) or not ff_has("encoders", "h264_vaapi"):
        return False
    p = subprocess.run([need("ffmpeg"), "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                        "color=c=black:s=256x256:d=0.2", *hw([*VAAPI, "-f", "null", "-"])],
                       capture_output=True, timeout=30)
    return p.returncode == 0


def venc():
    pix = [] if vcodec()[1] == "h264_vaapi" else ["-pix_fmt", "yuv420p"]
    return [*vcodec(), *pix, "-movflags", "+faststart"]


def scene_enc():
    """Intermediate scene renders are re-encoded at assembly, so use a fast, near-lossless, 2-thread encode."""
    if not os.environ.get("PRISM_VCODEC") and ff_has("encoders", "libx264"):
        return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-threads", "2", "-pix_fmt", "yuv420p"]
    return venc()


AENC = ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]


def probe(path):
    p = subprocess.run([need("ffprobe"), "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                        str(path)], capture_output=True, text=True)
    if p.returncode:
        die(f"ffprobe failed on {path}: {p.stderr.strip()}")
    d = json.loads(p.stdout)
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), None)
    num, _, den = ((v or {}).get("avg_frame_rate") or "0/1").partition("/")
    fps = float(num) / float(den) if den and float(den) else 0.0
    return {"duration": float(d.get("format", {}).get("duration") or 0), "width": v and v.get("width"),
            "height": v and v.get("height"), "fps": round(fps, 3),
            "audio": any(s.get("codec_type") == "audio" for s in d.get("streams", [])),
            "frames": int(v["nb_frames"]) if v and str(v.get("nb_frames", "")).isdigit() else None}


def dims(fmt=None, size=None, draft=False):
    if size:
        m = re.fullmatch(r"(\d+)x(\d+)", size)
        if not m:
            die(f"bad size '{size}', use WxH like 1280x720", 2)
        w, h = int(m[1]), int(m[2])
    else:
        if fmt not in FORMATS:
            die(f"unknown format '{fmt}'. Formats: {', '.join(FORMATS)}", 2)
        w, h = FORMATS[fmt]
    if draft:
        w, h = w // 2, h // 2
    return w - w % 2, h - h % 2


def digest(*parts):
    h = hashlib.sha256()
    for p in parts:
        if isinstance(p, Path):
            h.update(p.read_bytes() if p.is_file() else str(p).encode())
        else:
            h.update(json.dumps(p, sort_keys=True, default=str).encode())
        h.update(b"\0")
    return h.hexdigest()[:12]


def final_path(name, draft=False):
    """Where an output goes when the user gave no -o: finals to OUT_DIR, drafts to scratch."""
    d = SCRATCH if draft else OUT_DIR
    d.mkdir(parents=True, exist_ok=True)
    return unique(d / Path(name).name)


def unique(path):
    """Never overwrite: a taken name gets -2, -3, ..."""
    path = Path(path)
    if not path.exists():
        return path
    for k in range(2, 10000):
        p = path.with_name(f"{path.stem}-{k}{path.suffix}")
        if not p.exists():
            return p
    die(f"no free file name for {path}")


# ---------------------------------------------------------------- HTTP

def http(url, data=None, headers=None, timeout=600):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        die(f"HTTP {e.code} from {url.split('?')[0]}: {e.read().decode('utf-8', 'replace')[:2000]}")
    except urllib.error.URLError as e:
        die(f"cannot reach {url.split('?')[0]}: {e.reason}")


# ---------------------------------------------------------------- Chrome DevTools (minimal WebSocket client)

class WS:
    def __init__(self, url):
        u = urllib.parse.urlparse(url)
        self.s = socket.create_connection((u.hostname, u.port), timeout=float(os.environ.get("PRISM_FRAME_TIMEOUT", 120)))
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET {u.path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\nUpgrade: websocket\r\n"
                        f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        self.buf = b""
        while b"\r\n\r\n" not in self.buf:
            chunk = self.s.recv(4096)
            if not chunk:
                die("Chrome closed the DevTools connection during handshake")
            self.buf += chunk
        head, self.buf = self.buf.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n")[0]:
            die(f"DevTools handshake failed: {head[:200]!r}")

    def _read(self, n):
        parts, have = [self.buf], len(self.buf)
        while have < n:
            chunk = self.s.recv(min(1 << 20, max(65536, n - have)))
            if not chunk:
                die("Chrome closed the DevTools connection (did the page crash?)")
            parts.append(chunk)
            have += len(chunk)
        data = b"".join(parts)
        self.buf = data[n:]
        return data[:n]

    def send(self, text):
        data = text.encode()
        n = len(data)
        head = bytearray([0x81])
        if n < 126:
            head.append(0x80 | n)
        elif n < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        body = (int.from_bytes(data, "big") ^ int.from_bytes((mask * (n // 4 + 1))[:n], "big")).to_bytes(n, "big") if n else b""
        self.s.sendall(bytes(head) + mask + body)

    def recv(self):
        parts = []
        while True:
            b0, b1 = self._read(2)
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            mask = self._read(4) if b1 & 0x80 else None
            payload = self._read(n)
            if mask:
                payload = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
            op = b0 & 0x0F
            if op == 8:
                die("Chrome closed the DevTools connection")
            if op >= 8:
                continue
            parts.append(payload)
            if b0 & 0x80:
                return b"".join(parts).decode("utf-8", "replace")


def find_chrome():
    env = os.environ.get("PRISM_CHROME")
    if env:
        return env
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome", "microsoft-edge"):
        if shutil.which(name):
            return shutil.which(name)
    for p in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
              "/Applications/Chromium.app/Contents/MacOS/Chromium"):
        if os.path.exists(p):
            return p
    die("Chrome or Chromium not found. Install it or set PRISM_CHROME to its path.", 2)


class Chrome:
    def __init__(self, w, h):
        self.dir = tempfile.mkdtemp(prefix="prism-chrome-")
        # WebGL on the integrated GPU (Mesa) unless PRISM_GPU=0; the env pins Mesa so a discrete NVIDIA GPU stays off
        gpu = ["--enable-gpu", "--use-angle=gl", "--ignore-gpu-blocklist"] if os.environ.get("PRISM_GPU", "1") != "0" \
            else ["--enable-unsafe-swiftshader"]
        env = {**os.environ, "DRI_PRIME": "0", "__NV_PRIME_RENDER_OFFLOAD": "0", "__GLX_VENDOR_LIBRARY_NAME": "mesa"}
        self.proc = subprocess.Popen(
            [find_chrome(), "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={self.dir}",
             "--no-first-run", "--no-default-browser-check", "--hide-scrollbars", "--mute-audio", *gpu,
             "--disable-background-timer-throttling",
             "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows",
             f"--window-size={max(w, 800)},{max(h, 600)}", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env, preexec_fn=lowprio)
        self.errors, self.n = [], 0
        port_file, deadline = Path(self.dir) / "DevToolsActivePort", time.time() + 30
        try:
            while not (port_file.exists() and port_file.read_text().strip()):
                if self.proc.poll() is not None:
                    die(f"Chrome exited at startup (code {self.proc.returncode})")
                if time.time() > deadline:
                    die("Chrome did not start within 30s")
                time.sleep(0.1)
            port = port_file.read_text().split()[0]
            for _ in range(50):
                pages = json.loads(http(f"http://127.0.0.1:{port}/json/list", timeout=10))
                page = next((p for p in pages if p.get("type") == "page"), None)
                if page:
                    break
                time.sleep(0.1)
            else:
                die("Chrome started without a page")
            self.ws = WS(page["webSocketDebuggerUrl"])
        except BaseException:
            self.close()
            raise

    def call(self, method, **params):
        self.n += 1
        self.ws.send(json.dumps({"id": self.n, "method": method, "params": params}))
        while True:
            m = json.loads(self.ws.recv())
            if m.get("id") == self.n:
                if "error" in m:
                    die(f"DevTools {method} failed: {m['error'].get('message')}")
                return m.get("result", {})
            ev, p = m.get("method"), m.get("params", {})
            if ev == "Runtime.exceptionThrown":
                d = p.get("exceptionDetails", {})
                self.errors.append((d.get("exception") or {}).get("description") or d.get("text", ""))
            elif ev == "Runtime.consoleAPICalled" and p.get("type") == "error":
                self.errors.append(" ".join(str(x.get("value", x.get("description", ""))) for x in p.get("args", [])))
            elif (ev == "Log.entryAdded" and p.get("entry", {}).get("level") == "error"
                  and not p["entry"].get("url", "").endswith("/favicon.ico")):
                e = p["entry"]
                self.errors.append(f"{e.get('text', '')} {e.get('url', '')}".strip())

    def eval(self, expr):
        r = self.call("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r:
            d = r["exceptionDetails"]
            die("scene error: " + ((d.get("exception") or {}).get("description") or d.get("text", "")))
        return r.get("result", {}).get("value")

    def page_errors(self):
        return ("\npage errors:\n  " + "\n  ".join(self.errors[-10:])) if self.errors else ""

    def close(self):
        try:
            self.proc.terminate()
            self.proc.wait(10)
        except Exception:
            self.proc.kill()
        shutil.rmtree(self.dir, ignore_errors=True)


class QuietHandler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript", ".mjs": "text/javascript",
                      ".wasm": "application/wasm", ".glb": "model/gltf-binary", ".json": "application/json"}

    def log_message(self, *a):
        pass


def render_html(scene, out, w, h, fps, duration=None, at_least=0.0):
    """Render an HTML scene that defines window.prism.render(t). Returns the duration rendered."""
    scene = Path(scene).resolve()
    if not scene.is_file():
        die(f"no such scene: {scene}", 2)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=str(scene.parent)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    chrome = Chrome(w, h)
    part = Path(out).with_name(Path(out).stem + ".part.mp4")
    try:
        for domain in ("Runtime", "Log", "Page"):
            chrome.call(f"{domain}.enable")
        chrome.call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1, mobile=False)
        q = urllib.parse.urlencode({"w": w, "h": h, "fps": fps})
        chrome.call("Page.navigate", url=f"http://127.0.0.1:{srv.server_port}/{urllib.parse.quote(scene.name)}?{q}")
        deadline = time.time() + 60
        while not chrome.eval("document.readyState === 'complete' && typeof (window.prism || {}).render === 'function'"):
            if time.time() > deadline:
                die(f"{scene.name} never defined window.prism.render(t) within 60s{chrome.page_errors()}")
            time.sleep(0.2)
        chrome.eval("Promise.resolve(window.prism.ready).then(() => document.fonts.ready).then(() => true)")
        # a scene never ends before its own animation does, or before its voice line (at_least)
        dur = duration or max(at_least, chrome.eval("Number(window.prism.duration) || 0"))
        if not dur or dur <= 0:
            die(f"{scene.name}: no duration; pass --duration or set window.prism.duration", 2)
        frames = max(1, round(dur * fps))
        note(f"rendering {scene.name}: {frames} frames, {w}x{h} @ {fps} fps")
        # JPEG q95 frames encode and decode several times faster than PNG; PRISM_FRAMES=png for lossless frames
        fmt = "png" if os.environ.get("PRISM_FRAMES") == "png" else "jpeg"
        shot = {"format": fmt, "optimizeForSpeed": True, **({"quality": 95} if fmt == "jpeg" else {})}
        enc = subprocess.Popen([need("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", *hw([
                                "-f", "image2pipe", "-framerate", fps, "-c:v", "mjpeg" if fmt == "jpeg" else "png",
                                "-i", "-", *scene_enc(), "-r", fps, part])],
                               stdin=subprocess.PIPE, stderr=subprocess.PIPE, preexec_fn=lowprio)
        step = max(1, frames // 10)
        for i in range(frames):
            if i % 300 == 299:
                cool_down()
            chrome.eval(f"Promise.resolve(window.prism.render({i / fps!r})).then(() => new Promise(r => "
                        f"requestAnimationFrame(() => requestAnimationFrame(() => r(true)))))")
            png = base64.b64decode(chrome.call("Page.captureScreenshot", **shot)["data"])
            try:
                enc.stdin.write(png)
            except BrokenPipeError:
                break
            if i % step == step - 1:
                note(f"  {100 * (i + 1) // frames}%")
        enc.stdin.close()
        err = enc.stderr.read().decode("utf-8", "replace").strip()
        if enc.wait():
            die(f"ffmpeg failed: {err}")
        if chrome.errors:
            warn(f"{scene.name} logged errors while rendering{chrome.page_errors()}")
        part.replace(out)
        return dur
    finally:
        chrome.close()
        srv.shutdown()
        part.unlink(missing_ok=True)


# ---------------------------------------------------------------- voice, stills

def audio_python():
    """The private Python env from scripts/setup.sh (numpy + kokoro-onnx), or PRISM_PYTHON."""
    if os.environ.get("PRISM_PYTHON"):
        return os.environ["PRISM_PYTHON"]
    py = PRISM_HOME / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    return str(py) if py.exists() else None


def voice_ready():
    return bool(os.environ.get("PRISM_PYTHON")) or bool(
        audio_python() and (PRISM_HOME / "kokoro" / "kokoro-v1.0.onnx").is_file())


def audio(*args):
    py = audio_python() or die(f"local audio is not set up: run bash {AUDIO.with_name('setup.sh')}", 2)
    p = subprocess.run([py, str(AUDIO), *map(str, args)], capture_output=True, text=True)
    if p.returncode:
        die(f"audio failed ({p.returncode}): {(p.stderr or p.stdout).strip()}")


def tts(text, out, voice="af_heart", speed=1.0, pitch=0.0):
    audio("voice", text, "-o", out, "--voice", voice, "--speed", speed, "--pitch", pitch)


def still_clip(image, out, w, h, fps, dur, zoom=True):
    n = max(1, round(dur * fps))
    if zoom:
        vf = (f"scale={w * 2}:{h * 2}:force_original_aspect_ratio=increase,crop={w * 2}:{h * 2},"
              f"zoompan=z='min(zoom+{0.12 / n:.6f},1.12)':d={n}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
              f":s={w}x{h}:fps={fps}")
        ff("-i", image, "-vf", vf, "-frames:v", n, *venc(), out)
    else:
        ff("-loop", "1", "-i", image, "-vf", f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}",
           "-r", fps, "-frames:v", n, *venc(), out)


# ---------------------------------------------------------------- assembly

def normalize(src, out, w, h, fps, dur, voice=None, keep=1.0):
    """One scene -> exact WxH, fps, duration, stereo 48 kHz audio (scene sound + voice)."""
    info = probe(src)
    if not info["width"]:
        die(f"{src} has no video stream")
    fc = [f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,fps={fps},"
          f"tpad=stop_mode=clone:stop_duration={dur:.3f},trim=duration={dur:.3f},setpts=PTS-STARTPTS,format=yuv420p[v]"]
    if info["audio"] and keep > 0:
        fc.append(f"[0:a]aresample=48000,aformat=channel_layouts=stereo,volume={keep}[a0]")
    else:
        fc.append("anullsrc=r=48000:cl=stereo[a0]")
    if voice:
        fc.append("[1:a]aresample=48000,aformat=channel_layouts=stereo[a1]")
        fc.append("[a0][a1]amix=inputs=2:duration=longest:normalize=0[am]")
    else:
        fc.append("[a0]anull[am]")
    fc.append(f"[am]apad,atrim=duration={dur:.3f},asetpts=PTS-STARTPTS[a]")
    ff("-i", src, *(["-i", voice] if voice else []), "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]",
       "-t", f"{dur:.3f}", *venc(), *AENC, out)


def join(parts, durs, kinds, out, T):
    if len(parts) == 1:
        shutil.copyfile(parts[0], out)
        return
    inputs = [x for p in parts for x in ("-i", p)]
    if T <= 0:
        fc = "".join(f"[{i}:v][{i}:a]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=1:a=1[v][a]"
        v, a = "[v]", "[a]"
    else:
        fc, v, a, off = [], "[0:v]", "[0:a]", 0.0
        for i in range(1, len(parts)):
            off += durs[i - 1] - T
            fc.append(f"{v}[{i}:v]xfade=transition={kinds[i]}:duration={T:.3f}:offset={off:.3f}[v{i}]")
            fc.append(f"{a}[{i}:a]acrossfade=d={T:.3f}[a{i}]")
            v, a = f"[v{i}]", f"[a{i}]"
        fc = ";".join(fc)
    ff(*inputs, "-filter_complex", fc, "-map", v, "-map", a, *venc(), *AENC, out)


def chunk_words(text, size):
    out, cur = [], []
    for word in text.split():
        cur.append(word)
        if len(cur) >= size or re.search(r"[.!?,;:]$", word):
            out.append(" ".join(cur))
            cur = []
    if cur:
        out.append(" ".join(cur))
    return out


def ts(t, srt=False):
    t = max(0.0, t)
    hh, rem = divmod(t, 3600)
    mm, ss = divmod(rem, 60)
    if srt:
        return f"{int(hh):02d}:{int(mm):02d}:{int(ss):02d},{int(round((ss % 1) * 1000)) % 1000:03d}"
    return f"{int(hh)}:{int(mm):02d}:{ss:05.2f}"


def word_chunks(words, size):
    """Group timed words into caption chunks: break at `size` words, at punctuation, or at a pause >= 0.25 s."""
    out, cur = [], []
    for i, wd in enumerate(words):
        cur.append(wd)
        nxt = words[i + 1] if i + 1 < len(words) else None
        if not nxt or len(cur) >= size or re.search(r"[.!?,;:]$", wd["w"]) or nxt["s"] - wd["e"] >= 0.25:
            out.append(cur)
            cur = []
    return out


def captions(cues, w, h, ass_path, srt_path, font="Sans", vertical=False):
    """cues: (start, span, text, words). With word times (from the voice), the spoken word is highlighted;
    otherwise text is split into short chunks timed by length across the span."""
    size = round(h * (0.045 if vertical else 0.055))
    margin_v = round(h * (0.28 if vertical else 0.07))
    pop = r"{\fscx85\fscy85\t(0,90,\fscx100\fscy100)}" if vertical else ""
    events, srt = [], []
    hi = r"{\c&H00E0FF&}"   # active word in #FFE000
    for start, span, text, words in cues:
        if words:
            for chunk in word_chunks(words, 3 if vertical else 6):
                clean = [c["w"].replace("{", "(").replace("}", ")").replace("\\", "/") for c in chunk]
                for j, c in enumerate(chunk):
                    end = chunk[j + 1]["s"] if j + 1 < len(chunk) else c["e"] + 0.15
                    line = " ".join(hi + x + r"{\c&HFFFFFF&}" if k == j else x for k, x in enumerate(clean))
                    events.append(f"Dialogue: 0,{ts(start + c['s'])},{ts(start + end)},Default,,0,0,0,,"
                                  f"{pop if j == 0 else ''}{line}")
                srt.append(f"{len(srt) + 1}\n{ts(start + chunk[0]['s'], True)} --> "
                           f"{ts(start + chunk[-1]['e'] + 0.15, True)}\n{' '.join(clean)}\n")
            continue
        parts = chunk_words(text, 3 if vertical else 7)
        total = sum(len(p) + 4 for p in parts) or 1
        t = start
        for p in parts:
            d = span * (len(p) + 4) / total
            clean = p.replace("{", "(").replace("}", ")").replace("\\", "/")
            events.append(f"Dialogue: 0,{ts(t)},{ts(t + d)},Default,,0,0,0,,{pop}{clean}")
            srt.append(f"{len(srt) + 1}\n{ts(t, True)} --> {ts(t + d, True)}\n{p}\n")
            t += d
    ass_path.write_text(
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {w}\nPlayResY: {h}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{font},{size},&H00FFFFFF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,"
        f"{max(2, size // 14)},1,2,{round(w * 0.06)},{round(w * 0.06)},{margin_v},1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        + "\n".join(events) + "\n")
    srt_path.write_text("\n".join(srt))


def finish(joined, out, work, ass=None, music=None, music_volume=0.15):
    total = probe(joined)["duration"]
    if not ass and not music:
        shutil.copyfile(joined, out)
        return
    args, fc, vmap, amap = ["-i", joined.resolve()], [], "0:v", "0:a"
    if ass:
        fc.append(f"[0:v]subtitles={ass.name}[v]")
        vmap = "[v]"
    if music:
        args += ["-stream_loop", "-1", "-i", Path(music).resolve()]
        fc.append(f"[1:a]aresample=48000,aformat=channel_layouts=stereo,volume={music_volume},"
                  f"afade=t=out:st={max(0.0, total - 1.5):.3f}:d=1.5[m]")
        fc.append("[0:a]asplit=2[a][sc]")
        fc.append("[m][sc]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[md]")
        fc.append("[a][md]amix=inputs=2:duration=first:normalize=0[am]")
        amap = "[am]"
    vcodec_args = venc() if ass else ["-c:v", "copy"]
    ff(*args, "-filter_complex", ";".join(fc), "-map", vmap, "-map", amap, *vcodec_args, *AENC,
       "-t", f"{total:.3f}", Path(out).resolve(), cwd=work)


# ---------------------------------------------------------------- review

def review(video, frames=12):
    video = Path(video)
    if not video.is_file():
        die(f"no such video: {video}", 2)
    info = probe(video)
    dur = info["duration"]
    if not info["width"] or dur <= 0:
        die(f"{video} has no playable video")
    vertical = info["height"] > info["width"]
    cols = 6 if vertical else 4
    rows = math.ceil(frames / cols)
    tw = 240 if vertical else 400
    SCRATCH.mkdir(parents=True, exist_ok=True)
    sheet = SCRATCH / (video.stem + "-sheet.png")
    base = f"fps={frames / dur:.6f},scale={tw}:-2"
    label = (",drawtext=text='%{pts\\:hms}':x=6:y=6:fontsize=18:fontcolor=white:box=1:boxcolor=black@0.6:boxborderw=4"
             if ff_has("filters", "drawtext") else "")
    tile = f",tile={cols}x{rows}:padding=4:color=gray"
    p = subprocess.run([need("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", "-i", str(video), "-vf",
                        base + label + tile, "-frames:v", "1", str(sheet)], capture_output=True)
    if p.returncode and label:
        ff("-i", video, "-vf", base + tile, "-frames:v", "1", sheet)
    elif p.returncode:
        die(f"ffmpeg failed ({p.returncode}): {p.stderr.decode('utf-8', 'replace').strip()}")
    cmd = [need("ffmpeg"), "-hide_banner", "-nostats", "-i", str(video), "-vf", "blackdetect=d=0.4:pix_th=0.08"]
    if info["audio"]:
        cmd += ["-af", "volumedetect"]
    err = subprocess.run(cmd + ["-f", "null", "-"], capture_output=True, text=True).stderr
    blacks = re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", err)
    mean = re.search(r"mean_volume: (-?[\d.]+|-inf) dB", err)
    peak = re.search(r"max_volume: (-?[\d.]+|-inf) dB", err)
    print(f"video: {video.resolve()}")
    print(f"size: {info['width']}x{info['height']}  fps: {info['fps']:g}  duration: {dur:.2f}s  "
          f"audio: {'yes' if info['audio'] else 'no'}"
          + (f" (mean {mean[1]} dB, peak {peak[1]} dB)" if mean and peak else ""))
    print(f"sheet: {sheet.resolve()}  ({frames} frames, left to right, one every {dur / frames:.2f}s)")
    problems = []
    for s, e in blacks:
        s, e = float(s), float(e)
        # a short fade from or to black at the very start or end is deliberate, not a problem
        if e - s < 1.5 and (s < 0.05 or e > dur - 0.05):
            continue
        problems.append(f"black frames {float(s):.2f}s-{float(e):.2f}s")
    if info["audio"] and peak and peak[1] != "-inf" and float(peak[1]) > -0.3:
        problems.append(f"audio peaks at {peak[1]} dB, may clip")
    if info["audio"] and (not peak or peak[1] == "-inf" or float(peak[1]) < -50):
        problems.append("audio track is silent")
    print("checks: " + ("ok" if not problems else "; ".join(problems)))
    return sheet


# ---------------------------------------------------------------- commands

def cmd_render(a):
    w, h = dims(a.format, a.size, a.draft)
    out = Path(a.out) if a.out else final_path(Path(a.scene).with_suffix(".mp4").name, a.draft)
    render_html(a.scene, out, w, h, a.fps, a.duration)
    print(out.resolve())
    if not a.no_review:
        review(out)


def cmd_voice(a):
    out = unique(Path(a.out))
    tts(a.text, out, a.voice, a.speed, a.pitch)
    print(f"{out.resolve()}  ({probe(out)['duration']:.2f}s)")


def cmd_music(a):
    if a.mood not in MOODS:
        die(f"unknown mood {a.mood!r}. Moods: {', '.join(MOODS)}", 2)
    out = unique(Path(a.out))
    audio("music", "-o", out, "--mood", a.mood, "--duration", a.duration, "--seed", a.seed)
    print(f"{out.resolve()}  ({probe(out)['duration']:.2f}s)")


def scene_kind(s, i):
    kinds = [k for k in ("html", "video", "image", "3d") if k in s]
    if len(kinds) != 1:
        die(f"scene {i + 1}: needs exactly one of html, video, image, 3d (got {kinds or 'none'})", 2)
    return kinds[0]


def scene_3d(s, root, out, w, h, fps, dur):
    """Render a 3D scene (Sculta -> Hullyeah -> BoneDry -> Jolteon) to frames, check them, encode them to `out`."""
    import render3d
    frames = out.with_name(out.stem + "-frames")
    n = render3d.render(s, root, frames, w, h, fps, dur, note, cool_down)
    pngs = sorted(frames.glob("f-*.png"))
    if len(pngs) != n:
        die(f"3d: expected {n} frames, found {len(pngs)} in {frames}")
    for p in (pngs[0], pngs[-1]):
        size = probe(p)
        if (size["width"], size["height"]) != (w, h):
            die(f"3d: {p.name} is {size['width']}x{size['height']}, expected {w}x{h}")
    ff("-framerate", fps, "-i", frames / "f-%05d.png", "-frames:v", n, *scene_enc(), out)
    got = round(probe(out)["duration"] * fps)
    if abs(got - n) > 1:
        die(f"3d: encoded {got} frames, expected {n}")
    log = subprocess.run([need("ffmpeg"), "-hide_banner", "-i", str(out), "-vf", "blackdetect=d=0.2:pix_th=0.04",
                          "-an", "-f", "null", "-"], capture_output=True, text=True).stderr
    black = re.findall(r"black_start:(\S+) black_end:(\S+)", log)
    if black:
        out.unlink()
        die(f"3d: black frames at {', '.join(f'{a}-{b}s' for a, b in black)}; check the camera, lights and materials "
            f"(frames kept in {frames})")
    shutil.rmtree(frames)


def cmd_build(a):
    sb_path = Path(a.storyboard).resolve()
    try:
        sb = json.loads(sb_path.read_text())
    except (OSError, ValueError) as e:
        die(f"cannot read storyboard {sb_path}: {e}", 2)
    root = sb_path.parent
    fmt = a.format or sb.get("format", "youtube")
    w, h = dims(fmt, a.size or sb.get("size"), a.draft)
    fps = int(a.fps or sb.get("fps", 30)) // (2 if a.draft else 1) or 1
    vertical = h > w
    scenes = sb.get("scenes") or die("storyboard has no scenes", 2)
    kinds = [scene_kind(s, i) for i, s in enumerate(scenes)]
    for s, k in zip(scenes, kinds):
        for f in (s[k], s.get("motion")) if k == "3d" else (s[k],):
            if f and not (root / f).is_file():
                die(f"missing file: {root / f}", 2)
    if "3d" in kinds:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import render3d
        render3d.ready_or_die(die)
    for s in scenes:
        if s.get("transition", "fade") not in TRANSITIONS + ["none"]:
            die(f"unknown transition '{s['transition']}'. Use one of: {', '.join(TRANSITIONS)}", 2)
    voice_cfg = sb.get("voice", {})
    want_voice = any(s.get("say") for s in scenes) and voice_cfg is not False
    if want_voice and not voice_ready():
        warn(f"scenes have 'say' text but the local voice is not set up (run bash {AUDIO.with_name('setup.sh')}): "
             "building without voiceover")
        want_voice = False
    voice_cfg = voice_cfg if isinstance(voice_cfg, dict) else {}
    # a cast entry is a voice name ("af_bella") or settings ({"name": ..., "speed": ..., "pitch": ...})
    cast = {k: v if isinstance(v, dict) else {"name": v} for k, v in sb.get("cast", {}).items()}
    for i, s in enumerate(scenes):
        if s.get("speaker") and s["speaker"] not in cast:
            die(f"scene {i + 1}: speaker {s['speaker']!r} is not in cast ({', '.join(cast) or 'empty'})", 2)
    work = root / ".prism" / sb_path.stem
    work.mkdir(parents=True, exist_ok=True)
    out = root / a.out if a.out else final_path(sb.get("output") or f"{sb_path.stem}.mp4", a.draft)

    plan = (f"plan: {len(scenes)} scenes, {w}x{h} @ {fps} fps, voice={'on' if want_voice else 'off'}, "
            f"captions={'on' if sb.get('captions', True) else 'off'}, music={sb.get('music') or 'none'}, out={out}")
    if a.dry_run:
        print(plan)
        return
    T = float(sb.get("transition_duration", 0.5))
    parts, durs, trans, cues = [], [], [], []

    def voice_line(s):
        """Voice file and its length for a scene's `say` line (cached), or (None, 0).
        Voice = storyboard `voice`, then the scene speaker's entry in `cast`, then the scene's own `voice`."""
        if not (want_voice and s.get("say")):
            return None, 0.0
        cfg = {**voice_cfg, **cast.get(s.get("speaker"), {}), **(s["voice"] if isinstance(s.get("voice"), dict) else {})}
        vk = digest(s["say"], cfg)
        voice = work / f"voice-{vk}.wav"
        if not voice.exists():
            tmp = work / f"voice-{vk}.part.wav"
            tts(s["say"], tmp, cfg.get("name", "af_heart"), cfg.get("speed", 1.0), cfg.get("pitch", 0))
            if tmp.with_suffix(".words.json").exists():
                tmp.with_suffix(".words.json").replace(voice.with_suffix(".words.json"))
            tmp.replace(voice)
        return voice, probe(voice)["duration"]

    for i, (s, kind) in enumerate(zip(scenes, kinds)):
        note(f"scene {i + 1}/{len(scenes)}: {kind}")
        voice, vdur = voice_line(s)
        need_d = vdur + 0.4 if voice else 0.0
        want = s.get("duration")
        if kind == "html":
            d = max(want, need_d) if want else None
            raw = work / f"html-{digest(root / s['html'], d, need_d, w, h, fps)}.mp4"
            if not raw.exists():
                render_html(root / s["html"], raw, w, h, fps, d, need_d)
        elif kind == "video":
            raw = root / s["video"]
        elif kind == "3d":
            d = max(want or 6, need_d)
            look = {k: s.get(k) for k in ("orbit", "az", "el", "fov", "fill", "engine", "lights", "spp", "strict", "condition")}
            raw = work / f"3d-{digest(Path(__file__).with_name('render3d.py'), root / s['3d'], s.get('motion') and root / s['motion'], look, d, w, h, fps)}.mp4"
            if not raw.exists():
                scene_3d(s, root, raw, w, h, fps, d)
        else:
            d = max(want or 4, need_d)
            raw = work / f"image-{digest(root / s['image'], d, w, h, fps, s.get('zoom', True))}.mp4"
            if not raw.exists():
                still_clip(root / s["image"], raw, w, h, fps, d, s.get("zoom", True))
        dur = max(want or probe(raw)["duration"], need_d)
        keep = float(s.get("audio_volume", 0.25 if voice else 1.0))
        norm = work / f"scene-{i:02d}-{digest(raw, dur, w, h, fps, voice and voice.name, keep)}.mp4"
        if not norm.exists():
            normalize(raw, norm, w, h, fps, dur, voice, keep)
        parts.append(norm)
        durs.append(dur)
        trans.append(s.get("transition", "fade"))
        if s.get("say") and (sb.get("captions", True)):
            wf = voice.with_suffix(".words.json") if voice else None
            cues.append([i, vdur or dur, s["say"], json.loads(wf.read_text()) if wf and wf.exists() else None])
    if any(t == "none" for t in trans[1:]):
        T = 0.0
    T = min(T, min(durs) / 2)
    starts = [0.0]
    for d in durs[:-1]:
        starts.append(starts[-1] + d - T)
    joined = work / "joined.mp4"
    join(parts, durs, trans, joined, T)
    ass = None
    if cues:
        ass = work / "captions.ass"
        captions([(starts[i] + 0.05, span, text, wd) for i, span, text, wd in cues], w, h, ass, out.with_suffix(".srt"),
                 sb.get("captions_font", "Sans"), vertical)
        if not ff_has("filters", "subtitles"):
            warn(f"this ffmpeg has no subtitles filter (libass): captions saved to {out.with_suffix('.srt')} only")
            ass = None
    music = root / sb["music"] if sb.get("music") else None
    if music and not music.is_file() and sb["music"] in MOODS:
        total = probe(joined)["duration"]
        seed = int(sb.get("music_seed", 1))
        music = work / f"music-{digest(sb['music'], seed, round(total, 2))}.wav"
        if not music.exists():
            tmp = work / (music.stem + ".part.wav")
            audio("music", "-o", tmp, "--mood", sb["music"], "--duration", f"{total:.2f}", "--seed", seed)
            tmp.replace(music)
    if music and not music.is_file():
        die(f"missing file: {music} (or use a mood: {', '.join(MOODS)})", 2)
    tmp_out = out.with_name(out.stem + ".part.mp4")
    finish(joined, tmp_out, work, ass, music, float(sb.get("music_volume", 0.15)))
    tmp_out.replace(out)
    print(out.resolve())
    if not a.no_review:
        review(out)
    if not (a.keep or a.draft):
        shutil.rmtree(work, ignore_errors=True)  # cache is only for rebuilds; --keep holds it


def cmd_review(a):
    review(a.video, a.frames)


def cmd_status(a):
    for tool in ("ffmpeg", "ffprobe"):
        print(f"{tool}: {shutil.which(tool) or 'MISSING'}")
    chrome = os.environ.get("PRISM_CHROME") or next(
        (shutil.which(n) for n in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome")
         if shutil.which(n)), None)
    print(f"chrome: {chrome or 'MISSING (needed for HTML scenes)'}")
    if shutil.which("ffmpeg"):
        print(f"video encoder: {vcodec()[1]}" + (" (Intel GPU)" if vcodec()[1] == "h264_vaapi" else ""))
        print(f"captions (libass): {'yes' if ff_has('filters', 'subtitles') else 'no, .srt only'}")
    print(f"voice + music: {'ready (local Kokoro)' if voice_ready() else 'not set up (run bash ' + str(AUDIO.with_name('setup.sh')) + ')'}")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import render3d
    gone = render3d.missing()
    print(f"3d engines ({render3d.REPOS}): " + ("ready" if not gone else "missing " + ", ".join(gone) + "\n" + render3d.INSTALL))


def cmd_formats(a):
    for name, (w, h) in FORMATS.items():
        print(f"{name:9} {w}x{h}")
    print("transitions: " + ", ".join(TRANSITIONS) + ", none")


STUDIO = ("fetch", "transcribe", "analyze", "highlights", "cut")


def main():
    if len(sys.argv) > 1 and sys.argv[1] in STUDIO:   # existing-video tools live in analyze.py (private env)
        py = audio_python() or die(f"studio tools are not set up: run bash {AUDIO.with_name('setup.sh')}", 2)
        sys.exit(subprocess.run([py, str(AUDIO.with_name("analyze.py")), *sys.argv[1:]]).returncode)
    ap = argparse.ArgumentParser(prog="prism", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("render", help="HTML scene -> MP4")
    r.add_argument("scene")
    r.add_argument("-o", "--out")
    r.add_argument("--format", default="youtube")
    r.add_argument("--size", help="WxH, overrides --format")
    r.add_argument("--fps", type=int, default=30)
    r.add_argument("--duration", type=float, help="seconds (default: window.prism.duration)")
    r.add_argument("--draft", action="store_true", help="half resolution, for quick previews")
    r.add_argument("--no-review", action="store_true")

    v = sub.add_parser("voice", help="voiceover with Kokoro (local, no API key)")
    v.add_argument("text")
    v.add_argument("-o", "--out", default="voice.wav")
    v.add_argument("--voice", default="af_heart", help="Kokoro voice, e.g. af_heart, bm_george; blend with af_bella+af_nicole")
    v.add_argument("--speed", type=float, default=1.0, help="0.5 to 2.0 (default 1.0)")
    v.add_argument("--pitch", type=float, default=0.0, help="semitones, -6 to 6 (default 0)")

    mu = sub.add_parser("music", help="generated music bed (local, no API key)")
    mu.add_argument("--mood", default="calm", help=f"one of: {', '.join(MOODS)}")
    mu.add_argument("--duration", type=float, default=30.0, help="seconds (default 30)")
    mu.add_argument("--seed", type=int, default=1, help="same seed, same track")
    mu.add_argument("-o", "--out", default="music.wav")

    b = sub.add_parser("build", help="storyboard JSON -> finished video")
    b.add_argument("storyboard")
    b.add_argument("-o", "--out")
    b.add_argument("--format")
    b.add_argument("--size")
    b.add_argument("--fps", type=int)
    b.add_argument("--draft", action="store_true", help="half resolution and fps, for quick previews")
    b.add_argument("--dry-run", action="store_true", help="print the plan, render nothing")
    b.add_argument("--no-review", action="store_true")
    b.add_argument("--keep", action="store_true", help="keep the .prism cache so a rebuild reuses scenes and voice")

    rv = sub.add_parser("review", help="contact sheet + checks")
    rv.add_argument("video")
    rv.add_argument("--frames", type=int, default=12)

    sub.add_parser("status", help="check tools, voice and music setup")
    sub.add_parser("formats", help="list formats and transitions")
    for c in STUDIO:
        sub.add_parser(c, help="existing videos: see analyze.py --help (" + c + ")")
    a = ap.parse_args()
    {"render": cmd_render, "voice": cmd_voice, "music": cmd_music, "build": cmd_build, "review": cmd_review,
     "status": cmd_status, "formats": cmd_formats}[a.cmd](a)


if __name__ == "__main__":
    main()
