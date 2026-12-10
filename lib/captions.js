// Prism captions: one caption system for every route.
// Prism passes the scene's spoken words in the page URL (?cap=JSON). The scene draws them with its own renderer:
//   2D route      drawCaptions(ctx, t)   on its canvas, or overlay() for an HTML/CSS/SVG scene
//   three.js      captionPlane(THREE, camera)   a texture on a plane in front of the camera, drawn by WebGL
// Styles: "punch" (Reels/TikTok: 2-3 word groups, the spoken word pops), "karaoke" (a line on a soft pill,
// words light up as spoken), "statement" (big words rising one by one), "minimal" (quiet lower third).
// Words written *like this* in the storyboard `say` arrive with em: true and are always accented.

const q = new URLSearchParams(location.search);
export const CAP = (() => { try { return JSON.parse(q.get("cap") || "null"); } catch { return null; } })();

const STYLE = {
  //          words per group (vertical, wide), size (share of height: vertical, wide), y (vertical, wide), weight
  punch:     { n: [3, 4], size: [0.052, 0.068], y: [0.66, 0.78], weight: 900, upper: true },
  karaoke:   { n: [5, 7], size: [0.040, 0.050], y: [0.74, 0.85], weight: 800, upper: false },
  statement: { n: [3, 4], size: [0.080, 0.100], y: [0.50, 0.50], weight: 900, upper: true },
  minimal:   { n: [6, 9], size: [0.030, 0.038], y: [0.82, 0.88], weight: 500, upper: false },
};
const POS = { top: 0.2, middle: 0.5, bottom: 0.82 };
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const outCubic = (x) => 1 - Math.pow(1 - clamp(x), 3);
const outBack = (x) => { x = clamp(x); const c = 1.7; return 1 + (c + 1) * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2); };

// Group the words: break at punctuation, at a pause, or when the group is full.
function groups(words, n) {
  const out = []; let cur = [];
  words.forEach((w, i) => {
    cur.push(w);
    const nx = words[i + 1];
    if (!nx || cur.length >= n || /[.!?,;:—]$/.test(w.w) || nx.s - w.e >= 0.3) { out.push(cur); cur = []; }
  });
  return out.map((g, i) => {
    const next = out[i + 1];
    return { words: g, start: g[0].s, end: Math.min(g[g.length - 1].e + 0.3, next ? next[0].s : Infinity) };
  });
}

let cache = null;
function plan(W, H) {
  if (cache && cache.W === W && cache.H === H) return cache;
  const vert = H > W, st = STYLE[CAP.style] || STYLE.punch, k = vert ? 0 : 1;
  const size = Math.round(H * st.size[k] * (CAP.scale || 1));
  const y = CAP.position in POS ? POS[CAP.position] : st.y[k];
  cache = { W, H, st, size, y: H * y, maxW: W * (vert ? 0.84 : 0.7), gs: groups(CAP.words || [], st.n[k]) };
  return cache;
}

function font(st, size) {
  const fam = CAP.font || (st.weight >= 800 ? "Montserrat, 'Arial Black', 'Helvetica Neue', Arial, sans-serif"
                                            : "'Helvetica Neue', Montserrat, Arial, sans-serif");
  return `${st.weight} ${size}px ${fam}`;
}

// Lay out one group into centred lines; returns words with x, y, width.
// Widths include the room a word needs when it pops or is emphasised, so neighbours never touch.
// A short group that is a little too wide shrinks onto one line rather than wrapping (size returned).
function layout(ctx, g, p) {
  const grow = (w) => (p.st === STYLE.punch ? 1.12 * (w.em ? 1.15 : 1) : 1.06);
  const measure = (size) => {
    ctx.font = font(p.st, size);
    ctx.letterSpacing = p.st === STYLE.minimal ? `${size * 0.04}px` : "0px";
    return g.words.map((w) => {
      const text = p.st.upper ? w.w.toUpperCase() : w.w;
      return { w, text, width: ctx.measureText(text).width * grow(w) };
    });
  };
  let size = p.size, items = measure(size);
  const one = items.reduce((s, it) => s + it.width, 0) + size * 0.3 * (items.length - 1);
  if (one > p.maxW && one * 0.7 <= p.maxW && p.st !== STYLE.karaoke && p.st !== STYLE.minimal) {
    size = Math.floor(size * p.maxW / one); items = measure(size);
  }
  const space = Math.max(ctx.measureText(" ").width, size * 0.3), lh = size * 1.18;
  const lines = [[]]; let lw = 0;
  for (const it of items) {
    const cur = lines[lines.length - 1];
    if (cur.length && lw + space + it.width > p.maxW) { lines.push([it]); lw = it.width; }
    else { cur.push(it); lw += (cur.length > 1 ? space : 0) + it.width; }
  }
  const top = p.y - ((lines.length - 1) * lh) / 2;
  lines.forEach((line, li) => {
    const total = line.reduce((s, it) => s + it.width, 0) + space * (line.length - 1);
    let x = (p.W - total) / 2;
    for (const it of line) { it.x = x; it.y = top + li * lh; x += it.width + space; }
  });
  return { items, lines, lh, space, size };
}

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
}

function word(ctx, it, size, fill, scale, dy, alpha, stroke) {
  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.translate(it.x + it.width / 2, it.y + dy);
  ctx.scale(scale, scale);
  if (stroke) {
    ctx.lineJoin = "round"; ctx.lineWidth = size * 0.16; ctx.strokeStyle = "rgba(0,0,0,0.85)";
    ctx.strokeText(it.text, 0, 0);
  }
  ctx.fillStyle = fill; ctx.fillText(it.text, 0, 0);
  ctx.restore();
}

/** Draw the captions for time t (seconds into the scene) on a 2D context of size W x H. */
export function drawCaptions(ctx, t, W = ctx.canvas.width, H = ctx.canvas.height) {
  if (!CAP || !CAP.words || !CAP.words.length) return;
  const p = plan(W, H), g = p.gs.find((x) => t >= x.start - 0.08 && t < x.end);
  if (!g) return;
  const accent = CAP.accent || "#FFD23F", color = CAP.color || "#FFFFFF";
  const L = layout(ctx, g, p), size = L.size;   // ctx.font is set for this size by layout
  const enter = clamp((t - g.start + 0.08) / 0.16), exit = clamp((g.end - t) / 0.12);
  const a = Math.min(enter, exit);
  ctx.save();
  ctx.textAlign = "center"; ctx.textBaseline = "middle";
  const style = CAP.style || "punch";
  if (style === "karaoke") {                       // soft pill behind the whole group
    const pad = size * 0.45, minX = Math.min(...L.items.map((i) => i.x)), maxX = Math.max(...L.items.map((i) => i.x + i.width));
    const top = L.items[0].y - L.lh / 2, h = L.lines.length * L.lh;
    ctx.globalAlpha = a * 0.62; ctx.fillStyle = "#000";
    roundRect(ctx, minX - pad, top - pad * 0.35, maxX - minX + 2 * pad, h + pad * 0.7, size * 0.45); ctx.fill();
    ctx.globalAlpha = 1;
  }
  if (style !== "karaoke") { ctx.shadowColor = "rgba(0,0,0,0.55)"; ctx.shadowBlur = size * 0.35; ctx.shadowOffsetY = size * 0.06; }
  const gin = outBack((t - g.start + 0.08) / 0.18);           // the group pops in
  for (const it of L.items) {
    const w = it.w, next = g.words[g.words.indexOf(w) + 1];
    const spoken = t >= w.s, active = spoken && t < (next ? next.s : w.e + 0.15);
    const pop = outBack((t - w.s) / 0.14);
    if (style === "punch") {
      const sc = (0.82 + 0.18 * gin) * (active ? 1 + 0.12 * pop : 1) * (w.em ? 1.15 : 1);
      word(ctx, it, size, active || w.em ? accent : color, sc, 0, a, true);
    } else if (style === "karaoke") {
      word(ctx, it, size, active ? accent : color, active ? 1.06 : 1, 0, a * (spoken ? 1 : 0.5), false);
    } else if (style === "statement") {
      const r = outCubic((t - w.s + 0.05) / 0.22);              // each word rises into place as it is said
      ctx.save();
      ctx.beginPath(); ctx.rect(0, it.y - L.lh * 0.62, W, L.lh * 1.24); ctx.clip();
      word(ctx, it, size, w.em ? accent : color, 1, (1 - r) * L.lh * 0.7, a * r, false);
      ctx.restore();
    } else {                                                   // minimal
      word(ctx, it, size, w.em ? accent : color, 1, (1 - outCubic(enter)) * size * 0.3, a * 0.95, false);
    }
  }
  ctx.restore();
}

function mark() { globalThis.__prismCaptions = true; }

/** 2D route, for HTML/CSS/SVG scenes: a canvas on top of the page. Call .render(t) from window.prism.render. */
export function overlay() {
  mark();
  const c = document.createElement("canvas");
  c.width = innerWidth; c.height = innerHeight;
  Object.assign(c.style, { position: "fixed", inset: "0", zIndex: 2147483647, pointerEvents: "none" });
  document.body.appendChild(c);
  const ctx = c.getContext("2d");
  return { canvas: c, render(t) { ctx.clearRect(0, 0, c.width, c.height); drawCaptions(ctx, t, c.width, c.height); } };
}

/** three.js route: captions on a plane parented to the camera (add the camera to the scene). Drawn by WebGL. */
export function captionPlane(THREE, camera, { distance = 1 } = {}) {
  mark();
  const W = innerWidth, H = innerHeight;
  const c = document.createElement("canvas"); c.width = W; c.height = H;
  const ctx = c.getContext("2d");
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  const h = 2 * distance * Math.tan(THREE.MathUtils.degToRad(camera.fov || 50) / 2);
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(h * (W / H), h),
    new THREE.MeshBasicMaterial({ map: tex, transparent: true, depthTest: false, depthWrite: false, toneMapped: false }));
  mesh.position.z = -distance; mesh.renderOrder = 1e6; mesh.frustumCulled = false;
  camera.add(mesh);
  return { mesh, update(t) { ctx.clearRect(0, 0, W, H); drawCaptions(ctx, t, W, H); tex.needsUpdate = true; } };
}

/** three.js route: a lit text label that lives in the world (titles, callouts). height is in world units. */
export function textPlane(THREE, text, { height = 0.4, color = "#ffffff", weight = 800, font: fam, lit = true } = {}) {
  const px = 160, c = document.createElement("canvas"), ctx = c.getContext("2d");
  const f = `${weight} ${px}px ${fam || "Montserrat, 'Helvetica Neue', Arial, sans-serif"}`;
  ctx.font = f; const w = Math.ceil(ctx.measureText(text).width + px * 0.4);
  c.width = w; c.height = Math.ceil(px * 1.4);
  ctx.font = f; ctx.fillStyle = color; ctx.textAlign = "center"; ctx.textBaseline = "middle";
  ctx.fillText(text, w / 2, c.height / 2);
  const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 8;
  const M = lit ? THREE.MeshStandardMaterial : THREE.MeshBasicMaterial;
  return new THREE.Mesh(new THREE.PlaneGeometry(height * (w / c.height), height),
    new M({ map: tex, transparent: true, roughness: 0.6, side: THREE.DoubleSide }));
}
