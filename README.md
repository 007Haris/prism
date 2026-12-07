# Prism

A Claude Code skill for making videos. Ask Claude for "a 30-second YouTube Short explaining black holes" or "an intro for my channel with a spinning 3D logo". Prism writes each scene as code (canvas, SVG, three.js or CSS), records it frame by frame in headless Chrome, and joins the scenes with ffmpeg. It can add a voiceover, burned-in captions, music, transitions and AI clips. Voice and music are made on your computer, with no API key and no account. Then it reviews the result before handing it to you.

**Nothing to install for the skill itself.** It's one Python script that uses only the standard library, plus the `ffmpeg` and Chrome you probably already have. No Node, no npm, no Remotion license, no MCP server. Voice and music need a one-time `bash scripts/setup.sh`.

## What it does

| Part | How | Needs |
|---|---|---|
| Motion scenes | HTML that draws frame `t`, captured exactly in headless Chrome | Chrome or Chromium |
| Assembly | A JSON storyboard: scenes, durations, transitions | ffmpeg |
| Voiceover + captions | [Kokoro](https://github.com/thewh1teagle/kokoro-onnx) (Apache-2.0), a natural local voice, captions timed to each line and burned in | `setup.sh` once |
| Music | A generated bed in one of four moods (calm, upbeat, tense, dreamy), or your own file | `setup.sh` once |
| AI clips | Text- or image-to-video with OpenAI Sora or Google Veo | `OPENAI_API_KEY` or `GEMINI_API_KEY` |
| Review | Contact sheet of 12 frames plus checks for black frames, silence and clipping | ffmpeg |

Without any API key you get finished videos with voice and music. Keys are only for AI clips.

## Install

```bash
git clone https://github.com/007Haris/prism ~/.claude/skills/prism
# Fedora: sudo dnf install ffmpeg   Ubuntu: sudo apt install ffmpeg   macOS: brew install ffmpeg
bash ~/.claude/skills/prism/scripts/setup.sh   # voice + music: Python env in ~/.prism, ~340 MB model
export OPENAI_API_KEY=...   # optional: Sora clips
export GEMINI_API_KEY=...   # optional: Veo clips
```

Restart Claude Code. Needs Python 3.8 or newer. `setup.sh` needs Python 3.10 to 3.13 or [uv](https://docs.astral.sh/uv/), which fetches one. Check your setup with `python3 ~/.claude/skills/prism/scripts/prism.py status`.

## Use

Just ask:

| You say | Prism does |
|---|---|
| "Make a YouTube Short about how vaccines work" | Plans the scenes, writes each one, adds voice and captions, builds a 1080x1920 video and reviews it |
| "Animate our logo in 3D for an intro" | Writes a three.js scene from the template and renders it |
| "Turn these 5 photos into a slideshow with music" | Slow zoom on each photo, crossfades, music mixed under |
| "Add a drone shot of mountains at the start" | Shows the cost plan and generates the clip only after you approve |
| "Make the title slower" | Edits that one scene. The rebuild reuses everything that didn't change |

Videos come with a `-sheet.png` contact sheet and, when there are captions, a `.srt` file. Files are never overwritten.

## Commands

```bash
prism.py render scene.html --format shorts [--draft]   # one HTML scene -> mp4
prism.py build story.json [--dry-run] [--draft] [--yes] # storyboard -> finished video
prism.py clip "prompt" --duration 8 [--image start.png] # one AI clip (billed)
prism.py voice "text" --voice am_michael -o line.wav     # one voice line (local)
prism.py music --mood calm --duration 30 -o bed.wav     # one music track (local)
prism.py review video.mp4                               # contact sheet + checks
prism.py status | formats
```

Formats: `youtube` 1920x1080, `shorts` 1080x1920, `square` 1080x1080, `portrait` 1080x1350, `4k` 3840x2160, `dci` 4096x2160 (DCI 4K cinema). Videos can be any length; a 24-minute video is supported, music for long videos is a repeating ~90 s loop.

See [SKILL.md](SKILL.md) for the storyboard format and settings, and [references/scenes.md](references/scenes.md) for writing scenes.

## Costs

Code scenes, voice, music, images and your own footage cost nothing. Only AI clips are billed, by OpenAI or Google. Prism generates no clip without `--yes`, which Claude only passes after you approve the `--dry-run` plan. It caches every generated clip and voice line so a rebuild never pays twice.

## Test

```bash
bash tests/run.sh
```

12 offline tests run against a local fake server that stands in for OpenAI (Sora) and Google (Veo), and a fake audio helper in place of Kokoro, with real ffmpeg and Chrome renders at tiny sizes. They make no API calls and cost nothing.

## License

MIT
