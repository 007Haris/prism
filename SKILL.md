---
name: prism
description: Video making and editing with code only, no API keys. Builds videos from code-drawn scenes (canvas, SVG, three.js, CSS) recorded frame by frame in headless Chrome, with a local Kokoro voiceover (a voice per character), generated music by mood, word-timed captions and transitions. Also reverse-engineers a video's style, finds the best clips in a long video and cuts them to vertical with captions. Use when the user asks to "make a video", "make a YouTube Short / TikTok / Reel", "animate this", "make an explainer / promo / intro video", "add a voiceover", "render this three.js scene to mp4", "clip this video", "find the best moments", "make shorts from this video", "copy the style of this video", "analyze this video", "make a 3D video", "3D product ad", "rotating 3D showcase", "animate a mechanical object" or "3D explainer".
---

# Prism

Prism makes videos from code. Every scene is an HTML page that draws frame `t` on request. Headless Chrome screenshots each frame and ffmpeg encodes them, so the same scene always gives the same frames. Voice, music, captions and transitions are added at build time. Nothing calls a paid API.

Script: `scripts/prism.py` in this skill's folder (normally `~/.claude/skills/prism/scripts/prism.py`), written `<script>` below. It needs Python 3.8+, `ffmpeg` and Chrome or Chromium. Voice, music and the editing commands use a private env made once by `bash <skill>/scripts/setup.sh` (Kokoro voice, faster-whisper, yt-dlp; about 500 MB, no account). Run `python3 <script> status` first.

## 0. Ask before building (always)
Ask on every video request, including remakes and "the same video again": never reuse earlier answers without asking. Show the last choice as "(last time)" in the options.

Whenever the user asks for a new video, even with a full script, ask before building anything. Use AskUserQuestion in two rounds, up to 4 questions per round. Skip a question only if the user already answered it. Read the script first so you can suggest options that fit it, and put the best fit first with "(Recommended)".

**Round 1**
1. **Route.** Give each option the estimated build time for this video's length. Use the rates below and scale them by pixels and fps (see the note after this list).
   - **2D / three.js (fast):** code-drawn scenes in headless Chrome. About 5 s of build time per second of video for simple scenes, up to about 20 s for heavy three.js with voice and music. A 90 s reel took 29 min.
   - **3D engines, fast render:** Sculta models the parts, BoneDry animates them and Jolteon renders. About 15 s per second of video. Glass draws as solid. Objects and machines only, no characters.
   - **3D engines, path-traced:** real glass, refraction and soft shadows. About 80 s per second of video, so a 20 s ad takes about 30 min. Best for short hero shots only.
2. **Shape:** 9:16 portrait (Shorts/Reels/TikTok), 16:9 horizontal (YouTube), 1:1 square, 4:5 feed portrait.
3. **Resolution:** 720p (fastest), 1080p (standard), 1440p, 4K (about 4x the time of 1080p). Write the result as a storyboard `"size"` (short side x the shape). For example, 9:16 at 1080p is `"size": "1080x1920"`, 16:9 at 4K is `"3840x2160"` and 4:5 at 1080p is `"1080x1350"`. Width and height must be even.
4. **Style family**, then pick the style itself in round 2:
   - **Story & characters:** 1 Deep Dive 3D, 2 Night File 3D, 3 Inside Out, 4 Stick Story, 6 Tall Tale 3D / Cartoon-3D, 11 Storytime stick/cartoon, 25 Anime look.
   - **Explainer & data:** 7 3Blue1Brown math, 8 Kurzgesagt flat, 9 Vox collage, 10 Whiteboard RSA, 12 Kinetic typography / infographic, 13 Finance chart / keynote UI, 24 Minimal graphics.
   - **Handmade & history:** 5 Paper Atlas, 14 Clay/plasticine, 15 Felt stop-motion, 16 Paper diorama, 17 Chalk blueprint, 22 Art-movement recipes, 26 Documentary map / archive collage.
   - **Bold & product:** 18 Neon outline type, 19 Isometric card flight, 20 Glitch/VHS/retro, 21 Aurora gradient / glass product, 23 vidtsx presets, 27 Light-leak cinema / monochrome magazine.
   
   Put the full list for each family in its option description. The numbers match section 4 of `references/director.md`. For a 3D-engine route, still ask for a style: it sets the palette, lights and camera.

Round 1 time note: the rates are for 1080x1920 at 30 fps on a 4-core laptop CPU. Scale them by pixel count (720p about 0.45x, 1440p about 1.8x, 4K about 4x) and by fps.

**Round 2**
1. **Style:** in the question text, list every style in the chosen family with its number and a one-line look from `references/director.md` section 4. Offer the 3 that fit the script best as options. The user can type any other number through "Other".
2. **Narrator voice:** Warm female US (`af_heart`), Deep male US (`am_onyx`), Calm British male (`bm_george`), British female (`bf_emma`). Suggest the one that fits the genre. Other Kokoro voices: US female `af_bella af_nicole af_sarah af_nova af_sky af_river af_jessica af_kore af_aoede af_alloy`, US male `am_michael am_adam am_eric am_liam am_puck am_echo am_fenrir am_santa`, UK `bf_alice bf_isabella bf_lily bm_daniel bm_fable bm_lewis`. Choosing "No voice" makes a silent video with `"voice": false`.
3. **Character voices** (only if the script has speaking characters): "Auto-cast" (Claude picks a fitting voice per character, as in section 7 of the director guide), or "I'll choose" (then list each character with 3 suggested voices). Name every character in the question.
4. **Music mood:** offer the 3 moods that fit best from `calm upbeat tense dreamy epic sad mystery`, plus "No music".

After round 2, state in one line the route, size, style, voices, mood and estimated build time, then build. Don't ask again for anything already settled. If the user picks a 3D route and `python3 <script> status` shows the engines missing, show the install steps it prints and offer 2D instead; never fake a render.

## 1. Pin the brief

The script, or the user's description, gives the scene list: one line per scene with what the viewer sees and hears. Without a script, write one and show it in the round 2 message. Length can run from a few seconds to 24 minutes. Named formats (`youtube`, `4k`, `shorts`, `portrait`, `square`, `dci`) remain shortcuts for `"size"`.

## 2. Direct, then write scenes

Read `references/director.md` before planning. It covers the hook, pacing, shot sizes, camera moves, motion graphics, the style catalogue, the anti-slop checklist and sound levels. Read only the sections the job needs.

Each scene is one self-contained HTML file that sets `window.prism = { duration, render(t) }`. Read `references/scenes.md` before writing one: no clocks, seeded randomness, fit the viewport, plus three.js and canvas patterns. Start from `templates/title.html` (2D kinetic title) or `templates/three.html` (three.js with a camera move). To preview a scene fast:
```bash
python3 <script> render scene.html --format shorts --draft      # preview goes to the temp dir
```

## 3. Storyboard and build

```json
{
  "format": "shorts",
  "voice": {"name": "am_michael", "speed": 1.0},
  "cast": {"kid": "af_bella", "elder": {"name": "bm_george", "pitch": -2, "speed": 0.9}},
  "music": "epic", "music_volume": 0.15,
  "captions": true,
  "transition": "fade", "transition_duration": 0.5,
  "scenes": [
    {"html": "intro.html", "say": "For a thousand years, one city ruled the world."},
    {"html": "kid.html", "speaker": "kid", "say": "Why did it fall?", "transition": "slideleft"},
    {"image": "photo.jpg", "duration": 4, "zoom": true},
    {"video": "screen.mp4", "audio_volume": 0.3, "speaker": "elder", "say": "Watch closely."}
  ]
}
```
A 3D scene uses `"3d": "part.sculta"` (Sculta model) with optional `"motion": "rig.bd"` (BoneDry clip), `"orbit"` (camera degrees over the scene), `"az"`, `"el"`, `"fov"`, `"fill"` (how much of the frame the object fills, lower it if Jolteon reports clipping), `"lights"`, `"engine"` (`"realtime"` or `"pt"`) and `"spp"` (path-tracer samples, default 32). Read the Sculta, BoneDry and Jolteon SKILL.md files in the engines folder before writing models; don't guess their syntax. The engines run on CPU: the Intel UHD GPU lacks the ray-tracing support Jolteon's GPU backend needs.

Each scene has one source: `html`, `video`, `image` (a still with a slow zoom) or `3d`. A scene lasts its `duration` if set, else its source's length, extended to fit its `say` line (plus the crossfade out of it). The voice comes from the storyboard `voice`, then the speaker's `cast` entry, then the scene's own `voice`. A voice is a name or `{"name", "speed", "pitch"}`. Blend voices with `+`, as in `af_bella+af_nicole`. The top-level `transition` is the default for every scene; `"none"` (top level or per scene) makes a hard cut into that scene.

```bash
python3 <script> build story.json --dry-run   # plan
python3 <script> build story.json --draft     # half-size preview
python3 <script> build story.json             # final
```
Final videos go to `~/Prism-Production/` (`PRISM_OUT_DIR`) and never overwrite: a taken name gets `-2`. Drafts and contact sheets go to the temp dir. A build deletes its `.prism/` cache when done; pass `--keep` while iterating, so a rebuild redoes only what changed.

Work in a scratch folder (for example `/tmp/prism-<name>/`) for scenes and the storyboard. Once the user has the final video, delete that folder.

Voices: US `af_heart` `af_bella` `af_nicole` `am_michael` `am_fenrir`, UK `bf_emma` `bm_george` `bm_lewis`, and more with the `af_`/`am_`/`bf_`/`bm_` prefixes. For a child, use a light female voice with `pitch` +2 to +4. For an old man, use `bm_george` with `pitch` -2 and `speed` 0.9. Music moods are `calm` `upbeat` `tense` `dreamy` `epic` `sad` `mystery`, or give a file. Captions are timed to each word, and the spoken word is highlighted. Run `python3 <script> formats` for every transition.

## 4. Review: required

`render` and `build` finish with a review: a contact sheet of 12 frames (its path is printed), plus checks for black frames (a short fade at the start or end is not flagged), silence and clipping. **Open the sheet with Read before telling the user the video is done.** Fix blank or cut-off text, scenes that don't move and anything the review flagged. Re-run the checks with `python3 <script> review video.mp4`.

## 5. Edit existing video

Read `references/studio.md` for details. In short:
```bash
python3 <script> fetch URL                         # download with yt-dlp, only content the user may use
python3 <script> analyze talk.mp4                  # style report + storyboard skeleton with the same rhythm
python3 <script> highlights talk.mp4 --count 5     # ranked candidate clips from the transcript
python3 <script> cut talk.mp4 --start 61.2 --end 92.8 --snap --reframe crop --captions -o clip1.mp4
```
Read the highlight texts yourself. Pick clips that make sense alone and end on a finished thought.

## Other commands

- `voice "text" --voice am_michael --speed 1.1 --pitch -1 -o line.wav`: one voice line.
- `music --mood calm --duration 30 --seed 2 -o bed.wav`: one music track.
- `transcribe video.mp4 --print`: word-timed transcript (Whisper, local).

## Rules

- Never overwrite the user's files. New outputs get `-2`, `-3` suffixes.
- Make original work. Don't copy logos, characters or a living artist's signature style. Analyze another video's rhythm and look, but never re-upload its content.
- Rendering takes about one screenshot per frame. Tell the user the expected time for anything over 2 minutes.

## Settings (environment)

| Variable | Purpose | Default |
|---|---|---|
| `PRISM_HOME` | private env, voice model, Whisper models (`whisper/`) | `~/.prism` |
| `PRISM_PYTHON` | Python with numpy + kokoro-onnx | the setup env |
| `PRISM_CHROME` | Chrome binary | auto-detected |
| `PRISM_GPU` | `0` forces software rendering in Chrome | Intel GPU via Mesa (never the NVIDIA GPU) |
| `PRISM_FRAMES` | `png` for lossless frames | `jpeg` |
| `PRISM_VCODEC` | ffmpeg encoder args, e.g. `-c:v libopenh264 -b:v 12M` | Intel GPU (`h264_vaapi`) if it works, else libx264, libopenh264, mpeg4 |
| `PRISM_HWENC` | `0` turns off Intel GPU encoding | on |
| `PRISM_VAAPI_DEVICE` | Intel GPU render node for encoding | `/dev/dri/renderD128` |
| `PRISM_TTS_THREADS` | CPU threads for the voice model | 2 |
| `STACK_REPOS` | folder with the Sculta, Hullyeah, BoneDry and Jolteon repos for 3D scenes | `$PRISM_HOME/3d-engines` |
| `PRISM_WHISPER` | Whisper model: `tiny` `base` `small` `medium` | `base` |
| `PRISM_OUT_DIR` | where final videos go | `~/Prism-Production` |
| `PRISM_MAX_TEMP` | pause rendering above this CPU temperature (°C) | 85 |
| `PRISM_FRAME_TIMEOUT` | seconds per frame | 120 |
