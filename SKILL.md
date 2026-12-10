---
name: prism
description: Video making and editing with code only, no API keys. Builds videos from code-drawn scenes (canvas, SVG, three.js, CSS) recorded frame by frame in headless Chrome, with a local Kokoro voiceover (a voice per character), generated music by mood, word-timed captions and transitions. Also reverse-engineers a video's style, finds the best clips in a long video and cuts them to vertical with captions. Use when the user asks to "make a video", "make a YouTube Short / TikTok / Reel", "animate this", "make an explainer / promo / intro video", "add a voiceover", "render this three.js scene to mp4", "clip this video", "find the best moments", "make shorts from this video", "copy the style of this video", "analyze this video", "make a 3D video", "3D product ad", "rotating 3D showcase", "animate a mechanical object" or "3D explainer".
---

# Prism

Prism makes videos from code. Every scene is an HTML page that draws frame `t` on request. Headless Chrome screenshots each frame and ffmpeg encodes them, so the same scene always gives the same frames. Voice, music, captions and transitions are added at build time. Nothing calls a paid API.

Script: `scripts/prism.py` in this skill's folder (normally `~/.claude/skills/prism/scripts/prism.py`), written `<script>` below. It needs Python 3.8+, `ffmpeg` and Chrome or Chromium. Voice, music and the editing commands use a private env made once by `bash <skill>/scripts/setup.sh` (Kokoro voice, faster-whisper, yt-dlp; about 500 MB, no account). Run `python3 <script> status` first.

## 0. Ask before building (always)

Every video request, remakes included, starts with questions. Never reuse earlier answers without asking; offer the last choice as "(last time)".
Use what the user already said (format, length, script, voice) and skip those questions. Ask only what changes the result; decide the rest and say what you assumed.

**Round 1: brief + route.** In one AskUserQuestion (up to 4 questions):
- **Route**: the four production routes below, each with its estimated build time *for this video* (scale the rates by length, pixels and fps). Put "(Recommended)" on the best one and give the reason in its description: why it suits, what it looks like, what is better elsewhere, and any limit.
- **Shape**: 9:16 portrait (Reels/TikTok/Shorts), 16:9 horizontal (YouTube), 1:1 square, 4:5 feed portrait.
- **Resolution**: 720p (fastest), 1080p (standard), 1440p, 4K (about 4x the time of 1080p).
- **Purpose + audience** if not clear from the request (ad, explainer, story, documentary, social hook), with platform and call to action.

| Route | Engine | Use it for | Build time (1080x1920 at 30 fps, 4-core laptop) |
|---|---|---|---|
| **1. 2D** | Canvas 2D, SVG, HTML/CSS in headless Chrome. No three.js | kinetic type, motion graphics, infographics, explainers, flat/paper/editorial | about 5 s per second of video; a 90 s reel about 29 min with voice and music |
| **2. three.js 3D** | three.js for everything, text and captions included (WebGL) | stylised 3D, organic shapes, particles, abstract worlds, characters | about 5-8 s per second |
| **3. Sculpta 3D fast** | Sculpta models, BoneDry animates, Jolteon realtime renders | products, machines, precise objects | about 15 s per second; glass looks solid |
| **4. Sculpta 3D path-traced** | same, Jolteon path tracer | glass, liquid, reflections, premium ads | about 80 s per second; best for short hero shots |

Routes never mix. One video, one route, one visual language: in route 2 all text is three.js (`captionPlane`, `textPlane` from `/_prism/captions.js`), never an HTML overlay; in route 1 no three.js. Clips and stills fit any route. Routes 3 and 4 need the engines: run `python3 <script> status` and if they are missing say so, show the install steps it prints and offer route 1 or 2. Never fake a render.

**Round 2: look and sound** (after round 1, one AskUserQuestion):
- **Style**: list every style in the chosen route's family from `references/director.md` section 4, by number and name with a one-line look. Recommend the best fit. The user may type any other.
- **Narrator voice**: warm female US (`af_heart`), deep male US (`am_onyx`), calm British male (`bm_george`), British female (`bf_emma`), plus "No voice" (text only). Other Kokoro voices: `af_bella af_nicole af_sarah af_nova af_sky af_river af_jessica af_kore af_aoede af_alloy am_michael am_adam am_eric am_liam am_puck am_echo am_fenrir am_santa bf_alice bf_isabella bf_lily bm_daniel bm_fable bm_lewis`.
- **Character voices**: only when the script has speaking characters. "Auto-cast" (Claude picks voices by age and gender, section 7 of the director guide) or "I'll choose".
- **Music mood**: `calm upbeat tense dreamy epic sad mystery`, or "No music".
- **References** (optional): screenshots, a video file or a URL to borrow the look from (see 1b).

## 1. Script first

Do not build anything before the script is final. If the user gave a script, use it word for word and only mark emphasis and pauses.
Otherwise write it as a scriptwriter, using `references/director.md` sections 1 and 5:
- a hook in the first line (no "Did you know", "In this video", "Welcome"), a turn in the middle and an ending that lands, not a summary;
- spoken English: short and long sentences mixed, contractions, concrete nouns, one idea a line; no "unlock", "seamless", "game-changer", "in today's world";
- the voice fits the job: a luxury ad whispers and leaves space, an explainer is quick and plain, a documentary is measured, a brand story is warm.
Show the script with an estimated length and pacing, wait for approval, then go on.
Delivery marks in `say`: `*word*` is stressed (and highlighted in captions), `[pause 0.6]` holds the voice, `...` is a breath.

## 1b. References (optional)

- Screenshots or images: open each with Read and note composition, palette, type, lighting and camera.
- Video file or URL: `python3 <script> fetch URL` (yt-dlp; only for content the user may use), then `python3 <script> analyze video.mp4` for cuts, pace, palette, motion and a contact sheet, and Read the sheet.
- If a source cannot be opened, say so. Never claim to have watched what you could not open.
Make a new piece in the reference's language (pacing, camera, caption treatment, palette), never a copy.
Reference downloads and extracted frames go in the build's scratch folder and are deleted with it. Never delete files the user gave.

## 2. Audio, then pictures

Order: script → voice → music, effects and ambience → visuals cut to the audio.
- Voice first: the build voices every line and times every word. Scene length follows the voice line, plus the crossfade into the next scene.
- Music follows the story through `"music_arc"`: energy points `"0:0.3,8:0.9,20:0.2"` (time:energy), so it can rise into the reveal and drop for a quiet line. Silence is allowed.
- Effects: `"sfx"` per scene, a list of `{"type": "whoosh|riser|impact|hit|tick|pop|shimmer", "at": seconds into the scene}`. A riser *ends* at `at`. Use them on cuts, reveals and on-screen hits, not on every word.
- Ambience: `"ambience": "room|wind|night|rain"` under everything, quiet.
Then write the scenes around the timing. Read `references/director.md` before planning: hook, pacing, shot sizes, camera moves, motion graphics, the style catalogue, the anti-slop checklist and sound levels. Every scene gets a planned shot and move; never one angle for the whole video. Read `references/scenes.md` before writing a scene.
Captions: `"caption_style": "punch|karaoke|statement|minimal"` (punch = 2-3 big words with a pop on the spoken word, for reels; karaoke = a soft pill with the spoken word lit; statement = big words rising one by one, for ads; minimal = quiet lower third for documentaries). The same style is drawn by every route.

## 3. Storyboard and build

```json
{
  "format": "shorts", "route": "2d",
  "voice": {"name": "am_michael", "speed": 1.0},
  "cast": {"kid": "af_bella", "elder": {"name": "bm_george", "pitch": -2, "speed": 0.9}},
  "music": "epic", "music_volume": 0.15,
  "music_arc": "0:0.3,8:0.9,20:0.2",
  "ambience": "night",
  "captions": true, "caption_style": "punch",
  "transition": "fade", "transition_duration": 0.5,
  "scenes": [
    {"html": "intro.html", "say": "For a thousand years, one city ruled the world."},
    {"html": "kid.html", "speaker": "kid", "say": "Why did it *fall*?", "transition": "slideleft",
     "sfx": [{"type": "whoosh", "at": 0}, {"type": "hit", "at": 1.2}]},
    {"image": "photo.jpg", "duration": 4, "zoom": true},
    {"video": "screen.mp4", "audio_volume": 0.3, "speaker": "elder", "say": "Watch closely."}
  ]
}
```
`route` is `2d`, `three`, `sculpta` or `sculpta-pt` (the four menu choices); the build refuses a scene that does not belong to its route. Route `three` scenes load `/_prism/captions.js` and draw captions with `captionPlane`; route `2d` scenes get captions drawn on a canvas over the page; Sculpta routes get the same styles burned in.

A 3D scene uses `"3d": "part.sculta"` (Sculta model) with optional `"motion": "rig.bd"` (BoneDry clip), `"orbit"` (camera degrees over the scene), `"az"`, `"el"`, `"fov"`, `"fill"` (how much of the frame the object fills, lower it if Jolteon reports clipping), `"lights"`, `"engine"` (`"realtime"` or `"pt"`) and `"spp"` (path-tracer samples, default 32). Read the Sculta, BoneDry and Jolteon SKILL.md files in the engines folder before writing models; don't guess their syntax. The engines run on CPU: the Intel UHD GPU lacks the ray-tracing support Jolteon's GPU backend needs.

Each scene has one source: `html`, `video`, `image` (a still with a slow zoom) or `3d`. A scene lasts its `duration` if set, else its source's length, extended to fit its `say` line (plus the crossfade out of it). The voice comes from the storyboard `voice`, then the speaker's `cast` entry, then the scene's own `voice`. A voice is a name or `{"name", "speed", "pitch"}`. Blend voices with `+`, as in `af_bella+af_nicole`. The top-level `transition` is the default for every scene; `"none"` (top level or per scene) makes a hard cut into that scene.

```bash
python3 <script> build story.json --dry-run   # plan
python3 <script> build story.json --draft     # half-size preview
python3 <script> build story.json             # final
```
Final videos go to `PRISM_OUT_DIR` (set to `~/EscaNor/Prism-Production` here; default `~/Prism-Production`) and never overwrite: a taken name gets `-2`. Drafts and contact sheets go to the temp dir. A clean build deletes its `.prism/` cache; if the review flags problems the cache is kept so the fix re-renders only what changed. Pass `--keep` while iterating.

**Cleanup.** Work in a scratch folder (`/tmp/prism-<name>/`): scenes, storyboard, downloaded references, extracted frames, voice and music files. After the final video is saved and its review is clean, delete that folder and `/tmp/prism/*-sheet.png`. Never delete the final video, files the user gave, anything outside the scratch folder, or anything when the build failed.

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
