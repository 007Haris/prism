#!/usr/bin/env python3
"""Prism: make videos from Claude Code.

Python 3.8+ standard library, plus ffmpeg and Chrome/Chromium. No npm.
  render  HTML scene (three.js, canvas, SVG, GSAP...) -> MP4, frame-exact via Chrome DevTools
  clip    AI video clip with OpenAI Sora or Google Veo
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
import mimetypes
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
import uuid
from functools import lru_cache, partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

FORMATS = {"youtube": (1920, 1080), "shorts": (1080, 1920), "square": (1080, 1080),
           "portrait": (1080, 1350), "4k": (3840, 2160), "dci": (4096, 2160)}
TRANSITIONS = ["fade", "dissolve", "wipeleft", "wiperight", "slideleft", "slideup", "circleopen",
               "radial", "smoothleft", "zoomin", "fadeblack", "fadewhite"]
KEY_VARS = ["OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "PRISM_VIDEO_PROVIDER"]
MOODS = ["calm", "upbeat", "tense", "dreamy"]
AUDIO = Path(__file__).resolve().with_name("audio.py")
PRISM_HOME = Path(os.environ.get("PRISM_HOME", Path.home() / ".prism"))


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


def ff(*args, cwd=None):
    p = subprocess.run([need("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", *map(str, args)],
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
    if ff_has("encoders", "libx264"):
        return ("-c:v", "libx264", "-preset", "medium", "-crf", "18")
    if ff_has("encoders", "libopenh264"):
        return ("-c:v", "libopenh264", "-b:v", "12M")
    return ("-c:v", "mpeg4", "-q:v", "2")


def venc():
    return [*vcodec(), "-pix_fmt", "yuv420p", "-movflags", "+faststart"]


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


def post_json(url, obj, headers=None):
    return json.loads(http(url, json.dumps(obj).encode(), {"Content-Type": "application/json", **(headers or {})}))


def multipart(fields, files):
    bd = uuid.uuid4().hex
    out = bytearray()
    for k, v in fields.items():
        out += f'--{bd}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    for k, p in files:
        ctype = mimetypes.guess_type(str(p))[0] or "application/octet-stream"
        out += (f'--{bd}\r\nContent-Disposition: form-data; name="{k}"; filename="{Path(p).name}"\r\n'
                f"Content-Type: {ctype}\r\n\r\n").encode() + Path(p).read_bytes() + b"\r\n"
    out += f"--{bd}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={bd}"


def poll(fetch, done, label):
    interval = float(os.environ.get("PRISM_POLL_SECONDS", 10))
    deadline = time.time() + float(os.environ.get("PRISM_CLIP_TIMEOUT", 1200))
    start, last = time.time(), 0.0
    while True:
        job = fetch()
        if done(job):
            return job
        if time.time() > deadline:
            die(f"{label} still not finished after {time.time() - start:.0f}s; it may still finish on the provider's side")
        if time.time() - last > 30:
            note(f"{label}: waiting ({time.time() - start:.0f}s)")
            last = time.time()
        time.sleep(interval)


def openai_base():
    return os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")


def openai_auth():
    key = os.environ.get("OPENAI_API_KEY") or die("OPENAI_API_KEY is not set", 2)
    return {"Authorization": f"Bearer {key}"}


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
        self.proc = subprocess.Popen(
            [find_chrome(), "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={self.dir}",
             "--no-first-run", "--no-default-browser-check", "--hide-scrollbars", "--mute-audio",
             "--enable-unsafe-swiftshader", "--disable-background-timer-throttling",
             "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows",
             f"--window-size={max(w, 800)},{max(h, 600)}", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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


def render_html(scene, out, w, h, fps, duration=None):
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
        dur = duration or chrome.eval("Number(window.prism.duration) || 0")
        if not dur or dur <= 0:
            die(f"{scene.name}: no duration; pass --duration or set window.prism.duration", 2)
        frames = max(1, round(dur * fps))
        note(f"rendering {scene.name}: {frames} frames, {w}x{h} @ {fps} fps")
        enc = subprocess.Popen([need("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", "-f", "image2pipe",
                                "-framerate", str(fps), "-c:v", "png", "-i", "-", *venc(), "-r", str(fps), str(part)],
                               stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        step = max(1, frames // 10)
        for i in range(frames):
            chrome.eval(f"Promise.resolve(window.prism.render({i / fps!r})).then(() => new Promise(r => "
                        f"requestAnimationFrame(() => requestAnimationFrame(() => r(true)))))")
            png = base64.b64decode(chrome.call("Page.captureScreenshot", format="png")["data"])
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


# ---------------------------------------------------------------- AI clips, voice, stills

def snap(x, allowed):
    return min(allowed, key=lambda a: (abs(a - x), -a))


def fit_image(src, w, h, tmpdir):
    out = Path(tmpdir) / f"ref-{w}x{h}.png"
    ff("-i", src, "-vf", f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}", "-frames:v", "1", out)
    return out


def clip_provider(pref=None):
    p = pref or os.environ.get("PRISM_VIDEO_PROVIDER")
    if p:
        if p not in ("sora", "veo"):
            die(f"unknown video provider '{p}' (sora, veo)", 2)
        return p
    if os.environ.get("OPENAI_API_KEY"):
        return "sora"
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        return "veo"
    die("no AI video provider: set OPENAI_API_KEY (Sora) or GEMINI_API_KEY (Veo)", 2)


def run_sora(prompt, seconds, vertical, image, out, model=None):
    auth, base = openai_auth(), openai_base()
    size = "720x1280" if vertical else "1280x720"
    secs = snap(seconds, [4, 8, 12])
    model = model or os.environ.get("PRISM_SORA_MODEL", "sora-2")
    with tempfile.TemporaryDirectory() as tmp:
        files = [("input_reference", fit_image(image, *map(int, size.split("x")), tmp))] if image else []
        body, ctype = multipart({"model": model, "prompt": prompt, "seconds": str(secs), "size": size}, files)
        job = json.loads(http(base + "/videos", body, {"Content-Type": ctype, **auth}))
    vid = job["id"]
    job = poll(lambda: json.loads(http(f"{base}/videos/{vid}", headers=auth)),
               lambda j: j.get("status") in ("completed", "failed", "cancelled"), f"Sora job {vid}")
    if job.get("status") != "completed":
        die(f"Sora job {vid} {job.get('status')}: {json.dumps(job.get('error'))}")
    Path(out).write_bytes(http(f"{base}/videos/{vid}/content", headers=auth))
    return {"provider": "sora", "model": model, "seconds": secs, "size": size, "job": vid}


def run_veo(prompt, seconds, vertical, image, out, model=None, negative=None):
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or die("GEMINI_API_KEY is not set", 2)
    base = os.environ.get("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
    hdr = {"x-goog-api-key": key}
    model = model or os.environ.get("PRISM_VEO_MODEL", "veo-3.0-generate-001")
    secs = snap(seconds, [4, 6, 8])
    inst = {"prompt": prompt}
    if image:
        inst["image"] = {"bytesBase64Encoded": base64.b64encode(Path(image).read_bytes()).decode(),
                         "mimeType": mimetypes.guess_type(str(image))[0] or "image/png"}
    params = {"aspectRatio": "9:16" if vertical else "16:9"}
    if secs != 8:
        params["durationSeconds"] = secs
    if negative:
        params["negativePrompt"] = negative
    op = post_json(f"{base}/models/{model}:predictLongRunning", {"instances": [inst], "parameters": params}, hdr)
    name = op["name"]
    op = poll(lambda: json.loads(http(f"{base}/{name}", headers=hdr)), lambda o: o.get("done"), f"Veo {name}")
    if op.get("error"):
        die(f"Veo failed: {op['error'].get('message', op['error'])}")
    samples = ((op.get("response") or {}).get("generateVideoResponse") or {}).get("generatedSamples") or []
    if not samples:
        die(f"Veo returned no video: {json.dumps(op.get('response'))[:800]}")
    Path(out).write_bytes(http(samples[0]["video"]["uri"], headers=hdr))
    return {"provider": "veo", "model": model, "seconds": secs, "aspect": params["aspectRatio"], "job": name}


def make_clip(prompt, seconds, vertical, image, out, provider=None, model=None, negative=None):
    if image and not Path(image).is_file():
        die(f"no such image: {image}", 2)
    p = clip_provider(provider)
    note(f"generating {p} clip ({seconds:g}s requested); this is billed by your provider")
    part = Path(out).with_name(Path(out).stem + ".part.mp4")
    meta = (run_sora(prompt, seconds, vertical, image, part, model) if p == "sora"
            else run_veo(prompt, seconds, vertical, image, part, model, negative))
    part.replace(out)
    return meta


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


def tts(text, out, voice="af_heart", speed=1.0):
    audio("voice", text, "-o", out, "--voice", voice, "--speed", speed)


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


def captions(cues, w, h, ass_path, srt_path, font="Sans", vertical=False):
    """cues: (start, span, text). Text is split into short chunks timed by length across the span."""
    size = round(h * (0.045 if vertical else 0.055))
    margin_v = round(h * (0.28 if vertical else 0.07))
    pop = r"{\fscx85\fscy85\t(0,90,\fscx100\fscy100)}" if vertical else ""
    events, srt = [], []
    for start, span, text in cues:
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
    sheet = video.with_name(video.stem + "-sheet.png")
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
    out = Path(a.out or Path(a.scene).with_suffix(".mp4"))
    render_html(a.scene, out, w, h, a.fps, a.duration)
    print(out.resolve())
    if not a.no_review:
        review(out)


def cmd_clip(a):
    vertical = a.format in ("shorts", "portrait")
    if a.dry_run:
        print(f"plan: provider={clip_provider(a.provider)} seconds~{a.duration:g} vertical={vertical} "
              f"start-image={a.image or 'none'} (billed per second)")
        return
    slug = re.sub(r"[^a-z0-9]+", "-", a.prompt.lower()).strip("-")[:40].strip("-") or "clip"
    out = unique(Path(a.out) if a.out else Path("prism-clips") / f"{time.strftime('%Y-%m-%d_%H%M%S')}_{slug}.mp4")
    out.parent.mkdir(parents=True, exist_ok=True)
    meta = make_clip(a.prompt, a.duration, vertical, a.image, out, a.provider, a.model, a.negative)
    out.with_suffix(".json").write_text(json.dumps({"prompt": a.prompt, "image": a.image, **meta}, indent=2) + "\n")
    print(out.resolve())


def cmd_voice(a):
    out = unique(Path(a.out))
    tts(a.text, out, a.voice, a.speed)
    print(f"{out.resolve()}  ({probe(out)['duration']:.2f}s)")


def cmd_music(a):
    if a.mood not in MOODS:
        die(f"unknown mood {a.mood!r}. Moods: {', '.join(MOODS)}", 2)
    out = unique(Path(a.out))
    audio("music", "-o", out, "--mood", a.mood, "--duration", a.duration, "--seed", a.seed)
    print(f"{out.resolve()}  ({probe(out)['duration']:.2f}s)")


def scene_kind(s, i):
    kinds = [k for k in ("html", "clip", "video", "image") if k in s]
    if "clip" in s and "image" in kinds:
        kinds.remove("image")  # on a clip, image is the image-to-video start frame, not a scene of its own
    if len(kinds) != 1:
        die(f"scene {i + 1}: needs exactly one of html, clip, video, image (got {kinds or 'none'})", 2)
    return kinds[0]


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
        if k != "clip" and not (root / s[k]).is_file():
            die(f"missing file: {root / s[k]}", 2)
        if k == "clip" and s.get("image") and not (root / s["image"]).is_file():
            die(f"missing file: {root / s['image']}", 2)
        if s.get("transition", "fade") not in TRANSITIONS + ["none"]:
            die(f"unknown transition '{s['transition']}'. Use one of: {', '.join(TRANSITIONS)}", 2)
    voice_cfg = sb.get("voice", {})
    want_voice = any(s.get("say") for s in scenes) and voice_cfg is not False
    if want_voice and not voice_ready():
        warn(f"scenes have 'say' text but the local voice is not set up (run bash {AUDIO.with_name('setup.sh')}): "
             "building without voiceover")
        want_voice = False
    voice_cfg = voice_cfg if isinstance(voice_cfg, dict) else {}
    work = root / ".prism" / sb_path.stem
    work.mkdir(parents=True, exist_ok=True)
    out = root / (a.out or sb.get("output") or f"{sb_path.stem}.mp4")

    def clip_key(s):
        return digest("clip", s["clip"], s.get("duration", 8), vertical, s.get("provider"), s.get("model"),
                      s.get("negative"), root / s["image"] if s.get("image") else None)

    pending = [s for s, k in zip(scenes, kinds) if k == "clip" and not (work / f"clip-{clip_key(s)}.mp4").exists()]
    billed = sum(s.get("duration", 8) for s in pending)
    plan = (f"plan: {len(scenes)} scenes, {w}x{h} @ {fps} fps, voice={'on' if want_voice else 'off'}, "
            f"captions={'on' if sb.get('captions', True) else 'off'}, music={sb.get('music') or 'none'}, "
            f"new AI clips={len(pending)} (~{billed:g}s billed), out={out}")
    if a.dry_run:
        print(plan)
        return
    if pending and not a.yes:
        die(f"{plan}\nThis would generate {len(pending)} AI clip(s). Confirm with the user, then rerun with --yes.", 3)
    T = float(sb.get("transition_duration", 0.5))
    parts, durs, trans, cues = [], [], [], []
    for i, (s, kind) in enumerate(zip(scenes, kinds)):
        note(f"scene {i + 1}/{len(scenes)}: {kind}")
        voice, vdur = None, 0.0
        if want_voice and s.get("say"):
            vk = digest(s["say"], voice_cfg)
            voice = work / f"voice-{vk}.wav"
            if not voice.exists():
                tmp = work / f"voice-{vk}.part.wav"
                tts(s["say"], tmp, voice_cfg.get("name", "af_heart"), voice_cfg.get("speed", 1.0))
                tmp.replace(voice)
            vdur = probe(voice)["duration"]
        need_d = vdur + 0.4 if voice else 0.0
        want = s.get("duration")
        if kind == "html":
            d = max(want or 0, need_d) or None
            raw = work / f"html-{digest(root / s['html'], d, w, h, fps)}.mp4"
            if not raw.exists():
                render_html(root / s["html"], raw, w, h, fps, d)
        elif kind == "clip":
            raw = work / f"clip-{clip_key(s)}.mp4"
            if not raw.exists():
                make_clip(s["clip"], s.get("duration", 8), vertical, root / s["image"] if s.get("image") else None,
                          raw, s.get("provider"), s.get("model"), s.get("negative"))
        elif kind == "video":
            raw = root / s["video"]
        else:
            d = max(want or 4, need_d)
            raw = work / f"image-{digest(root / s['image'], d, w, h, fps, s.get('zoom', True))}.mp4"
            if not raw.exists():
                still_clip(root / s["image"], raw, w, h, fps, d, s.get("zoom", True))
        # AI clips come back at the provider's snapped length; use it rather than freezing a frame to hit `duration`
        dur = max((None if kind == "clip" else want) or probe(raw)["duration"], need_d)
        keep = float(s.get("audio_volume", 0.25 if voice else 1.0))
        norm = work / f"scene-{i:02d}-{digest(raw, dur, w, h, fps, voice and voice.name, keep)}.mp4"
        if not norm.exists():
            normalize(raw, norm, w, h, fps, dur, voice, keep)
        parts.append(norm)
        durs.append(dur)
        trans.append(s.get("transition", "fade"))
        if s.get("say") and (sb.get("captions", True)):
            cues.append([i, vdur or dur, s["say"]])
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
        captions([(starts[i] + 0.05, span, text) for i, span, text in cues], w, h, ass, out.with_suffix(".srt"),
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
        print(f"video encoder: {vcodec()[1]}")
        print(f"captions (libass): {'yes' if ff_has('filters', 'subtitles') else 'no, .srt only'}")
    for env in KEY_VARS:
        print(f"{env}: {'set' if os.environ.get(env) else 'not set'}")
    ai = os.environ.get("PRISM_VIDEO_PROVIDER") or ("sora" if os.environ.get("OPENAI_API_KEY") else
                                                       "veo" if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") else None)
    print(f"AI clips: {ai or 'off (set OPENAI_API_KEY or GEMINI_API_KEY)'}")
    print(f"voice + music: {'ready (local Kokoro)' if voice_ready() else 'not set up (run bash ' + str(AUDIO.with_name('setup.sh')) + ')'}")


def cmd_formats(a):
    for name, (w, h) in FORMATS.items():
        print(f"{name:9} {w}x{h}")
    print("transitions: " + ", ".join(TRANSITIONS) + ", none")


def main():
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

    c = sub.add_parser("clip", help="AI video clip (Sora or Veo)")
    c.add_argument("prompt")
    c.add_argument("--duration", type=float, default=8, help="seconds; snapped to what the provider allows")
    c.add_argument("--format", default="youtube", help="youtube/square -> landscape, shorts/portrait -> vertical")
    c.add_argument("--image", help="start frame")
    c.add_argument("--provider", help="sora | veo (default: auto)")
    c.add_argument("--model")
    c.add_argument("--negative", help="what to avoid (Veo)")
    c.add_argument("-o", "--out")
    c.add_argument("--dry-run", action="store_true")

    v = sub.add_parser("voice", help="voiceover with Kokoro (local, no API key)")
    v.add_argument("text")
    v.add_argument("-o", "--out", default="voice.wav")
    v.add_argument("--voice", default="af_heart", help="Kokoro voice, e.g. af_heart, am_michael, bf_emma, bm_george")
    v.add_argument("--speed", type=float, default=1.0, help="0.5 to 2.0 (default 1.0)")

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
    b.add_argument("--yes", action="store_true", help="allow billed AI clip generation")
    b.add_argument("--no-review", action="store_true")

    rv = sub.add_parser("review", help="contact sheet + checks")
    rv.add_argument("video")
    rv.add_argument("--frames", type=int, default=12)

    sub.add_parser("status", help="tools and providers (never prints keys)")
    sub.add_parser("formats", help="list formats and transitions")
    a = ap.parse_args()
    {"render": cmd_render, "clip": cmd_clip, "voice": cmd_voice, "music": cmd_music, "build": cmd_build, "review": cmd_review,
     "status": cmd_status, "formats": cmd_formats}[a.cmd](a)


if __name__ == "__main__":
    main()
