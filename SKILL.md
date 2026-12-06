---
name: zoetrope
description: Video making. Builds videos from code-drawn scenes (canvas, SVG, three.js, CSS) recorded frame by frame in headless Chrome, plus optional AI clips (OpenAI Sora, Google Veo), an OpenAI TTS voiceover, burned-in captions, music and transitions, joined with ffmpeg. It reviews every render and checks for problems. Use when the user asks to "make a video", "make a YouTube Short / TikTok / Reel", "animate this", "make an explainer / promo / intro video", "turn this into a video", "add a voiceover", "render this three.js scene to mp4" or "generate a video clip".
---

# Zoetrope

Zoetrope makes videos you can repeat exactly. Every scene is an HTML page that draws frame `t` on request. Headless Chrome screenshots each frame, and ffmpeg encodes them. Rendering the same scene twice gives the same frames. AI clips, voice and music are optional extras.

Script: `scripts/zoetrope.py` in this skill's folder (normally `~/.claude/skills/zoetrope/scripts/zoetrope.py`). It uses only the Python 3.8+ standard library, plus `ffmpeg` and Chrome or Chromium. Run `python3 <script> status` first: it shows which tools and keys are present and never prints the keys.

## 1. Pin the brief

Before you build anything, settle these. Ask only for what you can't infer, in one message:
- **Format:** `youtube` 1920x1080, `shorts` 1080x1920 (Shorts, TikTok, Reels), `square` 1080x1080, `portrait` 1080x1350, `4k`.
- **Length** and **scene list:** one line per scene with what the viewer sees and hears.
- **Voiceover?** It needs `OPENAI_API_KEY`. Without a key, leave `say` out or use `"voice": false`, and the video has no voice.
- **AI clips?** They are billed and slow (minutes per clip). Use code scenes unless the user wants photoreal footage.

## 2. Write scenes

Each scene is a single self-contained HTML file. It sets `window.zoetrope = { duration, render(t) }`, and `render(t)` draws the frame at `t` seconds. Read `references/scenes.md` before writing one: it has the rules (no clocks, seeded randomness, fit the viewport) and patterns for canvas, three.js, SVG and CSS. Start from `templates/title.html` (2D canvas, kinetic title) or `templates/three.html` (three.js scene with a camera move).

Preview one scene quickly:
```bash
python3 <script> render scene.html --format shorts --draft -o preview.mp4
```

## 3. Storyboard and build

A storyboard is a JSON file. Scene paths are relative to the file.
```json
{
  "format": "shorts",
  "voice": {"name": "nova", "style": "warm, upbeat"},
  "music": "music.m4a", "music_volume": 0.15,
  "captions": true,
  "transition": "fade", "transition_duration": 0.5,
  "scenes": [
    {"html": "intro.html", "say": "Ever wondered how a zoetrope works?"},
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
Builds are cached in `.zoetrope/` next to the storyboard. A second build reuses every scene, voice line and clip that hasn't changed, so you never pay twice for a clip.

Run `python3 <script> formats` for every transition name.

## 4. Review: required

`render` and `build` finish with a review. It makes a contact sheet `<video>-sheet.png` with 12 frames and checks for black frames, silence and audio clipping. **Open the sheet with Read and look at it** before you tell the user the video is done. Fix anything broken: blank or cut-off text, a scene that didn't animate, text overlapping captions, or problems the review flagged. Re-run `review` on any video with `python3 <script> review video.mp4`.

## Other commands

- `clip "<prompt>" --duration 8 --format shorts [--image start.png] [--provider sora|veo] --dry-run`: makes one AI clip. Sora snaps to 4, 8 or 12s. Veo snaps to 4, 6 or 8s.
- `voice "<text>" --voice alloy --style "calm"`: makes one TTS line as mp3.

## Rules

- Never generate an AI clip without the user's approval. Clips are billed by their provider. Show the `--dry-run` plan first.
- Never print or log API keys. Never overwrite the user's files: outputs get `-2`, `-3`, ... suffixes.
- Captions burn in only if this ffmpeg has libass. If it doesn't, they go to a `.srt` file next to the video, and `status` says so.
- If a provider refuses a prompt or the request fails, report its error message verbatim. Don't silently rewrite the prompt to get around a safety filter.

## Settings (environment)

| Variable | Purpose | Default |
|---|---|---|
| `OPENAI_API_KEY` | Sora clips, TTS voice | none |
| `GEMINI_API_KEY` / `GOOGLE_API_KEY` | Veo clips | none |
| `ZOETROPE_VIDEO_PROVIDER` | `sora` or `veo` | whichever key is set |
| `ZOETROPE_SORA_MODEL` / `ZOETROPE_VEO_MODEL` / `ZOETROPE_TTS_MODEL` | model ids | `sora-2` / `veo-3.0-generate-001` / `gpt-4o-mini-tts` |
| `ZOETROPE_CHROME` | Chrome binary | auto-detected |
| `ZOETROPE_VCODEC` | ffmpeg encoder args, e.g. `-c:v libx264 -crf 20` | libx264, then libopenh264, then mpeg4 |
| `ZOETROPE_FRAME_TIMEOUT` / `ZOETROPE_CLIP_TIMEOUT` / `ZOETROPE_POLL_SECONDS` | seconds | 120 / 1200 / 10 |
