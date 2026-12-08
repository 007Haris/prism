#!/usr/bin/env python3
"""Prism audio: local voiceover (Kokoro) and generated music. No API keys, no network after setup.

Runs in Prism's private Python env (scripts/setup.sh), because it needs numpy and kokoro-onnx.

  voice  text -> WAV with a Kokoro voice
  voices JOBS.json -> many WAVs, one model load: [{"text", "out", "voice", "speed", "pitch"}, ...]
  music  mood -> WAV music bed (calm, upbeat, tense, dreamy, epic, sad, mystery), seeded: same seed, same track
"""
import argparse
import json
import os
import re
import sys
import wave
from pathlib import Path

import numpy as np

HOME = Path(os.environ.get("PRISM_HOME", Path.home() / ".prism"))
MODEL = HOME / "kokoro" / "kokoro-v1.0.onnx"
VOICES = HOME / "kokoro" / "voices-v1.0.bin"
# Kokoro voice prefix -> language: a=US English, b=UK English, e=Spanish, f=French, h=Hindi,
# i=Italian, j=Japanese, p=Brazilian Portuguese, z=Mandarin
LANGS = {"a": "en-us", "b": "en-gb", "e": "es", "f": "fr-fr", "h": "hi", "i": "it", "j": "ja", "p": "pt-br",
         "z": "cmn"}
SR = 44100


def die(msg):
    print(f"prism audio: {msg}", file=sys.stderr)
    sys.exit(1)


def write_wav(path, samples, sr):
    """Mono (n,) or stereo (n, 2) float samples in [-1, 1] -> 16-bit WAV."""
    x = np.clip(np.asarray(samples, dtype=np.float32), -1, 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1 if x.ndim == 1 else x.shape[1])
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((x * 32767).astype("<i2").tobytes())


# ---------------------------------------------------------------- voice

def trim(x, sr, floor=0.01):
    """Cut leading and trailing silence, keeping 40 ms either side."""
    loud = np.nonzero(np.abs(x) > floor)[0]
    if not len(loud):
        return x
    pad = int(0.04 * sr)
    return x[max(0, loud[0] - pad):loud[-1] + pad]


def voice_style(k, spec):
    """'af_heart' or a weighted blend 'af_bella:0.6+af_nicole:0.4' -> (style, lang)."""
    parts = []
    for item in spec.split("+"):
        name, _, w = item.strip().partition(":")
        if name not in k.get_voices():
            die(f"unknown voice {name!r}. Voices: {', '.join(sorted(k.get_voices()))}")
        try:
            parts.append((name, float(w) if w else 1.0))
        except ValueError:
            die(f"bad weight in {item!r}: use name:0.5")
    total = sum(w for _, w in parts)
    if total <= 0:
        die("voice weights must add up to more than 0")
    if len(parts) == 1:
        return parts[0][0], LANGS.get(parts[0][0][0], "en-us")
    style = sum(k.get_voice_style(n) * (w / total) for n, w in parts).astype(np.float32)
    return style, LANGS.get(parts[0][0][0], "en-us")


_kokoro = None


def kokoro():
    """Kokoro, loaded once per process, on PRISM_TTS_THREADS CPU threads (default 2: keeps the laptop cool)."""
    global _kokoro
    if _kokoro is None:
        for f in (MODEL, VOICES):
            if not f.is_file():
                die(f"missing {f}: run scripts/setup.sh")
        import onnxruntime as rt
        from kokoro_onnx import Kokoro
        so = rt.SessionOptions()
        so.intra_op_num_threads = int(os.environ.get("PRISM_TTS_THREADS") or 2)
        so.inter_op_num_threads = 1
        _kokoro = Kokoro.from_session(rt.InferenceSession(str(MODEL), so, providers=["CPUExecutionProvider"]),
                                      str(VOICES))
    return _kokoro


def check_voice(speed, pitch):
    if not -6 <= pitch <= 6:
        die("--pitch must be between -6 and 6 semitones")
    if not 0.5 <= speed <= 2.0:
        die("--speed must be between 0.5 and 2.0")


def cmd_voice(a):
    speak(a.text, a.out, a.voice, a.speed, a.pitch)


def cmd_voices(a):
    jobs = json.loads(Path(a.jobs).read_text())
    for j in jobs:
        check_voice(float(j.get("speed", 1.0)), float(j.get("pitch", 0.0)))
    for j in jobs:
        speak(j["text"], j["out"], j.get("voice", "af_heart"), float(j.get("speed", 1.0)), float(j.get("pitch", 0.0)))


def speak(text, out, voice="af_heart", speed=1.0, pitch=0.0):
    """text -> WAV at `out`, plus `out`.words.json with each word's start and end."""
    k = kokoro()
    style, lang = voice_style(k, voice)
    # pitch by resampling; ask Kokoro for the inverse speed so the pace stays as asked
    ratio = 2 ** (pitch / 12)
    speed = min(2.0, max(0.5, speed / ratio))
    # one sentence at a time: keeps each chunk under Kokoro's token limit and gives natural pauses
    sentences = [s for s in re.split(r"(?<=[.!?…])\s+", text.strip()) if s.strip()] or [text]
    parts, sr, words, t = [], 24000, [], 0.0
    gap = int(0.18 * 24000)
    for s in sentences:
        samples, sr = k.create(s, voice=style, speed=speed, lang=lang)
        x = trim(np.asarray(samples, dtype=np.float32), sr)
        if ratio != 1:
            x = np.interp(np.arange(0, len(x) - 1, ratio), np.arange(len(x)), x).astype(np.float32)
        # shortcut: word times are spread by letter count inside each sentence (Kokoro gives no word timings)
        ws = s.split()
        weights = [len(w) + 2 for w in ws]
        dur, start = len(x) / sr, t
        for w, n in zip(ws, weights):
            end = start + dur * n / sum(weights)
            words.append({"w": w, "s": round(start, 3), "e": round(end, 3)})
            start = end
        t += dur + gap / sr
        parts += [x, np.zeros(gap, np.float32)]
    x = np.concatenate(parts[:-1])
    peak = np.abs(x).max()
    write_wav(out, x * (0.89 / peak) if peak > 0 else x, sr)  # peak at -1 dBFS
    Path(out).with_suffix(".words.json").write_text(json.dumps(words))
    print(f"{out}  {len(x) / sr:.2f}s  {voice}")


# ---------------------------------------------------------------- music

def hz(midi):
    return 440.0 * 2 ** ((np.asarray(midi, dtype=float) - 69) / 12)


# Chords as (root midi note, intervals). One chord per bar of 4 beats.
MAJ7, MIN7, ADD9, SUS2, MIN = [0, 4, 7, 11], [0, 3, 7, 10], [0, 4, 7, 14], [0, 2, 7, 12], [0, 3, 7, 12]
MOODS = {
    "calm":   dict(bpm=72,  prog=[(57, MIN7), (53, MAJ7), (48, ADD9), (55, ADD9)], arp=4, drums=False, pulse=False),
    "upbeat": dict(bpm=112, prog=[(48, ADD9), (55, ADD9), (57, MIN7), (53, MAJ7)], arp=2, drums=True, pulse=False),
    "tense":  dict(bpm=96,  prog=[(45, MIN), (45, MIN), (41, MAJ7), (44, MIN)], arp=0, drums=False, pulse=True),
    "dreamy": dict(bpm=64,  prog=[(53, MAJ7), (52, MIN7), (50, MIN7), (55, SUS2)], arp=3, drums=False, pulse=False),
    "epic":   dict(bpm=88,  prog=[(45, MIN), (41, ADD9), (48, ADD9), (43, SUS2)], arp=2, drums=True, pulse=True),
    "sad":    dict(bpm=60,  prog=[(45, MIN7), (41, MAJ7), (48, ADD9), (52, MIN7)], arp=4, drums=False, pulse=False),
    "mystery": dict(bpm=70, prog=[(50, MIN), (51, MAJ7), (50, MIN), (46, MAJ7)], arp=3, drums=False, pulse=True),
}


def env(n, attack, release):
    """Linear attack, exponential tail, as a length-n curve. Ends at exactly 0 so a cut note doesn't click."""
    t = np.arange(n) / SR
    tail = np.minimum(1.0, (n - np.arange(n)) / (0.015 * SR))
    return np.minimum(1.0, t / max(attack, 1e-4)) * np.exp(-t / release) * tail


def place(track, start, sound):
    end = min(len(track), start + len(sound))
    if start < end:
        track[start:end] += sound[:end - start]


def cmd_music(a):
    if a.mood not in MOODS:
        die(f"unknown mood {a.mood!r}. Moods: {', '.join(MOODS)}")
    m, rng = MOODS[a.mood], np.random.default_rng(a.seed)
    beat = 60.0 / m["bpm"]
    bar = 4 * beat
    # Long tracks: compose a ~90 s loop of whole chord cycles and repeat it, so memory stays flat up to an hour.
    cycle = len(m["prog"]) * bar
    loop = cycle * max(1, round(90 / cycle))
    looped = a.duration > loop + 30
    comp = loop if looped else a.duration
    n = int((comp + (bar if looped else 0)) * SR)   # looped: one extra bar of ringing tail, folded onto the start
    t = np.arange(n) / SR
    pad, lead, low, hits = (np.zeros(n) for _ in range(4))
    # the seed picks a key shift and a chord order rotation, so seeds sound different but stay in the mood
    shift = int(rng.integers(-3, 4))
    r = int(rng.integers(len(m["prog"])))
    prog = m["prog"][r:] + m["prog"][:r]
    bars = round(comp / bar) if looped else int(np.ceil(a.duration / bar)) + 1
    for b in range(bars):
        root, ivs = prog[b % len(prog)]
        root += shift
        s0, s1 = int(b * bar * SR), min(n, int((b + 1) * bar * SR + 0.8 * SR))  # pad overlaps the next bar
        if s0 >= n:
            break
        seg = t[s0:s1] - t[s0]
        shape = np.minimum(1.0, seg / 0.6) * np.minimum(1.0, np.maximum(0.0, (bar + 0.8 - seg) / 0.8))
        for iv in ivs:                     # pad: three detuned sines per chord tone, slow swell
            f = hz(root + iv)
            for d in (-0.12, 0.0, 0.12):
                pad[s0:s1] += np.sin(2 * np.pi * f * 2 ** (d / 12) * seg + rng.uniform(0, 6.28)) * shape / 3
        bass = hz(root - 12)
        if m["pulse"]:                     # tense: pulsing eighth-note bass
            for k in range(8):
                p = int((b * bar + k * beat / 2) * SR)
                ln = int(beat / 2 * SR)
                place(low, p, np.sin(2 * np.pi * bass * np.arange(ln) / SR) * env(ln, 0.005, 0.12))
        else:
            for k in range(0, 4, 2 if m["drums"] else 4):
                p = int((b * bar + k * beat) * SR)
                ln = int(2 * beat * SR)
                place(low, p, np.sin(2 * np.pi * bass * np.arange(ln) / SR) * env(ln, 0.01, 0.6))
        if m["arp"]:                       # plucked arpeggio over the chord, one octave up
            notes = [root + 12 + iv for iv in ivs]
            steps = 4 * m["arp"]
            order = rng.permutation(len(notes)) if b % 2 else np.arange(len(notes))
            for k in range(steps):
                p = int((b * bar + k * bar / steps) * SR)
                ln = int(0.9 * SR)
                f = hz(notes[order[k % len(notes)]])
                tt = np.arange(ln) / SR
                pluck = (np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(4 * np.pi * f * tt)) * env(ln, 0.003, 0.25)
                place(lead, p, pluck * (0.8 + 0.2 * rng.random()))
        if m["drums"]:                     # soft kick on 1 and 3, hat on the off-beats
            for k in range(4):
                p = int((b * bar + k * beat) * SR)
                if k % 2 == 0:
                    ln = int(0.35 * SR)
                    tt = np.arange(ln) / SR
                    sweep = 2 * np.pi * np.cumsum(45 + 75 * np.exp(-tt / 0.04)) / SR
                    place(hits, p, np.sin(sweep) * env(ln, 0.002, 0.12))
                ln = int(0.06 * SR)
                place(hits, p + int(beat / 2 * SR), np.diff(rng.standard_normal(ln + 1)) * env(ln, 0.001, 0.015) * 0.12)
    mix = 0.30 * pad / max(1e-9, np.abs(pad).max()) + 0.45 * low / max(1e-9, np.abs(low).max())
    if lead.any():
        mix_l = mix + 0.30 * lead / np.abs(lead).max()
        lag = int(0.011 * SR)              # tiny delay on one side widens the arpeggio
        mix_r = mix + 0.30 * np.concatenate([np.zeros(lag), lead[:-lag]]) / np.abs(lead).max()
    else:
        mix_l = mix_r = mix
    if hits.any():
        mix_l = mix_l + 0.5 * hits / np.abs(hits).max()
        mix_r = mix_r + 0.5 * hits / np.abs(hits).max()
    st = np.stack([mix_l, mix_r], axis=1)
    if looped:
        k = int(comp * SR)
        st[:n - k] += st[k:]
        st = st[:k]
    peak = np.abs(st).max()
    st = (st * (0.7 / peak) if peak > 0 else st).astype(np.float32)
    total, k = int(a.duration * SR), len(st)
    with wave.open(str(a.out), "wb") as w:   # streamed in 10 s chunks
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        for i in range(0, total, 10 * SR):
            idx = np.arange(i, min(total, i + 10 * SR))
            tt = idx / SR
            fade = np.minimum(1.0, np.minimum(tt / 1.0, np.maximum(0.0, a.duration - tt) / 2.0))
            x = np.clip(st[idx % k] * fade[:, None], -1, 1)
            w.writeframes((x * 32767).astype("<i2").tobytes())
    print(f"{a.out}  {a.duration:.2f}s  {a.mood} seed {a.seed}")


def main():
    ap = argparse.ArgumentParser(prog="prism audio", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("voice")
    v.add_argument("text")
    v.add_argument("-o", "--out", required=True)
    v.add_argument("--voice", default="af_heart")
    v.add_argument("--speed", type=float, default=1.0)
    v.add_argument("--pitch", type=float, default=0.0, help="semitones, -6 to 6")
    vs = sub.add_parser("voices")
    vs.add_argument("jobs", help="JSON list of {text, out, voice, speed, pitch}")
    mu = sub.add_parser("music")
    mu.add_argument("-o", "--out", required=True)
    mu.add_argument("--mood", default="calm")
    mu.add_argument("--duration", type=float, required=True)
    mu.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    if a.cmd == "voice":
        check_voice(a.speed, a.pitch)
    if a.cmd == "music" and not 0 < a.duration <= 3600:
        die("--duration must be between 0 and 3600 seconds")
    {"voice": cmd_voice, "voices": cmd_voices, "music": cmd_music}[a.cmd](a)


if __name__ == "__main__":
    main()
