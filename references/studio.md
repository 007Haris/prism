# Editing existing video

Everything runs locally: yt-dlp downloads, faster-whisper transcribes on the CPU, ffmpeg cuts. Transcripts are cached next to the video (`<video>.transcript.json`), so later commands on the same file are fast. Whisper model: `--model tiny|base|small|medium` or `PRISM_WHISPER`. Use `base` by default and `small` when the speech is hard to hear.

## fetch
`fetch URL [--out-dir DIR] [--max-height 1080]`. Downloads a video with yt-dlp and prints the file path. Use it only for content the user owns or is allowed to edit.

## analyze: reverse-engineer a style
`analyze video.mp4 [--threshold 0.3] [--no-transcript]` writes to `--out-dir`:
- `<name>-style.json`: shots (count, median, min and max length, cuts per minute), loudness (LUFS, LRA, true peak), pauses, speech pace (words/s, words per sentence), hook (the first spoken sentence), colour (luma mean, p2-p98, saturation, a 5-colour palette) and camera motion.
- `<name>-storyboard.json`: a skeleton with one scene per shot, the same lengths, and the words spoken in each shot as `say`.
- `<name>-sheet.png`: a contact sheet of 12 frames.

Use the report as a recipe, not something to copy. Match the cut rhythm, pace, palette and loudness, then write new scenes and new words. Compare the numbers with `director.md` to explain why the source works.

## highlights: find clips in a long video
`highlights video.mp4 [--count 5] [--min 15] [--max 60]`. It scores transcript windows by speech rate, energy, questions, numbers and hook words in the first 3 s. A window that opens with "and", "so" or "but" loses points. It prints ranked candidates with start, end, score and text.
The score is a shortlist, not a decision. Read each text and keep clips that:
- make sense without the rest of the video
- start on a hook (a question, a claim or a number) and end on a finished sentence
- last 15-60 s for shorts

## cut: make a clip
`cut video.mp4 --start S --end E [--snap] [--reframe crop|blur] [--format shorts] [--x 0.5] [--captions] [-o clip.mp4]` (without `-o`, the clip goes to `~/Prism-Production/`)
- `--snap` moves the start and end to word boundaries, so no word is cut in half.
- `--reframe crop` makes a 9:16 crop around `--x` (0 = left, 1 = right). Use it when one speaker stays in place.
- `--reframe blur` fits the whole frame over a blurred, zoomed copy of itself. Use it for wide shots, slides and two speakers.
- `--captions` burns in captions that highlight each word as it is spoken.
After the cut, run `review clip.mp4` and open the contact sheet.

## transcribe
`transcribe video.mp4 [--lang en] [--print]` writes word-timed JSON. `--print` prints one timed line per segment. Use it to find quotes or to write a `say` line that matches existing footage.
