#!/usr/bin/env python3
"""Prism studio: reverse-engineer and clip existing videos. Local only, no API keys.

Runs in Prism's private env (scripts/setup.sh adds faster-whisper and yt-dlp). Called through
`prism.py fetch|transcribe|analyze|highlights|cut`.

  fetch URL                download a video you have the right to use (yt-dlp)
  transcribe VIDEO         word-timed transcript, cached as VIDEO.transcript.json (Whisper on the CPU)
  analyze VIDEO            style report: shots, pace, loudness, colour, speech rate, hook, contact sheet,
                           and a storyboard skeleton with the same shot rhythm
  highlights VIDEO         rank candidate clips from the transcript (speech rate, energy, hook words)
  cut VIDEO --start --end  one clip, snapped to word boundaries, optional 9:16 reframe and captions
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prism as P  # noqa: E402  (stdlib-only helpers: ffmpeg, probe, captions, encoder)

HOOK = re.compile(r"\b(how|why|what|secret|never|nobody|mistake|truth|stop|best|worst|you|your|imagine|wait)\b|\d|\?",
                  re.I)
WEAK_START = re.compile(r"^(and|but|so|um|uh|like|because)\b", re.I)


def run(*args):
    """ffmpeg with its log (stderr) returned: filters like scdet/ebur128 report there."""
    p = subprocess.run([P.need("ffmpeg"), "-hide_banner", "-nostats", *map(str, args)],
                       capture_output=True, text=True, errors="replace")
    if p.returncode:
        P.die(f"ffmpeg failed ({p.returncode}): {p.stderr.strip()[-800:]}")
    return p.stderr


def threads():
    # half the cores: keeps the laptop cool and usable while Whisper runs
    return max(1, (os.cpu_count() or 2) // 2)


# ---------------------------------------------------------------- fetch

def cmd_fetch(a):
    import yt_dlp
    out = Path(a.out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    opts = {"outtmpl": str(out / "%(title).80s [%(id)s].%(ext)s"), "quiet": True, "noprogress": True,
            "format": f"bv*[height<={a.max_height}]+ba/b[height<={a.max_height}]/b", "merge_output_format": "mp4"}
    with yt_dlp.YoutubeDL(opts) as y:
        info = y.extract_info(a.url, download=True)
        path = Path(y.prepare_filename(info)).with_suffix(".mp4")
    print(path if path.exists() else next(out.glob(f"*[[]{info['id']}[]]*")))


# ---------------------------------------------------------------- transcribe

def transcript(video, model="base", lang=None):
    """Word-timed transcript, cached next to the video until the video changes."""
    cache = video.with_name(video.name + ".transcript.json")
    if cache.exists() and cache.stat().st_mtime >= video.stat().st_mtime:
        return json.loads(cache.read_text())
    from faster_whisper import WhisperModel
    P.note(f"transcribing {video.name} with Whisper {model} on {threads()} CPU threads")
    m = WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=threads(),
                     download_root=str(P.PRISM_HOME / "whisper"))
    pcm = subprocess.run([P.need("ffmpeg"), "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
                          "-f", "f32le", "-"], capture_output=True).stdout   # ffmpeg decodes: no PyAV version issues
    if not pcm:
        P.die(f"{video.name} has no audio to transcribe")
    segs, info = m.transcribe(np.frombuffer(pcm, np.float32), word_timestamps=True, vad_filter=True, language=lang)
    out = {"language": info.language, "duration": info.duration, "segments": []}
    for s in segs:
        words = [{"w": w.word.strip(), "s": round(w.start, 3), "e": round(w.end, 3)} for w in (s.words or [])]
        out["segments"].append({"s": round(s.start, 3), "e": round(s.end, 3), "text": s.text.strip(), "words": words})
    cache.write_text(json.dumps(out))
    return out


def cmd_transcribe(a):
    t = transcript(Path(a.video), a.model, a.lang)
    words = sum(len(s["words"]) for s in t["segments"])
    print(f"{a.video}.transcript.json  {len(t['segments'])} segments, {words} words, language {t['language']}")
    if a.print:
        for s in t["segments"]:
            print(f"[{s['s']:7.2f} - {s['e']:7.2f}] {s['text']}")


# ---------------------------------------------------------------- analyze

def shots(video, thr):
    """Cut times, and the 4 fps thumbnails used to find them (reused for colour and motion)."""
    log = run("-i", video, "-an", "-vf", f"scale=160:-2,select='gt(scene,{thr})',showinfo", "-f", "null", "-")
    cuts = [float(x) for x in re.findall(r"pts_time:([\d.]+)", log)]
    # crossfades and dissolves are too gradual for `scene`: compare frames 0.5 s apart at 4 fps
    px = frames_rgb(video, 4)
    if len(px) > 4:
        d = np.r_[0, 0, np.abs(px[2:] - px[:-2]).mean((1, 2, 3))]
        floor = max(0.06, np.median(d) + 6 * np.median(np.abs(d - np.median(d))))
        for i in range(2, len(d)):
            if d[i] > floor and d[i] == d[max(0, i - 6):i + 7].max():
                t = (i - 1) / 4                       # middle of the 0.5 s window
                if all(abs(t - c) > 1.0 for c in cuts):
                    cuts.append(t)
    merged = []
    for c in sorted(cuts):                       # flashes: two cuts closer than 0.4 s are one
        if not merged or c - merged[-1] >= 0.4:
            merged.append(c)
    return merged, px


def loudness(video):
    """Loudness and pauses (silences >= 0.7 s) in one audio pass."""
    log = run("-i", video, "-vn", "-af", "ebur128=peak=true,silencedetect=noise=-32dB:d=0.7", "-f", "null", "-")
    tail = log[log.rfind("Summary:"):]
    g = lambda k: float(m.group(1)) if (m := re.search(k + r":\s+(-?[\d.]+)", tail)) else None  # noqa: E731
    return ({"integrated_lufs": g("I"), "lra_lu": g("LRA"), "true_peak_dbfs": g("Peak")},
            [float(x) for x in re.findall(r"silence_duration: ([\d.]+)", log)])


def frames_rgb(video, fps, w=48, h=27):
    p = subprocess.run([P.need("ffmpeg"), "-v", "error", "-i", str(video), "-vf", f"fps={fps},scale={w}:{h}",
                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
    return np.frombuffer(p.stdout, np.uint8).reshape(-1, h, w, 3).astype(np.float32) / 255


def palette(px, k=5, seed=0):
    rng = np.random.default_rng(seed)
    pts = px.reshape(-1, 3)
    pts = pts[rng.choice(len(pts), min(len(pts), 20000), replace=False)]
    c = pts[rng.choice(len(pts), k, replace=False)]
    for _ in range(12):
        lab = ((pts[:, None] - c[None]) ** 2).sum(-1).argmin(1)
        c = np.array([pts[lab == i].mean(0) if (lab == i).any() else c[i] for i in range(k)])
    share = np.bincount(lab, minlength=k) / len(lab)
    order = share.argsort()[::-1]
    return [{"hex": "#%02x%02x%02x" % tuple((c[i] * 255).astype(int)), "share": round(float(share[i]), 2)}
            for i in order]


def cmd_analyze(a):
    video = Path(a.video).resolve()
    info = P.probe(video)
    dur = info["duration"] or P.die("video has no duration")
    out = Path(a.out_dir or video.parent)
    out.mkdir(parents=True, exist_ok=True)
    cuts, px = shots(video, a.threshold)
    bounds = [0.0] + cuts + [dur]
    lens = np.diff(bounds)
    px = px[::max(1, round(4 / min(2.0, 120 / dur)))]   # the 4 fps thumbnails at <= 2 fps, ~120 frames at most
    luma = (px @ np.array([0.2126, 0.7152, 0.0722], np.float32))
    sat = px.max(-1) - px.min(-1)
    motion = float(np.abs(np.diff(luma, axis=0)).mean()) if len(luma) > 1 else 0.0
    rep = {"file": str(video), "size": [info["width"], info["height"]], "fps": info["fps"], "duration": round(dur, 2),
           "shots": {"count": len(lens), "median_s": round(float(np.median(lens)), 2),
                     "min_s": round(float(lens.min()), 2), "max_s": round(float(lens.max()), 2),
                     "per_minute": round(len(lens) / dur * 60, 1), "cuts": [round(c, 2) for c in cuts]},
           "colour": {"luma_mean": round(float(luma.mean()), 2),
                      "luma_p2_p98": [round(float(x), 2) for x in np.percentile(luma, [2, 98])],
                      "saturation": round(float(sat.mean()), 2), "palette": palette(px)},
           "motion": round(motion, 3)}
    if info["audio"]:
        rep["loudness"], sil = loudness(video)
        rep["silence"] = {"pauses": len(sil), "total_s": round(sum(sil), 1)}
    if info["audio"] and not a.no_transcript:
        t = transcript(video, a.model)
        words = [w for s in t["segments"] for w in s["words"]]
        if words:
            spoken = sum(s["e"] - s["s"] for s in t["segments"]) or 1
            sents = [s["text"] for s in t["segments"]]
            rep["speech"] = {"language": t["language"], "words": len(words),
                             "words_per_s": round(len(words) / spoken, 2),
                             "words_per_sentence": round(len(words) / max(1, len(sents)), 1),
                             "first_words_at_s": words[0]["s"],
                             "hook_3s": " ".join(w["w"] for w in words if w["s"] < 3.0),
                             "ending": sents[-1]}
    # storyboard skeleton: same shot rhythm, each sentence goes to the shot it is mostly spoken over
    segs = t["segments"] if "speech" in rep else []
    scenes = []
    for i, (s0, s1) in enumerate(zip(bounds, bounds[1:])):
        say = " ".join(s["text"] for s in segs if s0 <= (s["s"] + s["e"]) / 2 < s1)
        scenes.append({"html": f"shot-{i + 1:02d}.html", "duration": round(s1 - s0, 2), **({"say": say} if say else {})})
    fmt = min(P.FORMATS, key=lambda f: abs(P.FORMATS[f][0] / P.FORMATS[f][1] - info["width"] / info["height"]))
    skel = {"format": fmt, "fps": round(info["fps"] or 30), "transition": "none" if len(lens) > 1 else "fade",
            "scenes": scenes}
    stem = out / video.stem
    sheet = P.unique(Path(f"{stem}-sheet.png"))
    run("-y", "-i", video, "-vf", f"fps={12 / dur},scale=360:-2,tile=4x3", "-frames:v", "1", sheet)
    rep["sheet"] = str(sheet)
    (rj := P.unique(Path(f"{stem}-style.json"))).write_text(json.dumps(rep, indent=1))
    (sj := P.unique(Path(f"{stem}-storyboard.json"))).write_text(json.dumps(skel, indent=1))
    s = rep["shots"]
    print(f"{video.name}: {info['width']}x{info['height']} {info['fps']:g} fps {dur:.1f}s")
    print(f"shots: {s['count']} ({s['per_minute']}/min), median {s['median_s']}s, range {s['min_s']}-{s['max_s']}s")
    c = rep["colour"]
    print(f"colour: luma {c['luma_mean']} (p2-p98 {c['luma_p2_p98']}), saturation {c['saturation']}, "
          f"palette {' '.join(p['hex'] for p in c['palette'])}; motion {rep['motion']}")
    if "loudness" in rep:
        L = rep["loudness"]
        print(f"audio: {L['integrated_lufs']} LUFS, LRA {L['lra_lu']} LU, true peak {L['true_peak_dbfs']} dBFS, "
              f"{rep['silence']['pauses']} pauses ({rep['silence']['total_s']}s)")
    if "speech" in rep:
        sp = rep["speech"]
        print(f"speech: {sp['words_per_s']} words/s, {sp['words_per_sentence']} words/sentence, "
              f"first word at {sp['first_words_at_s']}s, hook: \"{sp['hook_3s']}\"")
    print(f"report {rj}\nsheet {sheet}\nstoryboard skeleton {sj}")


# ---------------------------------------------------------------- highlights

def energy(video, segs):
    p = subprocess.run([P.need("ffmpeg"), "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "8000",
                        "-f", "f32le", "-"], capture_output=True)
    x = np.frombuffer(p.stdout, np.float32)
    return [float(np.sqrt(np.mean(x[int(s["s"] * 8000):int(s["e"] * 8000)] ** 2) + 1e-12)) for s in segs]


def cmd_highlights(a):
    video = Path(a.video).resolve()
    t = transcript(video, a.model)
    segs = [s for s in t["segments"] if s["words"]]
    if not segs:
        P.die("no speech found: highlights need a transcript")
    en = energy(video, segs)
    cands = []
    for i in range(len(segs)):
        for j in range(i, len(segs)):
            s0, s1 = segs[i]["s"], segs[j]["e"]
            if s1 - s0 > a.max:
                break
            if s1 - s0 < a.min:
                continue
            words = [w for s in segs[i:j + 1] for w in s["words"]]
            text = " ".join(s["text"] for s in segs[i:j + 1])
            hook = " ".join(w["w"] for w in words if w["s"] < s0 + 3)
            ends_clean = bool(re.search(r"[.!?]$", segs[j]["text"]))
            cands.append({"start": s0, "end": s1, "text": text,
                          "f": [len(words) / (s1 - s0), float(np.mean(en[i:j + 1])), len(HOOK.findall(hook)),
                                ends_clean, bool(WEAK_START.match(segs[i]["text"]))]})
    if not cands:
        P.die(f"no span between {a.min}s and {a.max}s: change --min/--max")
    F = np.array([c["f"][:3] for c in cands], float)
    z = (F - F.mean(0)) / (F.std(0) + 1e-9)
    for c, zz in zip(cands, z):
        c["score"] = round(float(zz.sum() + 0.8 * c["f"][3] - 1.5 * c["f"][4]), 2)
    picked = []
    for c in sorted(cands, key=lambda c: -c["score"]):
        if all(c["end"] <= p["start"] or c["start"] >= p["end"] for p in picked):
            picked.append(c)
        if len(picked) >= a.count:
            break
    out = [{k: (round(v, 2) if isinstance(v, float) else v) for k, v in c.items() if k != "f"} for c in picked]
    (dest := P.unique(video.with_name(video.stem + "-highlights.json"))).write_text(json.dumps(out, indent=1))
    for n, c in enumerate(out, 1):
        print(f"{n}. {c['start']:.2f}-{c['end']:.2f} ({c['end'] - c['start']:.0f}s) score {c['score']}: {c['text'][:110]}")
    print(f"saved {dest}. Read the texts and pick: a clip must make sense alone and end on a finished thought.")


# ---------------------------------------------------------------- cut

def reframe(mode, x, w, h):
    if mode == "crop":    # 9:16 window from the full height, centred at x (0-1)
        return (f"crop=ih*{w}/{h}:ih:(iw-ih*{w}/{h})*{x}:0,scale={w}:{h},setsar=1")
    # whole frame fitted inside, over a blurred, zoomed copy (blurred at quarter size: fast)
    return (f"split[a][b];[a]scale={w // 4}:{h // 4}:force_original_aspect_ratio=increase,crop={w // 4}:{h // 4},"
            f"boxblur=6:2,eq=brightness=-0.08,scale={w}:{h}[bg];"
            f"[b]scale={w}:{h}:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1")


def cmd_cut(a):
    video = Path(a.video).resolve()
    info = P.probe(video)
    start, end = a.start, a.end
    if not 0 <= start < end <= info["duration"] + 0.01:
        P.die(f"need 0 <= --start < --end <= {info['duration']:.2f}")
    words = []
    if a.snap or a.captions:
        t = transcript(video, a.model)
        words = [w for s in t["segments"] for w in s["words"]]
    if a.snap and words:   # never cut a word in half: start at a word start, end after a word end, 0.14 s air
        inside = [w for w in words if w["e"] > start and w["s"] < end]
        if inside:
            start = max(0.0, inside[0]["s"] - 0.14)
            end = min(info["duration"], inside[-1]["e"] + 0.14)
    dur = end - start
    out = (P.unique(Path(a.out)) if a.out else P.final_path(f"{video.stem}-clip-{start:.0f}.mp4")).resolve()
    vf = reframe(a.reframe, a.x, *P.FORMATS[a.format]) if a.reframe else "setsar=1"
    vertical = P.FORMATS[a.format][1] > P.FORMATS[a.format][0] if a.reframe else info["height"] > info["width"]
    with tempfile.TemporaryDirectory() as tmp:
        if a.captions and words:
            cw = [{"w": w["w"], "s": round(w["s"] - start, 3), "e": round(w["e"] - start, 3)}
                  for w in words if w["s"] >= start - 0.05 and w["e"] <= end + 0.05]
            W, H = P.FORMATS[a.format] if a.reframe else (info["width"], info["height"])
            P.captions([(0.0, dur, " ".join(w["w"] for w in cw), cw)], W, H, Path(tmp) / "c.ass",
                       out.with_suffix(".srt"), "Sans", vertical)
            if P.ff_has("filters", "subtitles"):
                vf += ",subtitles=c.ass"
        P.ff("-ss", f"{start:.3f}", "-i", video, "-t", f"{dur:.3f}", "-vf", vf, *P.venc(),
             "-c:a", "aac", "-b:a", "192k", "-af", "afade=t=in:d=0.05,afade=t=out:st=%.3f:d=0.08" % max(0, dur - 0.08),
             "-movflags", "+faststart", out, cwd=tmp)
    print(f"{out}  {start:.2f}-{end:.2f} ({dur:.1f}s)")


def main():
    ap = argparse.ArgumentParser(prog="prism studio", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("url")
    f.add_argument("--out-dir", default=".")
    f.add_argument("--max-height", type=int, default=1080)
    for name in ("transcribe", "analyze", "highlights", "cut"):
        p = sub.add_parser(name)
        p.add_argument("video")
        p.add_argument("--model", default=os.environ.get("PRISM_WHISPER", "base"),
                       help="Whisper size: tiny, base, small, medium (bigger = slower, more accurate)")
    sp = sub.choices
    sp["transcribe"].add_argument("--lang")
    sp["transcribe"].add_argument("--print", action="store_true")
    sp["analyze"].add_argument("--out-dir")
    sp["analyze"].add_argument("--threshold", type=float, default=0.3, help="scene-change sensitivity")
    sp["analyze"].add_argument("--no-transcript", action="store_true")
    sp["highlights"].add_argument("--count", type=int, default=5)
    sp["highlights"].add_argument("--min", type=float, default=15)
    sp["highlights"].add_argument("--max", type=float, default=60)
    c = sp["cut"]
    c.add_argument("--start", type=float, required=True)
    c.add_argument("--end", type=float, required=True)
    c.add_argument("-o", "--out")
    c.add_argument("--reframe", choices=["crop", "blur"], help="reframe to --format (default shorts 9:16)")
    c.add_argument("--format", default="shorts", choices=list(P.FORMATS))
    c.add_argument("--x", type=float, default=0.5, help="crop centre, 0=left 1=right")
    c.add_argument("--captions", action="store_true", help="burn word-highlight captions")
    c.add_argument("--snap", action="store_true", help="snap to word boundaries")
    a = ap.parse_args()
    if getattr(a, "x", 0.5) < 0 or getattr(a, "x", 0.5) > 1:
        P.die("--x must be between 0 and 1")
    {"fetch": cmd_fetch, "transcribe": cmd_transcribe, "analyze": cmd_analyze,
     "highlights": cmd_highlights, "cut": cmd_cut}[a.cmd](a)


if __name__ == "__main__":
    main()
