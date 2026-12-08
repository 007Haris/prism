# Prism director brain
Direct instructions for the model writing Prism scenes. Numbers come from the studied repos; items marked (own) are judgement calls, not from a source. Canvas default: 1080x1920 (9:16) @24-30 fps for shorts, 1920x1080 @30 for long-form. `render(t)` must be a pure function of t: seed every random choice (hash of index), never `Math.random()`, simulate particles once into arrays and look them up by t.

Shared helpers used by every snippet below:
```js
const clamp=(x,a=0,b=1)=>Math.min(b,Math.max(a,x)), lerp=(a,b,k)=>a+(b-a)*k;
const seg=(t,a,b)=>clamp((t-a)/(b-a));                    // 0..1 progress of t inside [a,b]
const ss=x=>x*x*x*(x*(x*6-15)+10);                        // smootherstep (camera glides)
const outExpo=x=>x>=1?1:1-Math.pow(2,-10*x);              // arrivals, long tail
const outCubic=x=>1-Math.pow(1-x,3), inCubic=x=>x*x*x;    // exits accelerate
const inOut=x=>x<.5?4*x*x*x:1-Math.pow(-2*x+2,3)/2;       // camera / colour floods
const spring=(x,z=.6,w=9)=>1-Math.exp(-z*w*x)*(Math.cos(w*Math.sqrt(1-z*z)*x)+z/Math.sqrt(1-z*z)*Math.sin(w*Math.sqrt(1-z*z)*x)); // z=damping ratio
const rng=i=>{let h=i*2654435761>>>0;h^=h>>>15;h=Math.imul(h,2246822519);h^=h>>>13;return (h>>>0)/4294967296}; // seeded 0..1
```

---
## 1. Story structure and pacing

### Hook (first 1-3 s)
- Frame 0 is a finished composition and the thumbnail: subject, payoff or one bold line already on screen. Never black, never a logo alone, no fade-in from black. Voice starts at frame 1-4 (reference channel in claude-animated-shorts: no intro, no logo, no outro, no CTA).
- Sentence 1 is the hook, no setup, 10-16 words. Three working forms: (a) a paradox stated as fact ("74 soldiers knocked down an iron bridge just by walking across it"), (b) "If you X, you'd Y" / "What happens if...", (c) the most surprising fact first, then rewind ("See, ...") (Tall Tale).
- The viewer decides in about 1 s: the change or the question arrives in the first beat. Many watch muted, so the picture alone must carry the hook.
- Never open with "Introducing", "Meet", "Welcome", "In today's video", or the brand. First two seconds are the densest of the film.
- Optional white flash (4 frames) right after the hook line to mark "now the story starts" (animated-shorts FLASH_AT).

### Shorts, 30-90 s (shot every 1.5-3.5 s, a new beat every 2-4 s)
Beat grammar, ~35-45 s (faceless-shorts-creator, make-short): HOOK 0-3.4 s -> SETUP (1-2 lines, present tense, concrete: time, named everyman, a number) -> optional QUIZ/pause card ~2.5 s -> REVEAL in 2-4 steps, each timed to a voice word -> TWIST -> LOOP/PAYOFF line.
Longer story short, 55-70 s (animated-shorts, 20/20 studied videos): hook paradox -> setting -> escalation 3-6 beats (doubt/mockery, stakes climb, 1-2 exaggeration jokes) -> one mystery beat ("Wait, ...?") -> pivot "You see," -> the real mechanism via an everyday analogy -> ironic payoff in the last 1-2 sentences. The video ends on the last word.
Share of runtime for a ~35 s piece (hyperframes story.md): hook ~8 %, tension ~12 %, reveal ~8 % (title lands at 20-30 %), proof ~40 % (3-6 verbs, one real task), payoff ~20 % (biggest visual moment, once, at 60-80 %), claim ~8 %, end ~8 %. Hold 0.3-0.75 s of quiet before the payoff; the process runs fast, the payoff plays at normal speed.
Survival / how-to shorts: numbered step cards, one picture per clause, cut every 1.5-3 s, hold the happy ending last.
Mystery/true-crime: slower, 3-5 s shots, pauses between sentences ~0.4 s, no gore, victims treated with respect.
What-if science: three worlds (real world -> x-ray/diagram -> inside/macro -> back out for the end).

### Long-form, 5-25 min (own judgement, anchored by two data points)
Data points: a 12 min narrated anime documentary was ~40 scenes (about 18 s average per scene, make-an-anime full-episode.md); an explainer scene is ~19 spoken words / ~9 s, at most two scenes may run 26 words / 12 s (hyperframes film.md); a 20 s cold open has 5-7 beats, a 1 min act 12-20 (make-an-anime), so one beat is 3-4 s.
Structure (own): cold open 15-30 s (the single most surprising image + question, no title card) -> promise in one line -> 3-6 chapters of 60-240 s each. Every chapter: a mini-hook, escalation, one visual "set piece", a chapter payoff, a one-line bridge to the next. Put the biggest payoff at ~75-85 %, not the end; end with the single idea in one line, then silence/room tone 1-2 s. Re-hook every 30-45 s (new world, new scale, a question, a reversal). Alternate density: a tight montage (shots 0.13-0.8 s) then a held demo (7-10 s on one framing). Change the visual device every chapter (map -> diagram -> collage -> 3D object) so the film is not one trick repeated.
Build order for long films: voice and music first, then the opening and the emotional peak, then the rest (proves the look early).

### Narration
- Speech rate: Kokoro/TTS ~2.2-2.7 words/s at speed 1.0 (hyperframes measured 2.2; faceless-shorts-creator plans 2.7 with slack; local faceless-shorts: 90-110 words for 35 s = 2.6-3.1). Human fast narrators on the reference channel run 3.5-4.1 w/s; do not plan Kokoro above 3.0 (needs time-stretch >1.1 and sounds squeezed). Budget: 30 s ~ 80-90 words, 60 s ~ 160 words, 90 s ~ 220 words, 10 min ~ 1400-1600 words.
- Sentences ~13 words median (range 6-20), contractions, plain words, a connecting word ("so", "but", "which means"), written to be said, numbers written as spoken ("seven"). If it sounds like captions, rewrite it.
- One idea per sentence, one picture per clause. Never describe what the viewer already sees. The screen never repeats the spoken sentence word for word.
- Reveal each visual when the voice names it, across the back half of the scene. Everything on screen in the first quarter then frozen = slideshow.
- Visual reaction lands 0-3 frames BEFORE its word (animated-shorts); sound peak lands 1 frame AFTER its picture (hyperframes).
- If the voice runs longer than the visuals, trim the script; never stretch motion to fill it.

### Payoff and ending
- Payoff = the biggest visual moment, once, 60-80 % in, already moving, preceded by a 0.3-0.75 s hold and (if a riser is used) the riser.
- Shorts end on the payoff line with a clean visual loop: last frame == frame 0, the payoff dissolving back into the intro. Trim the tail: end shortly after the payoff, no dead air.
- No engagement-bait CTA ("comment below", "which one next", "like and subscribe"). If a CTA is truly required (product video), hold the end card 2-3 s and build it (mark carried in, name types on).
- Last title/line holds at least 2 s. Closing image echoes the opening image (callback twist).

---
## 2. Shot grammar

### Angles and sizes (what to use when)
| Shot | Use it for | Prism note |
|---|---|---|
| Extreme wide / establishing | place, scale, year; 2-3 s; never blurred (wides stay sharp) | three.js fov 45-60, camera far; 2D: scene at scale 1 |
| Wide / full | action with ground contact, a crowd, geography | whole body + floor visible |
| Medium | dialogue, action, default storytelling shot | waist up; ~60 % of shots |
| Medium close-up / close | emotion, reaction, the key object; head radius ~1/3 of frame height for a reaction | drop the background to flat colour + vignette (storytime) |
| Extreme close-up / insert | a number, a screen, an eye, evidence; 0.8-1.5 s | fov 20-30, shallow DOF |
| Eye level | neutral, honest, explainer | default |
| Low angle (camera below, looking up) | power, threat, a looming thing, hero reveal | camera y 0.3-0.6 m; dutch optional |
| High angle | vulnerability, overview of a process | camera y above, look down 20-40 deg |
| Bird's-eye / top-down | maps, layouts, diagrams, routes, board states | camera straight down, up-vector (0,0,-1) |
| Dutch tilt | falls, unease, drama beats; 4-5 deg roll, never full-time | `camera.rotation.z`; 2D: rotate wrapper |
| Over-the-shoulder / POV | the inside of an experience (blood vessel fly-through) | fly through, do not orbit |
Rules: cut on a big jump (wide -> close), glide for small changes. Jump-in = same camera, hard cut to ~1.9-2x closer for the punchline or the realisation (same world canvas, only the camera changes). One hero object beats a crowd. Use 3-5 transition kinds per film, each caused by something on screen; at most a third of beat seams are hard cuts; two worlds never crossfade into each other.
Camera behaviour baselines (animated-shorts, measured): camera holds ~80 % of frames; moves are ease-out bursts; smootherstep glides 18-40 frames; every hold creeps in 0.15-0.35 %/frame, 0.6 %/frame on punch words; no static hold >= 4 frames; impact kick flips sign every frame and decays over 7 frames; rolls 4-5 deg; foreground prop in ~1/3 of shots; depth of field on ~1/3 of screen time (close-ups and inserts), wides sharp. Deep Dive 3D: the camera never stops moving, focus on the subject, aperture 0.003-0.006.
No idle wobble: breathing/floating sine loops standing in for motion are banned as "sustained motion" (hyperframes). A landed title is dead still; motion moves to the next element or the world behind.

### Camera moves: three.js (all driven by t) and 2D fake
Convention: a shot has start `a`, duration `d`; `k=seg(t,a,a+d)`. Camera is a THREE.PerspectiveCamera; call `camera.updateProjectionMatrix()` after fov changes. 2D fake: draw the whole scene into a layer, then `ctx.translate(W/2,H/2); ctx.scale(s); ctx.translate(-cx,-cy)` (CSS: `transform: translate(-cx px,-cy px) scale(s)` with `transform-origin: center`). Scale 1.0-1.15 hides edges; draw the layer 10 % oversized.

**Push-in** (attention, importance; default hold creep)
```js
const e=ss(k); camera.position.set(0,1.4,lerp(7,4.2,e)); camera.lookAt(0,1.2,0);
// hold creep: z -= 0.0025*(t-a)*7 ; 2D: s = 1 + 0.0025*(frame-startFrame) (0.15-0.35 %/f)
// 2D: s=lerp(1,1.35,ss(k)); focus point stays at screen centre (cx,cy = subject)
```
**Pull-out** (reveal context, end of a beat): same as push-in reversed: `z=lerp(4,9,ss(k))`; start tight on the detail, end wide. 2D: `s=lerp(1.5,1,ss(k))`. Use for "result first, then show where it came from".
**Pan** (follow, survey, connect two subjects; keep at most ~25 px/frame at 720p peak)
```js
const x=lerp(-3,3,ss(k)); camera.position.set(x,1.6,6); camera.lookAt(x,1.5,0);   // truck (translate)
// true pan (rotate): camera.rotation.y = lerp(.35,-.35,ss(k));
// 2D: ctx.translate(-lerp(0,W*.6,ss(k)),0) on the scene layer; each parallax layer * depth (0.2 far .. 1.2 near)
```
**Tilt** (reveal height, "look up at"): `camera.lookAt(0, lerp(0.5,5,ss(k)), 0)` with position fixed; 2D: translate Y of the tall scene layer.
**Orbit** (show a 3D object; use a PARTIAL arc 20-70 deg, a full spin reads as a stunt)
```js
const ang=lerp(-0.5,0.4,ss(k)), R=6; camera.position.set(Math.sin(ang)*R,1.8,Math.cos(ang)*R); camera.lookAt(0,1.2,0);
// slow background stage orbit: 3-5 deg/s. 2D fake: skew/scaleX of an isometric card stack, or parallax layers moving opposite
```
**Crane** (rise to reveal layout or fall into a scene)
```js
const e=inOut(k); camera.position.set(0,lerp(0.8,9,e),lerp(5,8,e)); camera.lookAt(0,lerp(1.2,0,e),0);
// 2D: translateY(lerp(0,-H*.4,e)) + scale 1 -> 0.8 (top-down feel)
```
**Dolly zoom / vertigo** (dread, realisation; 1-2 s): move the camera while changing fov so the subject keeps its size and the background stretches.
```js
const d=lerp(10,4,ss(k)), h=2.0;                        // h = half-height of subject plane in world units
camera.position.z=d; camera.fov=2*Math.atan(h/d)*180/Math.PI; camera.updateProjectionMatrix(); camera.lookAt(0,1,0);
// 2D fake: subject layer scale constant, background layer scale = lerp(1,1.6,ss(k)) (and slight blur)
```
**Whip pan** (transition, 6-12 frames; cut at the fastest frame, new shot enters mid-motion in the same direction)
```js
const e=k<.5?inCubic(k*2)/2:1-inCubic((1-k)*2)/2;        // accelerate, cut at k=.5, decelerate
camera.rotation.y = lerp(0,-1.4,e) + (k>.5?2.8:0);       // second half is the new shot's pre-rotation
// motion blur: render N=6 sub-frames at t+/-shutter (shutter 180 deg = half a frame) and average, or 2D: ctx.filter=`blur(${12*Math.sin(Math.PI*k)}px)` horizontally via CSS `filter:blur()` on a stretched layer (scaleX 1.15)
```
**Handheld shake** (documentary/urgent only, tiny; the animated-shorts reference uses NONE, so default off)
```js
const n=(f,i)=>Math.sin(t*f+i*7.1)+.5*Math.sin(t*f*2.3+i*3.7);
camera.position.x+=0.012*n(1.3,0); camera.position.y+=0.012*n(1.7,1); camera.rotation.z=0.004*n(0.9,2);
// impact kick instead: frame f after hit: amp*(-1)**f*Math.exp(-f/3), over 7 frames. 2D: translate(amp*(+-1), amp) on the whole layer
```
**Rack focus** (shift attention between depths; 0.4-0.8 s ease-in-out): three.js BokehPass (or `postprocessing` DepthOfFieldEffect): `bokeh.uniforms.focus.value=lerp(4,9,inOut(k))`, aperture 0.003-0.006. Cheaper: two renders (fg, bg) and CSS `filter:blur()`. 2D fake: `bgLayer.filter=blur(${lerp(0,12,e)}px)`, `fgLayer.filter=blur(${lerp(12,0,e)}px)`; blur strengths at 1080 wide: close-up 12-14 px, medium 10-12, wide 0.
Moves must have a cause: finish on the object being named; point the move at the thing the sentence is about. A seam keeps the same axis and direction across the cut and enters mid-motion (hyperframes Vector Law); pick ONE dominant direction for the film (default: left = "next beat"); up = reveal; Z-forward = going deeper; Z-back = arrival.

---
## 3. Motion graphics patterns
Global timing (hyperframes motion.md + own): fast move 0.3-0.6 s; arrivals use long-tail eases (`outExpo`/`outCubic`), exits are 40-50 % shorter than entrances and accelerate (`inCubic`); camera moves and colour floods ease both ways (`inOut`). Stagger: letters 1 frame apart, words 60-120 ms, list items 40-80 ms. Overlap: start the next element when the previous is 30-50 % done. Springs by damping ratio: 1.0 none, 0.7-0.85 premium, 0.4-0.6 playful, <0.3 cartoon; position/scale may bounce, opacity and colour never. Motion blur on fast movers: 6-12 px for text-size, 15-20 px full-frame. Held read time: 0.5 s + 0.3 s per word; last line >= 2 s. Hard cap: at most 6 words per line (explainers up to ~10); one line at a time.

**Kinetic typography** (per-word entrance varies within a film; do not use fade+slide-up everywhere). Options: (a) blur 6px->0 and opacity 0->1 in 0.13 s, 0.067 s apart, no translate; (b) per-word light grey -> ink, 0.07-0.1 s apart; (c) whole-line blur 8->0 in 0.13-0.2 s; (d) per-letter 0.1 s for a name; (e) slot-machine roll of one word, 0.1 s per roll. Hero words fill 60-90 % of width, quiet lines 2.5-4 % of frame height, titles 4-9 %. One accent-coloured word per line, and it is the word being said.
```js
words.forEach((w,i)=>{const k=outExpo(seg(t,t0+i*.09,t0+i*.09+.28)); ctx.globalAlpha=k; ctx.filter=`blur(${(1-k)*6}px)`; ctx.fillText(w.text,w.x,w.y);});
```
**Captions** (if used): 1-3 words (Tall Tale 1 word) swapped hard on the spoken word, no easing; white bold sans + black stroke ~1.5-3 px + soft shadow, exactly one coloured word; 2-4 words typed for mystery; position y~1340-1560 on 1920 (keep out of the bottom ~340 px; platform safe area: 120-888 px across, 288-1248 px down for vital content). Auto-shrink to fit. Captions are an overlay, never a reserved band.
**Lower third** (name/place/date): in 0.4 s `outExpo` slide 40 px from left with 0.25 s accent bar wipe (scaleX 0->1, origin left); hold 2.5-4 s; out 0.2 s `inCubic`; typewriter dates stamp top-left. Max 2 lines, 3-5 words each.
**Number counter**: the number is the biggest thing on screen, tabular figures (`font-variant-numeric: tabular-nums`), count-up 1.2-1.6 s `outExpo`, then hold >= 1 s; the number is earned by the previous scene, then made physical (a count becomes a skyline). One number at a time. Add a small source line. `Math.round(lerp(0,N,outExpo(seg(t,t0,t0+1.4))))`.
**Chart that draws in**: build in reading order: frame/axes (0.4 s) -> reference line -> data draws (0.8-1.2 s `inOut`) -> one annotation on the point that matters. Line: `ctx.setLineDash([L,L]); ctx.lineDashOffset=L*(1-k)` (SVG: `stroke-dashoffset`). Bars grow from baseline with 40-80 ms stagger. Highlight one series, grey the rest, annotate on the mark, no legends, no pie charts, no KPI-card grids.
**Map route**: bird's-eye map first (where -> who -> what); route as a dashed crimson path drawn in 1.5-3 s, vehicle/pin travels `path.getPointAtLength(L*ss(k))` and the camera follows with a 0.3 s lag; pins pop in 0.12 s with a 6 % overshoot; labels 1-2 words; use invented coastlines unless real geometry is given.
**Highlight box / circle / underline**: wipe from left 0.25-0.4 s `outCubic`; highlighter = translucent (`multiply`, 40-55 % alpha) rect slightly skewed; red hand-drawn circle = stroke draw-on in 0.35 s along an ellipse path with slight wobble; label appears when the circle completes. Rotate reveal verbs (appear, push-in, pan-to-next, highlight sweep, stamp, tear) - never the same slide-in -> typed label -> red circle more than 3 times in a row.
**Split screen**: divider wipes in 0.4 s `inOut` (or panels slide from opposite edges and meet); before/after: static frame, a wipe handle moves 0 -> 100 % over 1.2 s; each side its own accent colour; label each side once.
**Parallax layers**: 4-6 planes (sky, far, mid, near, foreground prop); x offset = `camX * depth` with depth 0.1/0.3/0.6/1.0/1.4; nearer layers also scale more on a push-in; drop shadow `0 10px 8px` at 35 % black for cut-paper; foreground blurred prop in 1/3 of shots.
**Particle accents**: sparkles on impact, dust puffs, speed lines, confetti: 12-40 particles, life 0.4-0.9 s, seeded from event index, `1-inCubic(age)` fade; emitters fire exactly on the causing frame. Glows and bloom only on emissives; effects that look pasted on top of a painted scene should be sold with a cut, a jolt, a flash and sound instead.
**Timeline bar / progress**: thin bar (4-6 px) along the safe edge, fills linearly with t, ticks at chapter points; or a date ribbon that slides in at each era (gold ribbon, 0.5 s `outExpo`). Step cards: pop in with spring z=0.5 on the word "step one".
**Seam transitions** (hyperframes cut-the-curve): zoom-through 0.4 s total (exit scale 1->1.2, blur 0->10 px, opacity to 0.15 in 0.2 s `inCubic`; entry 0.75->1, blur 10->0, `outExpo` 0.5 s); inverse zoom the mirror; waterfall cut word by word: exit 0.34 s `power4.in` with +22 ms stagger, entry 0.3 s `power4.out`. Card-to-world: a card grows past the frame in 0.65 s `inOut` while the surroundings blur ~15 px.
**Cut on a beat** (music-led pieces): frames per beat = fps*60/BPM; compute each beat as `round(i*fps*60/BPM)` (not repeated addition); cut on the beat, change layout on the bar; at 120 BPM a letter stagger of 1/16 note = 125 ms.

---
## 4. Animation style catalogue
Format: description | palette | type | light | motion | medium | source.

**A. From the local faceless-shorts skill (9:16, 24 fps, Kokoro voice)**
1. Deep Dive 3D - sculpted soft-clay stylized people in warm sunlit sets, glowing x-ray cutaways, camera journeys inside vessels. | warm sun, x-ray cyan `#4FD1E8` only inside glass, blood red `#B8283A` | bold sans captions sentence case, 1-3 words, one yellow word, y 1480 | warm low sun, cyan inside, ACES tone, soft shadows, DOF, bloom, vignette+grain | camera always moves (push/orbit/drift), cut on a word to jump worlds, no gore | three.js (SDF-meshed shapes + post) | faceless-shorts.
2. Night File 3D - true-crime/mystery, one light per scene, faceless witnesses near-black with thin red rim, the subject glows red. | near-black, cream, single red | FreeMono typewriter, 2-5 words typed letter by letter, y 1560 | ONE light source with visible cone, film grain | slow 3-5 s shots, push-ins, longer pauses (gap 0.4 s); evidence inserts (case file, polaroid, red circle, UNSOLVED stamp) | three.js + canvas overlay | faceless-shorts.
3. Inside Out - flat 2D "what happens if" explainer, simple hero, x-ray cutaways. | skin `#E8B89A`, organ pink `#E57A8A`, danger red `#D62839`, x-ray cyan `#4FD1E8`, yellow `#FFD43B`, bg `#F4F1EA`, ink `#1A1A1E` | bold caption, one yellow word | flat; depth from darker/lighter tone only, no gradients/blur | cut every 1-3 s, camera always moving, red = danger only | canvas 2D / SVG | faceless-shorts.
4. Stick Story - black stick people with big white acting eyes in flat rooms (day/night variants), gold numbered step cards. | ink black people, gold = steps, red = danger, green = safe | sentence case on dark rounded bar, 2-4 words, y 1690 | night rooms give people a soft warm glow | eyes react first, then body; cut every 1.5-3 s | canvas 2D / SVG | faceless-shorts.
5. Paper Atlas - history in cut paper on aged parchment, crimson routes, gold date ribbons, wax seals. | parchment, crimson (routes/fire/key word only), gold (dates/seals only), navy night wash | serif on torn paper strip, 2-4 words, one crimson word | paper edge + soft drop shadow | maps first (where, who, what), no violence shown, objects/places/consequences | SVG + canvas | faceless-shorts.
6. Tall Tale 3D / Cartoon-3D short - flat bean-head 2D people in a saturated painted 3D world with thin black ink on geometry. | saturated, sky top ~`#5e93d9`, golden `#ffd08a` horizon with violet-blue shadows (never brown), ink `#0b0a0c` ~3 px, character ink plum `#241726` | one word at a time, white heavy sans (Inter Black) + black edge, centre | warm key + blue/purple shadows, window light pools, fog = horizon colour, bloom threshold 1.0 | camera moves every shot, whip pans, dutch 4-5 deg, DOF on eyes, blinks every 0.5-2.3 s, walk bob 3-7 % | three.js (billboard cards + toon ink post) | faceless-shorts + claude-animated-shorts.

**B. Explainer grammars (huashu-art-motion, via openmotion)**
7. 3Blue1Brown math - pure black, only the object being discussed, shapes morph into the next concept, almost no cuts. | `#000`, BLUE_C `#58C4DD`, RED `#FC6255`, YELLOW `#FFFF00`, TEAL `#5CD0B3`, GREEN `#83C167`, saturate x1.5; max 4 semantic colours, one colour = one concept | thin serif/math, 2 text items max on screen | flat | transform A->B, animation 1-3 s then hold 1 s; wait = static; stroke 4 px, grid 2 px / 1 px at 25 % | canvas / SVG | huashu t1.
8. Kurzgesagt flat - an abstract idea drawn as one concrete object in a glowing zoomable world, camera travels between scales. | deep navy/purple bg with saturated glow accents (own) | rounded geometric sans | glow, gradient shading, stars/particles always drifting | ambient layer may always move; subject changes only on voice cues then holds | canvas / SVG | huashu Y1.
9. Vox collage - real clippings, photos, documents on a tabletop, camera like an investigator's eye; pen strokes in steps. | paper/cream + highlighter + red circles | typed labels | desk top-light, paper shadows | read-text always on the top layer; rotate reveal verbs; do not replay the same action after a push-in | canvas / CSS layers | huashu Y2 + faceless-shorts-creator make-vox.
10. Whiteboard RSA - a hand writes and draws on one big board, camera moves over it (about 5.3 moves/min), final pull-out shows the whole argument. Minute Physics variant: one page per sheet, hard-cut page swap (~8.1/min), static camera. | white board, black/blue marker, one accent | handwriting, <= 1 line per statement | flat | stroke draw-on 0.5 s, 20-40 ms stagger, push-in 2-2.5x over 0.8-1 s, notes 0.4-0.6 s | SVG stroke-dash / canvas | huashu Y3, openmotion hand-drawn-explainer (paper `#E9E9E6`, ink `#1E1E1E` 3-5 px, flat greys `#C9C9C4`).
11. Storytime stick/cartoon - narration is the star, character snaps between poses in ~0.1 s then freezes; reaction close-up in the silence after a joke (hold 0.8-1.5 s). | low-sat bright background (wall `#DCE9EC`, table `#E2C29B`, floor `#E8DCC8`), character line >= 2x background line | speech bubbles optional | flat | 70 % of frames static; micro-motion <= 1-2 %; jump-in 1.9x for punchline; head radius ~1/3 frame on reaction | canvas 2D / SVG | huashu y4.
12. Kinetic typography / infographic - words are the actors: a big word slams on each stress, one focus at all times, background texture keeps moving, landed word still. | rounded rects r=26, 64 px grid bg, accent highlighter skew 0.18 | heavy sans, hero word fills 60-90 % width | flat | stagger 1/16 note, spring per glyph | canvas / CSS | huashu y5, openmotion bold-type/giant-flip/echo-stack/electric-impact type.
13. Finance chart / keynote UI - gradient UI cards, chart drawing in, number counters. | dark or white; one accent | grotesque | soft shadows | see section 3; do not tilt product UI into 3D | CSS / SVG | huashu t2/t3, hyperframes data.md.

**C. Material looks (openmotion recipes; all code-drawn)**
14. Clay/plasticine - lumpy rounded shapes, top-left highlight, grounded shadow. | mint sky `#A6D8CB`, grass `#7DB86A`, soil `#A9784F`, water `#3C8FD1`, sun `#F2A93B`, text `#5A2E1A` | rounded sans (Fredoka) on clay plaques | top-left key | animate on twos (hold 1/12 s), grow with 5-8 % overshoot over 2-3 s, loops 0.9-1.6 s staggered 300-400 ms | canvas / SVG filters | openmotion clay-explainer.
15. Felt stop-motion - wool felt with cream dashed stitching 6-9 px inside shapes. | rose `#E7B49B`, teal `#3E8E8A`, tomato `#C8553D`, mustard `#F2D27A`, wood `#9A6A47` | Fredoka on stitched banners | soft drop shadows | pose hold 1/12 s + <2 px wobble; hop in with 1-2 bounces / 900 ms; payoff shape held 1 s | canvas | openmotion felt-stop-motion.
16. Paper diorama - 4-6 paper planes with soft shadows, pop-up layering. | dusk sky `#E58E5A`->`#F6DDB2`, sea `#2C5466`, hills `#7C918F`, buildings `#C9A27E`/`#B9805F`, night `#1E2F4C` | display serif on torn label + spaced sans kicker | paper grain ~30 % multiply | layers rise back to front 280 ms apart (700-1000 ms each), 6-8 % total push, change via light not cuts, hold 1.5 s | CSS layers / three.js orthographic | openmotion paper-diorama.
17. Chalk blueprint - chalk lines on dark blue grid. | `#13202E`, chalk `#DCE6EF` 1.5-2 px, cyan `#3AA0F0`, 40 px grid at 8 % | thin geometric sans, wide tracking | none | line draw 400-900 ms, nodes pop 120 ms, captions type 25-35 chars/s, drift <= 20 px/s | SVG | openmotion chalk-blueprint.
18. Neon outline type - 2 px amber `#FF8F3D` outlines with blur glow on near-black `#0C0A10`; letters flicker on; frames scale-draw 1.5 px lines. | amber on near-black | heavy grotesk caps | glow blur 8-16 px at 60 % | each word in/out alone, stroke-dash draw 400-800 ms | canvas / SVG | openmotion neon-outline-type.
19. Isometric card flight - cards (rotateX ~55 deg, rotateZ ~-40 deg) fly in on diagonal, 120 ms stagger, hero card scales to 70-80 % of frame. | flat saturated cards | large lowercase grotesque | soft shadow | transitions = cards sweep diagonally | CSS 3D / three.js ortho | openmotion isometric-card-flight.
20. Glitch/VHS/retro - RGB split 4-12 px, scanlines, line dropout, jittered clone slices; flicker in 2-4 frames; synthwave grid / vaporwave pink-cyan. | near-black, magenta/cyan | mono/wide grotesk | CRT bloom | glitch only on hits and gaps in the voice | canvas + shader / CSS | openmotion glitch-logo-sting; huashu 26_vaporwave.
21. Aurora gradient / glass product - blurred gradient blobs drifting on plum-black `#0B0610`, 3D-tilted dashboard card landing in 900 ms. | magenta `#E8459A`, amber, plum | clean geometric sans 600 wt | soft shadow, glass blur | blobs drift 6-10 s loops | CSS | openmotion aurora-gradient. Avoid default indigo (see 5).
22. Art-movement recipes (35 coded styles: cave, egypt, impressionism, 8-bit, pop halftone, ukiyo/ink wash `#efe6d0` paper, ghibli watercolour wash, rubber-hose 1930s, shadow puppet, shinkai light, vaporwave...). | per recipe | n/a | per recipe | keep a lot moving (reviews flagged static frames: aim >= 0.4 mean frame diff) | canvas 2D | huashu-art-motion art-styles-1/2.
23. Presets from vidtsx: minimalist `#FAFAFA/#18181B/#3B82F6`, memphis (`#FF6B6B #4ECDC4 #FFE66D`, confetti), neo-brutalism (3-4 px black borders, `4px 4px 0 #000` shadows, `#FF5C00`), glassmorphism (frosted `backdrop-filter`, `#667eea->#764ba2`), neon/cyberpunk. | listed | n/a | listed | n/a | CSS / canvas | faceless-shorts-creator style-presets.
24. Minimal graphics (dots, rings, flows, converge/spread/branch patterns for abstract ideas) 5-7 s silent; Map-route (two places, route draws itself, vehicle travels); Breakdown (exploded view of a product with labelled parts, 3.5 s explode); Graph (animated bar/line from the user's numbers); Stick-figure (1-4 characters acting a 5-7 s answer, last beat is the payoff held to the end). | per spec | n/a | n/a | beats spec'd in seconds | canvas / SVG / three.js | claude-animate-skills.
25. Anime look - flat cel shading, painted backgrounds, 24 fps animating on twos, speed lines and flash frames for impact, partial camera arcs only, manga-page panel splits when two distant people talk. Prism has no AI video, so build as layered 2D: painted bg + cel characters + p5-style overlays (halftone, riso, grain). | limited palette, light direction named | bold JP-style caption/panel text | rim light, bloom on skies | impact = cut + short jolt + flash + sound, never pasted-on aura | canvas 2D + layers | claude-make-an-anime (style by inference; its video generation is not usable).
26. Documentary map / archive collage - cream paper `#EEE6D0`-ish, navy ink `#1C355E`, taped photos, stamps, ribbons, monospace captions; title on torn paper. | cream, navy, stamp red | typed mono | paper shadow | cards drop in 0.4 s; stamps with overshoot | canvas / CSS | openmotion archive-collage, paper-atlas.
27. Light-leak cinema / monochrome magazine - film light leaks, black/white editorial pages, heavy serif headline; type 56-72 px. | mono + one colour | serif | light leaks, grain | slow drifts, wipe between black/white pages on a sentence boundary | CSS / canvas | openmotion frame-light-leak-cinema, monochrome-magazine.
Not in sources (own, mark as unverified): low-poly 3D (flat-shaded three.js, `flatShading:true`, 2-3 directional lights, fog = bg colour), isometric 3D (OrthographicCamera at 35.264 deg), claymation 3D (MeshStandardMaterial roughness 0.8, soft area light, 12 fps stepping), neon 3D.

---
## 5. Anti-AI-slop checklist
**Writing**
- [ ] Hook is a fact or paradox in sentence 1; no "In today's video", "Welcome", "Have you ever wondered", "Let's dive in", "Buckle up", "Introducing".
- [ ] No banned words: unlock, seamless, supercharge, game-changer, revolutionize, effortless, "in seconds" (unless measured), delve, tapestry, landscape, elevate.
- [ ] No engagement-bait CTA or "like and subscribe"; end on the payoff line / visual loop.
- [ ] Every number, name and date is real and sourced (list sources in the script file); mark illustrative numbers as such; never invent quotes or metrics ("10x faster"). Disagreeing sources: use the number most give.
- [ ] Facts first: check the logic/science of each step before animating it; a pretty wrong diagram is worse than none.
- [ ] Read lines aloud: written for speech, contractions, varied sentence length, no filler adjectives, no "It's not X, it's Y" pattern, no lists of three by reflex.
- [ ] Read lines alone (stranger gets the pitch) and watch pictures alone (they tell the same story).
**Visuals**
- [ ] Frame 0 is a finished composition; no fade from black; no centred logo.
- [ ] Every sentence/clause gets its own picture; no repeated stock clip, no slide of bullets, no three-icon rows, no icons-in-circles.
- [ ] Show, don't label: labels sit on the part they name, appear with it, <= 4 words; no legends.
- [ ] Pick one palette and ration the accent (one highlighted word, red only for danger/subject, gold only for steps/dates); avoid default Tailwind indigo/purple (`#6366f1 #8b5cf6 #7c3aed #a855f7`), two-stop purple->blue hero gradients, emoji as icons, rounded card with coloured left border, decorative blobs/waves.
- [ ] Real depth: parallax/DOF/fog/shadows; worlds differ in background, light and scale; not one dark canvas with small UI floating.
- [ ] Characters stay consistent (same colours, proportions, one hat + one neck item), faces readable, no hand close-ups.
- [ ] Contrast: background lighter/less saturated than the subject; subject line >= 2x background line; non-crushed blacks (p5 luma ~0.23 for day scenes).
- [ ] Vary layout and device scene to scene; no template skeleton repeated; one full-bleed or odd moment per film.
**Motion**
- [ ] The camera moves in every shot (or holds with a creep); a landed title is still; no idle breathing/floating/pulsing loops; no bounce on UI; no click rings.
- [ ] Not everything eases the same: arrival `outExpo`, exit accelerate, camera `inOut`; durations vary (0.13-0.8 s montage, 7-10 s demo hold).
- [ ] Not everything enters at once and nothing is sequentially robotic: overlap 30-50 %.
- [ ] Each effect starts on its causing frame (click -> squash -> release -> flight -> impact -> recoil -> reveal); big things rebound slower than small.
- [ ] Seams keep axis/direction/speed; no dissolves between worlds; a cause for each transition; at most a third of beat seams are hard cuts.
- [ ] Slow the whole thing by ~1 s if entrances read as glitchy; if the voice is shorter than the visuals, add story, not wobble.
- [ ] Moving things never cross labels, captions or each other by accident; text is never covered by a prop.
**Audio**
- [ ] Voice clear over music at all times; music ducks under speech; silence is allowed (designed quiet before the payoff).
- [ ] No synthetic dings/chimes/beeps, no static/glitch textures under narration, no same whoosh on every cut (rotate 2-3 takes), no SFX on every sub-frame.
- [ ] One riser -> impact, once, on the payoff. Effects have an on-screen cause.
- [ ] Final loudness in range and no clipping; check with ffmpeg `loudnorm`/`ebur128` after render.
**Captions**
- [ ] Spelled right, on the word being said, 1-3 words, readable on a phone, one accent word, inside the safe zone, never over the face/key action, auto-shrink to fit.
- [ ] Captions or a pure-visual cut: decide per style (animated-shorts reference: no captions; faceless-shorts: always).
**Process (review every render)**
- [ ] Dump frames at hook, each cut, payoff, last frame; check collisions, safe zone, text overflow, blank frames, NaN/black frames after bloom (clamp divisions), frame 0 == last frame when looping.
- [ ] Moving frame-diff sanity: a "live" scene should not have >40 % identical adjacent frames unless the style is storytime (70 % static is valid there).
- [ ] Anti-pattern from MoneyPrinterTurbo: random stock clips concatenated in 5 s blocks (default `video_clip_duration` 5, random concat) under a TTS read plus bottom subtitles at 60 px is exactly the generic look; Prism scenes must be authored per sentence.

---
## 6. Sound design
**Levels (hard numbers)**
- Voice normalised to about -19 dBFS RMS in the local mix (faceless-shorts mix.py), speech peaks <= -1 dBTP; final programme -16 to -14 LUFS for social shorts (hyperframes; reference channel -14 LUFS, LRA ~2.4); -23 LUFS per scene for broadcast-style long episodes (make-an-anime), then match scenes on the VOICE level (e.g. -24 dB) so a loud scene does not push the narrator down.
- Music: -20 dBFS RMS alone, -24 dBFS RMS under voice (i.e. ~5 dB under the voice RMS), and duck an extra ~55 % amplitude (~-7 dB) while the voice envelope is up, smoothed (release ~1 s, a one-pole at 0.9995 @ 44.1 kHz). Alternative ratios: hyperframes puts music at ~0.14 linear volume under speech (~-17 dB); animated-shorts standard mix = music +3 dB / SFX -6 dB relative to a pre-mixed voice and a reference channel keeps the bed only 5-10 dB below speech. Pick ONE: duck 6-9 dB under speech, bring up +3-6 dB in speech-free gaps.
- SFX: each hit sits 3-6 dB above the bed and below the voice. Reference local levels (dBFS RMS): whoosh -17, slide -19, pop -14, plop -15, boing -15, stamp -12, ding -17, heartbeat -8, gulp -11, bubbles -21. Cue-gain starting table (faceless-shorts-creator): transitions/whooshes -3, story pops/impacts 0..+3, stamps/snaps 0..+7, hero risers 0..+2 (relative to library clips normalised to -20 LUFS, -1.5 dBFS ceiling).
- Master: soft-clip (`tanh`) lightly, peak -1 dBFS, 48 kHz.
- Bed with most energy below 150 Hz plays as nothing on a phone: add content at 200 Hz-4 kHz. Low-pass SFX at ~5 kHz to stay soft.
**Music per mood (generate locally; synthesis recipes in faceless-shorts mix.py)**
| Mood | BPM | Key/mode | Instrumentation |
|---|---|---|---|
| Light explainer / default "bed" | 100 | major, I-vi-IV-V (C-Am-F-G) | soft pad + plucked arpeggio |
| Tension / mystery / body-danger | 84 | A minor; drone A1 55 Hz + E2 82.4 + A2 110 + C3 130.8, ping notes A3-C4-G3-F3 every 2 beats | low drone with 8 s swell + sparse sine pings, low-passed ~2.2 kHz |
| Comedy / bounce | 118 | major | oom-pah bass + staccato pluck melody |
| Tech / product / motion graphics | 115-128 (120 default; one downbeat at t=0, something lands every beat) | minor or modal | kick+hat pulse, sub bass, mid synth stabs, drop and a quiet breakdown |
| History/documentary | 70-90 (own) | minor, modal; period instruments | strings/low pad, plucked/hand percussion |
| Calm premium / long-form (own) | 60-80 | major 7ths | piano/pad, very sparse |
Rules: enter at the strongest bar not a quiet intro; end on a bar line with a 1.5 s fade-out and 0.8 s fade-in; the music holds back until the payoff, then opens; use silence for the "old way". Music change once per film (new section at the reveal or payoff). If the music is the clock: detect beats first, land the payoff and mark on strong beats, cuts follow motion not drums.
**SFX placement rules** (function first: motion = whoosh, tension = riser, emphasis = impact/pop, snap = click)
- Whoosh on a scene cut or a big card moving fast, starting ~0.05 s before the cut; pitch/duration matched to move (whip longer and brighter).
- Hit/impact on reveals and slams; layer two events for hero beats only (riser 0.8-2 s -> impact on the reveal; whoosh -> pop on a cut), 2-3 hero beats per film.
- Pop on a badge/chip/number landing; soft key ticks for text arriving letter by letter (drop them under strong music); click only on a real cursor click; stamp on stamps; page flip for storybook/paper.
- Sync: peak of the SFX 1 frame after the picture; sound of an object arrives at the frame it lands. 100 ms off reads as sloppy. Use real word times from the voice track.
- Density: one gesture per sequence of 3-4 similar shots; mark everything deniable optional; in diegetic/fully synthetic shorts action sounds are the content.
- No low-level hum/glitch noise during narration; glitch textures only in voice gaps.
**Ambience beds**: room tone/air under quiet scenes at -35 to -30 dBFS (own); place sound: wind/crickets (outdoor night; crickets also used as the comedy silence in a reaction beat), office hum, crowd murmur, rain; always loop with 0.5 s crossfade; fade ambience at scene seams (0.3-1 s) so cuts do not click. Ambience and music never both full: one leads.
**Seams**: fade each scene's audio in/out across the air before/after its first/last line; a scene that opens on a hit keeps it (very short fade). Leave 6-12 frames of air before a line and after a punchline.

---
## 7. Voice casting
Prism voice: local Kokoro. Voices named in sources (Kokoro IDs used by faceless-shorts): `am_michael` (default male, conversational x1.0; upbeat storyteller x1.05 for comedy), `am_puck` (lively survival/steps), `am_onyx` (low calm mystery, x0.95), `bm_george` (UK documentary). Listing: `voice.py --list`. (own) Female narrators: `af_heart` warm explainer, `af_bella` bright, `bf_emma` UK documentary; check `--list`.
- Match genre to casting: body/science explainer = clear male or female mid pitch, curious and a little breathless, x1.0; true crime/mystery = low, calm, slow x0.9-0.95 with 0.4 s sentence gaps; comedy/true funny story = upbeat storyteller x1.05, deadpan on the double line ("Luckily... / Unluckily..."); history = British documentary, measured x1.0; product/launch = neutral confident, no hype-filler; kids' topics = bright young voice (ElevenLabs sources cast children with light bright voices and low stability; Kokoro has no child voices, so use bright female/`af_*` and keep lines simple).
- One steady narrator tone across the whole short; the same voice for the same character all film. Characters in the same scene must differ clearly in pitch, age and timbre; cast by gender/age: child = highest + brightest, young adult = bright mid, adult = mid, elder = lower, slower, rougher. Record casting reasons in the plan. A character who ages gets a planned voice change.
- Pace: ~2.2-2.7 words/s for Kokoro; shorts feel faster (up to speed 1.05-1.1, not more). Generate each whole sentence in one pass (no mid-sentence stitching) so the prosody flows, add 0.15-0.3 s between sentences (0.4 s mystery), 0.8-1.5 s silence after a punchline for a reaction shot, 6-12 frames of air before a line.
- Emphasis and performance live in the text: short sentences, punctuation for pauses (`,` `...` `-`), a question lifts, key word at the sentence END (English stress lands there), numbers written as spoken, no `@handles`/abbreviations (TTS reads them aloud), spell out names phonetically if mispronounced. Casting direction ideas (hypit): describe appeal first ("curious, clear, young, nimble phrasing"), then specifics; pitch and pace are separate (a high voice can be unhurried).
- Anchor visuals to word timestamps from a forced alignment (Whisper) rather than estimates; hand-fix timings; re-run the whole sound pass if timings change.
- Voiceover only when the content needs it; otherwise type + music carry it. The screen never repeats the narration verbatim.

---
## Sources
Read (shallow clones in /tmp/vidrepos/, all 10 cloned OK):
- claude-animated-shorts: SKILL.md, references/STYLE_BIBLE.md (reports/*.md only skimmed by name).
- claude-faceless-shorts-creator: brand.md section 7, make-short, make-ai-short, make-vox, suggest-sfx, vidtsx-2d-generator SKILL + style-presets.
- hyperframes: skills/hyperframes/references (story, motion, sound, film, types/explainer, data, 3d, vertical), .claude/skills motion-doctrine, cut-the-curve, captions-overlay.
- openmotion: library/design/craft (anti-ai-slop, animation-discipline), huashu-art-motion (index, explainer-grammars sections, art-styles headings), library/skills (clay-explainer, felt-stop-motion, paper-diorama, chalk-blueprint, hand-drawn-explainer, neon/isometric/glitch/aurora/archive recipes).
- hypit: skills/hypit playbooks/craft (video-direction, sound-mix, voice-direction).
- claude-make-an-anime: anime.md, animation-audio-vfx.md, believable-motion.md, full-episode.md, mix scripts.
- claude-animate-skills: stick-figure, zachdfilms, map-route, minimal-graphics, graph, breakdown SKILL.md.
- awesome-opus5-5-videos: README + term/BPM statistics over 703 prompts, one long prompt.
- MoneyPrinterTurbo: schema.py defaults and script prompt (used as anti-pattern).
- Local /home/harismamoon/Downloads/faceless-shorts-skill: SKILL.md, all six styles/*/STYLE.md, night-file mix.py.
Only skimmed / thin: rea-video (video analysis tool; only transition and shot-size vocabulary, no director guidance), hypit (abstract; few numbers), awesome-opus5-5-videos (prompts are mostly short; no systematic doctrine).
Could not read: none failed to clone. Not covered by any source (marked "(own)" above): long-form 5-25 min structure, female Kokoro voice picks, non-Kokoro ambience levels, low-poly/isometric 3D/claymation 3D recipes.
