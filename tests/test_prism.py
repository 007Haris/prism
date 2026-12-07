"""Prism tests. Real ffmpeg + Chrome renders at tiny sizes; a local fake server stands in for
OpenAI (Sora) and Google (Veo), and a fake audio helper stands in for Kokoro. Offline and free."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "prism.py"
SECRET = "sk-test-" + "do-not-print"
CALLS, MODE, MEDIA = [], {}, {}
HAS_CHROME = any(shutil.which(n) for n in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")) \
    or bool(os.environ.get("PRISM_CHROME"))

# Paints red for t < 0.5, blue after: proves frames come from render(t), not from a clock.
SCENE = """<!doctype html><html><body style="margin:0"><canvas id=c></canvas><script>
const c = document.getElementById('c'), g = c.getContext('2d'); c.width = innerWidth; c.height = innerHeight;
window.prism = { duration: 1, render(t) { g.fillStyle = t < 0.5 ? '#ff0000' : '#0000ff'; g.fillRect(0, 0, c.width, c.height); } };
</script></body></html>"""


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)], check=True)


def pixel(video, t):
    """RGB of the centre pixel at time t."""
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(t), "-i", str(video), "-frames:v", "1",
                          "-vf", "crop=2:2", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    return tuple(raw[:3])


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                         capture_output=True, text=True).stdout
    d = json.loads(out)
    v = next(s for s in d["streams"] if s["codec_type"] == "video")
    return {"duration": float(d["format"]["duration"]), "size": (v["width"], v["height"]),
            "audio": any(s["codec_type"] == "audio" for s in d["streams"])}


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, obj=None, raw=None, ctype="application/json"):
        body = raw if raw is not None else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        CALLS.append(("GET", self.path, self.headers, b""))
        MODE["polls"] = MODE.get("polls", 0) + 1
        if self.path == "/v1/videos/vid1":
            status = "failed" if MODE.get("sora_fail") else ("in_progress" if MODE["polls"] < 2 else "completed")
            return self.send(200, {"id": "vid1", "status": status, "error": {"message": "moderation blocked"} if MODE.get("sora_fail") else None})
        if self.path == "/v1/videos/vid1/content":
            return self.send(200, raw=MEDIA["mp4"], ctype="video/mp4")
        if self.path == "/v1beta/operations/op1":
            if MODE["polls"] < 2:
                return self.send(200, {"name": "operations/op1"})
            return self.send(200, {"name": "operations/op1", "done": True, "response": {"generateVideoResponse": {
                "generatedSamples": [{"video": {"uri": f"http://127.0.0.1:{self.server.server_port}/files/v.mp4"}}]}}})
        if self.path == "/files/v.mp4":
            return self.send(200, raw=MEDIA["mp4"], ctype="video/mp4")
        self.send(404, {"error": "nope"})

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        CALLS.append(("POST", self.path, self.headers, body))
        if self.path == "/v1/videos":
            return self.send(200, {"id": "vid1", "status": "queued"})
        if self.path.endswith(":predictLongRunning"):
            return self.send(200, {"name": "operations/op1"})
        if self.path == "/v1/audio/speech":
            return self.send(200, raw=MEDIA["mp3"], ctype="audio/mpeg")
        self.send(404, {"error": "nope"})


class PrismTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.media = Path(tempfile.mkdtemp())
        ffmpeg("-f", "lavfi", "-i", "testsrc=size=320x180:rate=10:duration=3", "-f", "lavfi", "-i", "sine=f=330:d=3",
               "-c:v", "mpeg4", "-c:a", "aac", "-shortest", cls.media / "clip.mp4")
        ffmpeg("-f", "lavfi", "-i", "sine=f=440:d=1.5", "-c:a", "libmp3lame" if cls.has_enc("libmp3lame") else "aac",
               "-f", "mp3" if cls.has_enc("libmp3lame") else "adts", cls.media / "voice.mp3")
        ffmpeg("-f", "lavfi", "-i", "sine=f=220:d=2", "-c:a", "aac", cls.media / "music.m4a")
        ffmpeg("-f", "lavfi", "-i", "color=c=green:size=320x240", "-frames:v", "1", cls.media / "still.png")
        MEDIA["mp4"] = (cls.media / "clip.mp4").read_bytes()
        MEDIA["mp3"] = (cls.media / "voice.mp3").read_bytes()
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_port}"

    @staticmethod
    def has_enc(name):
        return name in subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True).stdout

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        shutil.rmtree(cls.media)

    FAKE_AUDIO = r"""#!/usr/bin/env bash
# Stands in for the Kokoro env: logs its arguments, writes a 1.5 s tone (music: the asked duration).
shift; echo "$*" >> "$(dirname "$0")/audio.log"
cmd=$1; dur=1.5; out=
while [ $# -gt 0 ]; do case $1 in -o) out=$2; shift;; --duration) dur=$2; shift;; esac; shift; done
exec ffmpeg -hide_banner -loglevel error -y -f lavfi -i "sine=f=330:duration=$dur" -ar 24000 "$out"
"""

    def setUp(self):
        CALLS.clear()
        MODE.clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "scene.html").write_text(SCENE)
        for f in ("still.png", "music.m4a", "clip.mp4"):
            shutil.copy(self.media / f, self.dir / f)
        self.fake = self.dir / "fake-audio.sh"
        self.fake.write_text(self.FAKE_AUDIO)
        self.fake.chmod(0o755)

    def audio_log(self):
        log = self.dir / "audio.log"
        return log.read_text().splitlines() if log.exists() else []

    def tearDown(self):
        self.tmp.cleanup()

    def z(self, *args, **env):
        e = {k: v for k, v in os.environ.items() if not k.startswith(("OPENAI_", "GEMINI_", "GOOGLE_", "PRISM_"))}
        e.update(OPENAI_BASE_URL=self.url + "/v1", GEMINI_BASE_URL=self.url + "/v1beta", PRISM_POLL_SECONDS="0.05",
                 PRISM_HOME=str(self.dir / "no-home"), PRISM_PYTHON=str(self.fake))
        e.update(env)
        p = subprocess.run([sys.executable, str(SCRIPT), *args], env=e, capture_output=True, text=True,
                           timeout=300, cwd=self.dir)
        self.assertNotIn(SECRET, p.stdout + p.stderr)
        return p

    @unittest.skipUnless(HAS_CHROME, "needs Chrome")
    def test_render_is_frame_exact(self):
        p = self.z("render", "scene.html", "--size", "64x36", "--fps", "10", "-o", "out.mp4")
        self.assertEqual(p.returncode, 0, p.stderr)
        info = probe(self.dir / "out.mp4")
        self.assertAlmostEqual(info["duration"], 1.0, delta=0.05)
        self.assertEqual(info["size"], (64, 36))
        r, g, b = pixel(self.dir / "out.mp4", 0.2)
        self.assertTrue(r > 200 and b < 60, (r, g, b))
        r, g, b = pixel(self.dir / "out.mp4", 0.8)
        self.assertTrue(b > 200 and r < 60, (r, g, b))
        self.assertIn("sheet:", p.stdout)
        self.assertTrue((self.dir / "out-sheet.png").is_file())

    @unittest.skipUnless(HAS_CHROME, "needs Chrome")
    def test_render_reports_scene_errors(self):
        (self.dir / "bad.html").write_text("<script>window.prism={duration:1,render(t){throw new Error('boom at '+t)}}</script>")
        p = self.z("render", "bad.html", "--size", "64x36", "--no-review")
        self.assertEqual(p.returncode, 1)
        self.assertIn("boom at 0", p.stderr)

    @unittest.skipUnless(HAS_CHROME, "needs Chrome")
    def test_build_full_pipeline_and_cache(self):
        sb = {"size": "160x90", "fps": 10, "music": "music.m4a", "transition_duration": 0.3, "voice": {"name": "bm_george", "speed": 1.1},
              "scenes": [
                  {"html": "scene.html", "say": "Hello there, this is Prism."},
                  {"image": "still.png", "duration": 1.2, "transition": "wipeleft"},
                  {"video": "clip.mp4", "duration": 1.5},
                  {"clip": "a drone shot over mountains", "duration": 4, "image": "still.png"}]}
        (self.dir / "story.json").write_text(json.dumps(sb))
        p = self.z("build", "story.json", OPENAI_API_KEY=SECRET)
        self.assertEqual(p.returncode, 3, p.stderr)                    # uncached AI clip needs --yes
        self.assertIn("--yes", p.stderr)
        self.assertEqual([c for c in CALLS if c[1] == "/v1/videos"], [])
        p = self.z("build", "story.json", "--yes", OPENAI_API_KEY=SECRET)
        self.assertEqual(p.returncode, 0, p.stderr)
        info = probe(self.dir / "story.mp4")
        self.assertEqual(info["size"], (160, 90))
        self.assertTrue(info["audio"])
        # voice 1.5s + 0.4 pad = 1.9, still 1.2, video 1.5, sora clip 3s (fake): minus 3 transitions of 0.3
        self.assertAlmostEqual(info["duration"], 1.9 + 1.2 + 1.5 + 3.0 - 0.9, delta=0.25)
        log = self.audio_log()
        self.assertEqual(len(log), 1)
        self.assertTrue(log[0].startswith("voice Hello there, this is Prism. -o "), log)
        self.assertTrue(log[0].endswith(" --voice bm_george --speed 1.1"), log)
        self.assertEqual([c for c in CALLS if c[1] == "/v1/audio/speech"], [])   # voice is local, never OpenAI
        sora = [c for c in CALLS if c[1] == "/v1/videos"][0]
        self.assertIn(b'name="input_reference"', sora[3])
        self.assertIn(b"1280x720", sora[3])
        self.assertIn("Prism", (self.dir / "story.srt").read_text())
        self.assertTrue((self.dir / "story-sheet.png").is_file())
        CALLS.clear()
        p = self.z("build", "story.json", "--no-review", OPENAI_API_KEY=SECRET)   # all cached: no billed calls
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual([c for c in CALLS if c[0] == "POST"], [])
        self.assertEqual(len(self.audio_log()), 1)                              # voice line cached too

    @unittest.skipUnless(HAS_CHROME, "needs Chrome")
    def test_build_voice_and_mood_music_without_keys(self):
        sb = {"size": "160x90", "fps": 10, "music": "upbeat", "scenes": [{"html": "scene.html", "say": "No keys needed."}]}
        (self.dir / "s.json").write_text(json.dumps(sb))
        p = self.z("build", "s.json", "--no-review")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(probe(self.dir / "s.mp4")["audio"])
        self.assertEqual([l.split()[0] for l in self.audio_log()], ["voice", "music"])
        self.assertIn("--mood upbeat", self.audio_log()[1])
        self.assertEqual(CALLS, [])

    def test_voice_and_music_commands(self):
        p = self.z("voice", "Hi.", "-o", "v.wav", "--voice", "af_bella")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue((self.dir / "v.wav").is_file())
        p = self.z("music", "--mood", "calm", "--duration", "3", "-o", "m.wav")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("(3.00s)", p.stdout)
        self.assertEqual(self.z("music", "--mood", "nope").returncode, 2)
        p = self.z("voice", "Hi.", PRISM_PYTHON="")
        self.assertEqual(p.returncode, 2)
        self.assertIn("setup.sh", p.stderr)

    def test_build_dry_run_and_validation(self):
        (self.dir / "s.json").write_text(json.dumps({"scenes": [{"clip": "x", "duration": 8}, {"html": "scene.html"}]}))
        p = self.z("build", "s.json", "--dry-run", GEMINI_API_KEY=SECRET)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("new AI clips=1 (~8s billed)", p.stdout)
        self.assertEqual(CALLS, [])
        for bad in ({"scenes": [{"html": "missing.html"}]}, {"scenes": [{"html": "scene.html", "image": "still.png"}]},
                    {"scenes": [{"html": "scene.html", "transition": "spin"}]}, {"format": "tv", "scenes": [{"html": "scene.html"}]}):
            (self.dir / "bad.json").write_text(json.dumps(bad))
            self.assertEqual(self.z("build", "bad.json").returncode, 2, bad)

    def test_veo_clip_vertical_with_start_frame(self):
        p = self.z("clip", "a cat surfing", "--format", "shorts", "--image", "still.png", "--duration", "5",
                   "-o", "cat.mp4", GEMINI_API_KEY=SECRET)
        self.assertEqual(p.returncode, 0, p.stderr)
        _, path, headers, body = [c for c in CALLS if c[0] == "POST"][0]
        req = json.loads(body)
        self.assertTrue(path.endswith("/models/veo-3.0-generate-001:predictLongRunning"))
        self.assertEqual(headers.get("x-goog-api-key"), SECRET)
        self.assertEqual(req["parameters"], {"aspectRatio": "9:16", "durationSeconds": 6})
        self.assertIn("bytesBase64Encoded", req["instances"][0]["image"])
        self.assertTrue((self.dir / "cat.mp4").stat().st_size > 1000)
        self.assertEqual(json.loads((self.dir / "cat.json").read_text())["provider"], "veo")

    def test_clip_never_overwrites(self):
        for _ in range(2):
            self.assertEqual(self.z("clip", "x", "-o", "c.mp4", GEMINI_API_KEY=SECRET).returncode, 0)
        self.assertTrue((self.dir / "c.mp4").is_file() and (self.dir / "c-2.mp4").is_file())

    def test_sora_failure_is_reported(self):
        MODE["sora_fail"] = True
        p = self.z("clip", "x", OPENAI_API_KEY=SECRET)
        self.assertEqual(p.returncode, 1)
        self.assertIn("moderation blocked", p.stderr)

    def test_review_flags_black_and_silence(self):
        ffmpeg("-f", "lavfi", "-i", "color=c=black:size=160x90:rate=10:duration=2", "-f", "lavfi",
               "-i", "anullsrc=r=48000:cl=stereo", "-t", "2", "-c:v", "mpeg4", "-c:a", "aac", self.dir / "dark.mp4")
        p = self.z("review", "dark.mp4", "--frames", "4")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("black frames", p.stdout)
        self.assertIn("silent", p.stdout)

    def test_formats_cover_every_size(self):
        out = self.z("formats").stdout
        for name, size in [("youtube", "1920x1080"), ("4k", "3840x2160"), ("shorts", "1080x1920"),
                           ("portrait", "1080x1350"), ("square", "1080x1080"), ("dci", "4096x2160")]:
            self.assertRegex(out, rf"{name}\s+{size}")

    def test_status_hides_keys(self):
        p = self.z("status", OPENAI_API_KEY=SECRET)
        self.assertIn("OPENAI_API_KEY: set", p.stdout)
        self.assertIn("AI clips: sora", p.stdout)

    def test_no_provider(self):
        p = self.z("clip", "x")
        self.assertEqual(p.returncode, 2)
        self.assertIn("OPENAI_API_KEY", p.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
