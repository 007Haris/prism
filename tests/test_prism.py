"""Prism tests. Real ffmpeg and Chrome render at tiny sizes; a fake script stands in for the
Kokoro env, so voice and music need no model download. Analyze and cut use the real private
env (~/.prism/venv) and are skipped when it isn't set up. Offline and free."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "prism.py"
HAS_CHROME = any(shutil.which(n) for n in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")) \
    or bool(os.environ.get("PRISM_CHROME"))
VENV = Path(os.environ.get("PRISM_HOME", Path.home() / ".prism")) / "venv" / "bin" / "python"
sys.path.insert(0, str(ROOT / "scripts"))
import render3d  # noqa: E402
HAS_3D = not render3d.missing()
HAS_VENV = VENV.exists() and subprocess.run([str(VENV), "-c", "import numpy"], capture_output=True).returncode == 0

# Paints red for t < 0.5, blue after: proves frames come from render(t), not from a clock.
SCENE = """<!doctype html><html><body style="margin:0"><canvas id=c></canvas><script>
const c = document.getElementById('c'); c.width = innerWidth; c.height = innerHeight;
window.prism = { duration: 1, render(t) { const g = c.getContext('2d');
  g.fillStyle = t < 0.5 ? '#ff0000' : '#0000ff'; g.fillRect(0, 0, c.width, c.height); } };
</script></body></html>"""

# Stands in for the Kokoro env: logs its arguments, writes a 1.5 s tone (music: the asked duration).
# A batch ("voices JOBS.json") logs one "voice ..." line per job.
FAKE_AUDIO = r"""#!/usr/bin/env bash
if [ "$2" = voices ]; then
  exec python3 - "$3" "$(dirname "$0")/audio.log" <<'PY'
import json, subprocess, sys
for j in json.load(open(sys.argv[1])):
    with open(sys.argv[2], "a") as log:
        log.write(f"voice {j['text']} -o {j['out']} --voice {j['voice']} --speed {j['speed']} --pitch {j['pitch']}\n")
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=f=330:duration=1.5",
                    "-ar", "24000", j["out"]], check=True)
PY
fi
echo "$*" >> "$(dirname "$0")/audio.log"
out=""; dur=1.5
while [ $# -gt 0 ]; do case "$1" in -o) out="$2"; shift;; --duration) dur="$2"; shift;; esac; shift; done
exec ffmpeg -hide_banner -loglevel error -y -f lavfi -i "sine=f=330:duration=$dur" -ar 24000 "$out"
"""


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)], check=True)


def pixel(video, t):
    """RGB of the centre pixel at time t."""
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(t), "-i", str(video), "-frames:v", "1",
                          "-vf", "crop=2:2", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    return tuple(raw[:3])


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                          str(path)], capture_output=True, text=True, check=True).stdout
    d = json.loads(out)
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    return {"duration": float(d["format"]["duration"]), "size": v and (v["width"], v["height"]),
            "audio": any(s["codec_type"] == "audio" for s in d["streams"])}


class PrismTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.media = Path(tempfile.mkdtemp())
        ffmpeg("-f", "lavfi", "-i", "testsrc=size=320x180:rate=10:duration=3", "-f", "lavfi", "-i",
               "sine=f=220:duration=3", "-c:v", "mpeg4", "-c:a", "aac", "-shortest", cls.media / "clip.mp4")
        ffmpeg("-f", "lavfi", "-i", "color=c=green:size=320x240", "-frames:v", "1", cls.media / "still.png")
        # hard cut at 2 s: red then blue, with a tone
        ffmpeg("-f", "lavfi", "-i", "color=c=red:size=320x180:rate=10:duration=2", "-f", "lavfi", "-i",
               "color=c=blue:size=320x180:rate=10:duration=2", "-f", "lavfi", "-i", "sine=f=330:duration=4",
               "-filter_complex", "[0:v][1:v]concat=n=2:v=1[v]", "-map", "[v]", "-map", "2:a",
               "-c:v", "mpeg4", "-c:a", "aac", cls.media / "cut.mp4")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.media, ignore_errors=True)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "scene.html").write_text(SCENE)
        for f in ("still.png", "clip.mp4", "cut.mp4"):
            shutil.copy(self.media / f, self.dir / f)
        self.fake = self.dir / "fake-audio.sh"
        self.fake.write_text(FAKE_AUDIO)
        self.fake.chmod(0o755)

    def tearDown(self):
        self.tmp.cleanup()

    def audio_log(self):
        log = self.dir / "audio.log"
        return log.read_text().splitlines() if log.exists() else []

    def z(self, *args, python=None):
        e = {k: v for k, v in os.environ.items() if not k.startswith(("OPENAI_", "GEMINI_", "GOOGLE_", "PRISM_"))}
        e.update(PRISM_HOME=str(self.dir / "home"), PRISM_PYTHON=str(python or self.fake),
                 PRISM_OUT_DIR=str(self.dir), TMPDIR=str(self.dir), STACK_REPOS=str(render3d.REPOS))
        return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], env=e, capture_output=True,
                              text=True, timeout=300, cwd=self.dir)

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
        self.assertTrue((self.dir / "prism" / "out-sheet.png").is_file())

    @unittest.skipUnless(HAS_CHROME, "needs Chrome")
    def test_render_reports_scene_errors(self):
        (self.dir / "bad.html").write_text("<script>window.prism={duration:1,render(t){throw new Error('boom at '+t)}}</script>")
        p = self.z("render", "bad.html", "--size", "64x36", "--no-review")
        self.assertEqual(p.returncode, 1)
        self.assertIn("boom at 0", p.stderr)

    @unittest.skipUnless(HAS_CHROME, "needs Chrome")
    def test_html_scene_not_cut_to_voice(self):
        # the page animates for 3 s, the voice line is ~1.9 s: the scene must keep all 3 s
        (self.dir / "long.html").write_text(SCENE.replace("duration: 1,", "duration: 3,"))
        sb = {"size": "160x90", "fps": 10, "captions": False, "scenes": [{"html": "long.html", "say": "Hi."}]}
        (self.dir / "l.json").write_text(json.dumps(sb))
        p = self.z("build", "l.json", "--no-review")
        self.assertEqual(p.returncode, 0, p.stderr)
        out = next(Path(self.dir / "prism").glob("l*.mp4"), None) or next(self.dir.rglob("l.mp4"))
        self.assertAlmostEqual(probe(out)["duration"], 3.0, delta=0.3)

    def test_build_full_pipeline_and_cache(self):
        sb = {"size": "160x90", "fps": 10, "music": "upbeat", "captions": True, "transition_duration": 0.3,
              "voice": {"name": "bm_george", "speed": 1.1},
              "cast": {"narrator": "af_heart", "kid": {"name": "af_bella", "pitch": 2}},
              "scenes": [{"html": "scene.html", "say": "Hello there, this is Prism."},
                         {"image": "still.png", "duration": 1.2, "transition": "wipeleft", "speaker": "kid",
                          "say": "Me next."},
                         {"video": "clip.mp4", "duration": 1.5}]}
        (self.dir / "story.json").write_text(json.dumps(sb))
        p = self.z("build", "story.json", "--keep")
        self.assertEqual(p.returncode, 0, p.stderr)
        info = probe(self.dir / "story.mp4")
        self.assertEqual(info["size"], (160, 90))
        self.assertTrue(info["audio"])
        # voice 1.5 + 0.4 pad + 0.3 so the next crossfade misses it, image max(1.2, 2.2), video 1.5,
        # minus 2 transitions of 0.3
        self.assertAlmostEqual(info["duration"], 2.2 + 2.2 + 1.5 - 0.6, delta=0.3)
        log = self.audio_log()
        voices = [l for l in log if " voice " in f" {l} "]
        self.assertEqual(len(voices), 2, log)
        self.assertIn("af_bella", voices[1])            # the speaker's cast voice
        self.assertIn("--pitch 2", voices[1])
        self.assertTrue(any(" music " in f" {l} " and "upbeat" in l for l in log), log)
        self.assertTrue((self.dir / "story.srt").exists() or "captions" in p.stdout)
        self.assertTrue((self.dir / "prism" / "story-sheet.png").is_file())
        # second build: everything cached, no voice or music made
        (self.dir / "audio.log").unlink()
        p = self.z("build", "story.json", "--no-review")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.audio_log(), [])
        self.assertTrue(probe(self.dir / "story-2.mp4")["audio"])   # never overwrites a final video
        self.assertFalse((self.dir / ".prism" / "story").exists())  # no --keep: cache removed

    def test_build_dry_run_and_validation(self):
        (self.dir / "s.json").write_text(json.dumps({"scenes": [{"html": "scene.html", "say": "Hi"}]}))
        p = self.z("build", "s.json", "--dry-run")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("plan:", p.stdout)
        self.assertFalse(list(self.dir.glob("s*.mp4")))
        self.assertEqual(self.audio_log(), [])
        bad = [{"scenes": [{"clip": "a drone shot", "duration": 4}]},          # AI clips are gone
               {"scenes": [{"html": "missing.html"}]},
               {"scenes": [{"html": "scene.html", "image": "still.png"}]},
               {"scenes": [{"html": "scene.html", "transition": "spin"}]},
               {"format": "tv", "scenes": [{"html": "scene.html"}]}]
        for sb in bad:
            (self.dir / "bad.json").write_text(json.dumps(sb))
            p = self.z("build", "bad.json", "--dry-run")
            self.assertEqual(p.returncode, 2, (sb, p.stdout, p.stderr))

    @unittest.skipUnless(HAS_3D, "needs the wrong-nebula 3D engines")
    def test_3d_scene_renders_real_frames(self):
        for f in ("hinge.sculta", "hinge.bd"):
            shutil.copy(ROOT / "tests" / "fixtures" / f, self.dir / f)
        (self.dir / "h.json").write_text(json.dumps({"format": "square", "fps": 12, "voice": False, "captions": False,
            "scenes": [{"3d": "hinge.sculta", "motion": "hinge.bd", "duration": 1, "orbit": 60}]}))
        p = self.z("build", "h.json", "--draft")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        out = next(self.dir.rglob("h*.mp4"))
        meta = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height,nb_frames",
                                          "-of", "json", str(out)], capture_output=True, text=True).stdout)["streams"][0]
        self.assertEqual(meta["width"], meta["height"])
        self.assertEqual(int(meta["nb_frames"]), 6)  # draft halves fps

    def test_voice_and_music_commands(self):
        p = self.z("voice", "Hi.", "-o", "v.wav", "--voice", "af_bella+af_nicole", "--speed", "1.1", "--pitch", "-1")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("af_bella+af_nicole", self.audio_log()[0])
        self.assertAlmostEqual(probe(self.dir / "v.wav")["duration"], 1.5, delta=0.1)
        p = self.z("music", "--mood", "epic", "--duration", "3", "-o", "m.wav")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertAlmostEqual(probe(self.dir / "m.wav")["duration"], 3.0, delta=0.1)
        self.assertEqual(self.z("music", "--mood", "nope").returncode, 2)

    def test_review_flags_black_and_silence(self):
        ffmpeg("-f", "lavfi", "-i", "color=c=black:size=160x90:rate=10:duration=2", "-f", "lavfi", "-i",
               "anullsrc=r=48000:cl=stereo", "-t", "2", "-c:v", "mpeg4", "-c:a", "aac", self.dir / "dark.mp4")
        p = self.z("review", "dark.mp4")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("black frames", p.stdout)
        self.assertIn("silent", p.stdout)

    def test_review_ignores_fade_from_black(self):
        ffmpeg("-f", "lavfi", "-i", "color=c=0x303030:size=160x90:rate=10:duration=3,fade=in:st=0:d=1.4",
               "-c:v", "mpeg4", self.dir / "fade.mp4")
        p = self.z("review", "fade.mp4")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("checks: ok", p.stdout)

    def test_formats_cover_every_size(self):
        p = self.z("formats")
        self.assertEqual(p.returncode, 0, p.stderr)
        for name, size in [("youtube", "1920x1080"), ("4k", "3840x2160"), ("shorts", "1080x1920"),
                           ("portrait", "1080x1350"), ("square", "1080x1080"), ("dci", "4096x2160")]:
            self.assertRegex(p.stdout, rf"{name}\s+{size}")

    def test_status_is_code_only(self):
        p = self.z("status")
        self.assertEqual(p.returncode, 0, p.stderr)
        for word in ("ffmpeg", "chrome", "voice"):
            self.assertIn(word, p.stdout.lower())
        for gone in ("OPENAI", "GEMINI", "Sora", "Veo", "clip"):
            self.assertNotIn(gone, p.stdout)
        self.assertNotIn(",clip,", self.z("--help").stdout)

    @unittest.skipUnless(HAS_VENV, "needs the private env: bash scripts/setup.sh")
    def test_analyze_finds_cuts_and_colour(self):
        p = self.z("analyze", "cut.mp4", "--no-transcript", python=VENV)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("shots: 2", p.stdout)
        style = json.loads((self.dir / "cut-style.json").read_text())
        self.assertAlmostEqual(style["shots"]["cuts"][0], 2.0, delta=0.3)
        sb = json.loads((self.dir / "cut-storyboard.json").read_text())
        self.assertEqual(len(sb["scenes"]), 2)

    @unittest.skipUnless(HAS_VENV, "needs the private env: bash scripts/setup.sh")
    def test_cut_and_reframe(self):
        for mode, fmt, size in (("crop", "shorts", (1080, 1920)), ("blur", "square", (1080, 1080))):
            out = f"c-{mode}.mp4"
            p = self.z("cut", "cut.mp4", "--start", "1", "--end", "3", "--reframe", mode, "--format", fmt,
                       "-o", out, python=VENV)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            info = probe(self.dir / out)
            self.assertEqual(info["size"], size)
            self.assertAlmostEqual(info["duration"], 2.0, delta=0.2)
            self.assertTrue(info["audio"])
        p = self.z("cut", "cut.mp4", "--start", "3", "--end", "1", python=VENV)
        self.assertNotEqual(p.returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
