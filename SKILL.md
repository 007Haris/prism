---
name: prism
description: Video making. Builds videos from code-drawn scenes (canvas, SVG, three.js, CSS) recorded frame by frame in headless Chrome, plus optional AI clips (OpenAI Sora, Google Veo), a local Kokoro voiceover and generated music (no API key), burned-in captions and transitions, joined with ffmpeg. It reviews every render and checks for problems. Use when the user asks to "make a video", "make a YouTube Short / TikTok / Reel", "animate this", "make an explainer / promo / intro video", "turn this into a video", "add a voiceover", "render this three.js scene to mp4" or "generate a video clip".
---

# Prism

Prism makes videos you can repeat exactly. Every scene is an HTML page that draws frame `t` on request. Headless Chrome screenshots each frame, and ffmpeg encodes them. Rendering the same scene twice gives the same frames. AI clips, voice and music are optional extras.

Script: `scripts/prism.py` in this skill's folder (normally `~/.claude/skills/prism/scripts/prism.py`). It uses only the Python 3.8+ standard library, plus `ffmpeg` and Chrome or Chromium. Voice and music run locally through `scripts/audio.py` in a private env that `bash scripts/setup.sh` creates once (numpy + kokoro-onnx, ~340 MB model download, no account). Run `python3 <script> status` first: it shows which tools and keys are present and never prints the keys.

## 1. Pin the brief

Before you build anything, settle these. Ask only for what you can't infer, in one message:
- **Format:** `youtube` 1920x1080, `shorts` 1080x1920 (Shorts, TikTok, Reels), `square` 1080x1080, `portrait` 1080x1350 (Instagram/Facebook feed), `4k` 3840x2160, `dci` 4096x2160 (cinema). Any length up to 24 minutes and beyond; long renders take time (about one frame per screenshot).
- **Length** and **scene list:** one line per scene with what the viewer sees and hears.
- **Voiceover and music?** Both are local and free. If `status` says voice + music are not set up, run `bash <skill>/scripts/setup.sh` once. Use `"voice": false` for a silent video.
- **AI clips?** They are billed and slow (minutes per clip). Use code scenes unless the user wants photoreal footage.

## 2. Write scenes

Each scene is a single self-contained HTML file. It sets `window.prism = { duration, render(t) }`, and `render(t)` draws the frame at `t` seconds. Read `references/scenes.md` before writing one: it has the rules (no clocks, seeded randomness, fit the viewport) and patterns for canvas, three.js, SVG and CSS. Start from `templates/title.html` (2D canvas, kinetic title) or `templates/three.html` (three.js scene with a camera move).

Preview one scene quickly:
```bash
python3 <script> render scene.html --format shorts --draft -o preview.mp4
```

## 3. Storyboard and build

A storyboard is a JSON file. Scene paths are relative to the file.
```json
{
  "format": "shorts",
  "voice": {"name": "af_heart", "speed": 1.0},
  "music": "upbeat", "music_volume": 0.15,
  "captions": true,
  "transition": "fade", "transition_duration": 0.5,
  "scenes": [
    {"html": "intro.html", "say": "Ever wondered how a prism works?"},
    {"image": "photo.jpg", "duration": 4, "zoom": true, "transition": "slideleft"},
    {"clip": "a drone shot over misty mountains at dawn", "duration": 8, "image": "start.png"},
    {"video": "screen-recording.mp4", "audio_volume": 0.3, "say": "Here it is in action."}
  ]
}
```
Each scene has exactly one source: `html`, `clip` (AI prompt), `video` (existing file) or `image` (still with a slow zoom). On a `clip` scene, `image` is the start frame. Each scene lasts as long as the longest of its `duration`, its source and its `say` line. AI clips keep the length the provider returns.

```bash
python3 <script> build story.json --dry-run      # plan, and how many billed clips it would generate
python3 <script> build story.json --draft        # quick preview at half size
python3 <script> build story.json --yes          # final; --yes only after the user approves billed clips
```
Voices: `af_heart` (default), `af_bella`, `af_nicole`, `am_michael`, `am_fenrir`, `bf_emma`, `bm_george`, `bm_lewis` and more (`af`/`am` US female/male, `bf`/`bm` UK). `music` is either a file or a generated mood: `calm`, `upbeat`, `tense`, `dreamy`. A mood track is seeded, so the same storyboard gives the same music.

Builds are cached in `.prism/` next to the storyboard. A second build reuses every scene, voice line and clip that hasn't changed, so you never pay twice for a clip.

Run `python3 <script> formats` for every transition name.

## 4. Review: required

`render` and `build` finish with a review. It makes a contact sheet `<video>-sheet.png` with 12 frames and checks for black frames, silence and audio clipping. **Open the sheet with Read and look at it** before you tell the user the video is done. Fix anything broken: blank or cut-off text, a scene that didn't animate, text overlapping captions, or problems the review flagged. Re-run `review` on any video with `python3 <script> review video.mp4`.

## Other commands

- `clip "<prompt>" --duration 8 --format shorts [--image start.png] [--provider sora|veo] --dry-run`: makes one AI clip. Sora snaps to 4, 8 or 12s. Veo snaps to 4, 6 or 8s.
- `voice "<text>" --voice am_michael --speed 1.1 -o line.wav`: makes one voice line locally.
- `music --mood calm --duration 30 --seed 2 -o bed.wav`: makes one music track locally.

## Rules

- Never generate an AI clip without the user's approval. Clips are billed by their provider. Show the `--dry-run` plan first.
- Never print or log API keys. Never overwrite the user's files: outputs get `-2`, `-3`, ... suffixes.
- Captions burn in only if this ffmpeg has libass. If it doesn't, they go to a `.srt` file next to the video, and `status` says so.
- If a provider refuses a prompt or the request fails, report its error message verbatim. Don't silently rewrite the prompt to get around a safety filter.

## Settings (environment)

| Variable | Purpose | Default |
|---|---|---|
| `OPENAI_API_KEY` | Sora clips | none |
| `GEMINI_API_KEY` / `GOOGLE_API_KEY` | Veo clips | none |
| `PRISM_VIDEO_PROVIDER` | `sora` or `veo` | whichever key is set |
| `PRISM_SORA_MODEL` / `PRISM_VEO_MODEL` | model ids | `sora-2` / `veo-3.0-generate-001` |
| `PRISM_HOME` | where `setup.sh` puts the voice env and model | `~/.prism` |
| `PRISM_PYTHON` | use this Python (with numpy + kokoro-onnx) for voice and music | the setup env |
| `PRISM_CHROME` | Chrome binary | auto-detected |
| `PRISM_VCODEC` | ffmpeg encoder args, e.g. `-c:v libx264 -crf 20` | libx264, then libopenh264, then mpeg4 |
| `PRISM_FRAME_TIMEOUT` / `PRISM_CLIP_TIMEOUT` / `PRISM_POLL_SECONDS` | seconds | 120 / 1200 / 10 |
