# Writing Zoetrope scenes

A scene is one HTML file. Zoetrope serves its folder on a local server, opens it in headless Chrome at the exact output size, and does this for each frame:

1. calls `window.zoetrope.render(t)` with `t` = frame / fps, in seconds,
2. waits until the returned promise resolves and two animation frames have passed,
3. takes a screenshot.

So the page never plays in real time. It only ever has to draw frame `t`.

## The contract

```js
window.zoetrope = {
  duration: 6,            // seconds; --duration or the storyboard can make it longer
  ready: loadStuff(),     // optional promise; rendering waits for it (and for document.fonts.ready)
  render(t) { ... },      // draw the frame at time t; may return a promise
};
```
The page also gets `?w=&h=&fps=` in its URL if it needs them. Usually `innerWidth` and `innerHeight` are enough.

## Rules

- **Draw from `t` only.** Don't use `Date.now()`, `performance.now()`, `setTimeout` animations, CSS animations running on their own, or `Math.random()`. Use a seeded generator instead: `let seed = 7; const rand = () => (seed = seed * 16807 % 2147483647) / 2147483647;`. Then rendering twice gives the same video.
- **Frames can be drawn in any order.** Set the whole state inside `render(t)`. Don't build it up from the previous frame. If you need a simulation, step it forward from `t = 0` inside `render`, or precompute it in `ready`.
- **Size everything from the viewport.** Use `S = Math.min(innerWidth, innerHeight)` and set fonts and positions as fractions of it, so the same scene works in `youtube`, `shorts` and `square`. In vertical formats, keep text away from the bottom 15%, which is where captions go.
- **Keep the margins.** Leave about 5% on every side. Platforms crop and overlay buttons there.
- **Load assets locally.** Files next to the scene are served with it. CDN imports such as `https://cdn.jsdelivr.net/npm/three@.../three.module.js` work, but only with network access.
- **Fail loudly.** Uncaught errors and `console.error` calls are collected and reported after the render.

## Patterns

**Canvas 2D** (see `templates/title.html`): clear and redraw everything in `render(t)`. Helpers worth reusing:
```js
const clamp = x => Math.max(0, Math.min(1, x));
const span = (t, a, b) => clamp((t - a) / (b - a));        // 0..1 progress between a and b seconds
const ease = x => 1 - Math.pow(1 - clamp(x), 3);           // easeOutCubic
```

**three.js** (see `templates/three.html`): create the renderer with `preserveDrawingBuffer: true`, set every object's transform and the camera from `t`, then call `renderer.render(scene, camera)` inside `render(t)`. Don't use `setAnimationLoop`.

**SVG / DOM / CSS**: set attributes and styles from `t`. For CSS keyframe animations, pause them and seek: `el.style.animationPlayState = "paused"; el.style.animationDelay = -t + "s";`.

**Web Animations / GSAP**: build the timeline paused, then seek it in `render(t)`. For GSAP: `tl.seek(t)`. For Web Animations: `anim.currentTime = t * 1000`.

**Video or images inside a scene**: for a `<video>`, set `currentTime = t` and return a promise that resolves on `seeked`. Wait for images in `ready`.

## Checking a scene

```bash
python3 <script> render scene.html --format shorts --draft -o /tmp/s.mp4
```
Then Read `/tmp/s-sheet.png`. Look for text that is cut off, nothing moving between tiles, or blank tiles from a failed load.
