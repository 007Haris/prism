# Prism

![Prism: a Claude skill that makes videos from code](assets/banner.png)

A Claude Code skill for making and editing videos with code only. Ask Claude for "a 60-second YouTube Short about the Roman Empire" or "the 5 best clips from this podcast as vertical shorts", and Prism writes each scene as an HTML page, records it frame by frame in headless Chrome, and adds a local voiceover, music, captions and transitions with ffmpeg.

No API keys, no subscriptions, no Blender. It works with any Claude model (Opus, Sonnet or Haiku).

## What it does

| Part | How |
|---|---|
| Motion scenes | HTML that draws frame `t` (canvas, SVG, three.js, CSS), captured exactly in headless Chrome |
| Voices | [Kokoro](https://github.com/thewh1teagle/kokoro-onnx) running locally. Give each character a voice, blend voices, change speed and pitch |
| Music | Generated locally from a mood: calm, upbeat, tense, dreamy, epic, sad, mystery |
| Captions | Timed to each word, with the spoken word highlighted, burned in |
| Transitions | 12 ffmpeg transitions: fade, dissolve, wipes, slides, circleopen, zoomin and more |
| Director knowledge | `references/director.md`: hooks, pacing, shot sizes, camera moves, motion graphics, animation styles, anti-slop rules and sound levels |
| Reverse engineering | `analyze`: shot rhythm, pace, loudness, palette and hook, plus a storyboard skeleton |
| Clipping | `highlights` ranks moments in a long video. `cut` trims on word boundaries, reframes to 9:16 and adds captions |
| Review | A contact sheet of 12 frames plus checks for black frames, silence and clipping |
| Output | Final videos go to `~/Prism-Production/` (`PRISM_OUT_DIR`); previews, sheets and caches are cleaned up |

Formats: `youtube` 1920x1080, `4k` 3840x2160, `shorts` 1080x1920, `portrait` 1080x1350, `square` 1080x1080, `dci` 4096x2160. Videos can run up to 24 minutes.

## Install

```bash
git clone https://github.com/007Haris/prism ~/.claude/skills/prism
bash ~/.claude/skills/prism/scripts/setup.sh   # one time: voice, Whisper, yt-dlp (~500 MB, no account)
```
Fedora: `sudo dnf install ffmpeg-free`. Ubuntu: `sudo apt install ffmpeg`. macOS: `brew install ffmpeg`. You also need Chrome or Chromium. Restart Claude Code after installing.

Prism needs Python 3.8 or newer. `setup.sh` needs Python 3.10 to 3.13 or [uv](https://docs.astral.sh/uv/), which fetches a supported Python for you.

## Use

| You say | Prism does |
|---|---|
| "Make a 90 s reel about the Roman Empire" | Plans the scenes, writes them, adds a narrator, music and captions, then reviews the result |
| "A kid asks and a grandpa answers" | Gives each character their own voice through `cast` |
| "Make it look like this video" | Analyzes the video's rhythm and look, then builds new scenes in that style |
| "Find the best 5 clips in this talk" | Transcribes the talk, ranks the moments and cuts 9:16 clips with captions |

## Commands

```
prism.py render scene.html --format shorts [--draft]   # one HTML scene -> mp4
prism.py build story.json [--dry-run] [--draft]        # storyboard -> finished video
prism.py voice "text" --voice am_michael --pitch -1    # one voice line
prism.py music --mood epic --duration 60               # one music track
prism.py analyze video.mp4                             # style report + storyboard skeleton
prism.py highlights video.mp4 --count 5                # ranked clip candidates
prism.py cut video.mp4 --start 61 --end 92 --snap --reframe crop --captions
prism.py fetch URL | transcribe video.mp4 | review video.mp4 | status | formats
```

See [SKILL.md](SKILL.md) for the storyboard format and settings, [references/scenes.md](references/scenes.md) for writing scenes, [references/director.md](references/director.md) for direction and [references/studio.md](references/studio.md) for editing.

## Speed and heat

Frames are captured as JPEG, and Chrome renders in software so a discrete GPU stays asleep. Rendering pauses when the CPU goes over 85 °C (`PRISM_MAX_TEMP`). A rebuild reuses every scene, voice line and track that hasn't changed. Video is encoded on the Intel graphics chip (VA-API) when its driver is installed, which is about 2.6x faster than CPU encoding and uses about a third of the CPU; otherwise it falls back to the CPU. Fedora: `sudo dnf install intel-media-driver` from RPM Fusion. Set `PRISM_HWENC=0` to turn it off.

## Test

```bash
bash tests/run.sh
```

## License

MIT
