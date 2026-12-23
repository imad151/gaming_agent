/* match: three board puzzles: swap (match-3), pop (click groups) and merge (slide equal numbers together). */
PA.family('match', {
  genre: 'Puzzle', noOverlay: true, titles: ['Tile Parlour', 'Quiet Board', 'Tidy Tiles', 'Pebble Board', 'Stacker', 'Candle Row'],
  config(r) {
    const mode = r.pick(['swap', 'pop', 'merge']), n = mode === 'merge' ? r.int(4, 5) : r.int(7, 9), T = Math.floor((mode === 'merge' ? 480 : 540) / n);
    return { mode, n, T, m: 20, W: n * T + 40 + r.pick([0, 120, 240]), H: n * T + 40, kinds: r.int(mode === 'pop' ? 4 : 5, mode === 'pop' ? 5 : 6), limit: r.pick(['moves', 'moves', 'time']), moves: r.int(25, 40), time: r.pick([60, 90, 120]), look: r.pick(['shapes', 'both', 'letters']), base: r.pick([2, 2, 1, 3]), labels: ['Score', 'SCORE', 'Points'] };
  },
  brief(g) {
    const c = g.cfg, lim = c.limit === 'moves' ? `You have ${c.moves} moves per run.` : `Each run lasts ${c.time} seconds.`;
    if (c.mode === 'swap') return { description: `Swap two neighbouring tiles to line up three or more of the same kind; they vanish and new tiles fall in, and chain reactions multiply the points. ${lim} Score is 10 per tile cleared times the chain step.`, controls: 'Click a tile, then click a tile next to it (not diagonal) to swap them. A swap that makes no line is undone.' };
    if (c.mode === 'pop') return { description: `Clear groups of two or more touching tiles of the same kind; tiles above fall down and new ones drop in. Bigger groups are worth much more. ${lim} Score for a group of n tiles is n x (n - 1).`, controls: 'Click any tile of a group to clear the group.' };
    return { description: `Slide all tiles in one direction; two equal numbers that meet merge into their sum. A new tile appears after every move, and the run ends when the board is full and nothing can merge. Score is the sum of all merged tiles.`, controls: `Press ${g.moveText()} to slide the tiles, once per move.` };
  },
  init(g) {
    const c = g.cfg, s = g.st = { b: [], left: c.moves, sel: null, phase: 'idle', t: 0, chain: 0, pops: null, drop: null };
    s.shapes = g.skin.style === 'glyph' ? PA.SHAPES : PA.SHAPES; s.cols = Object.values(g.skin.pal);
    for (let i = 0; i < c.n * c.n; i++) s.b.push(c.mode === 'merge' ? 0 : g.r.int(1, c.kinds));
    if (c.mode === 'merge') { this.tile(g); this.tile(g); }
    if (c.mode === 'swap') { for (let k = 0; k < 60; k++) { const l = this.lines(c, s.b); if (!l.size) break; for (const i of l) s.b[i] = g.r.int(1, c.kinds); } this.ensure(g); }
  },
  tile(g) { const s = g.st, e = []; s.b.forEach((v, i) => { if (!v) e.push(i); }); if (e.length) s.b[g.r.pick(e)] = g.cfg.base * (g.r.chance(0.9) ? 1 : 2); },
  lines(c, b) {
    const n = c.n, out = new Set();
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) { const v = b[y * n + x]; if (!v) continue; if (x < n - 2 && b[y * n + x + 1] === v && b[y * n + x + 2] === v) for (let k = 0; k < 3; k++) out.add(y * n + x + k); if (y < n - 2 && b[(y + 1) * n + x] === v && b[(y + 2) * n + x] === v) for (let k = 0; k < 3; k++) out.add((y + k) * n + x); }
    return out;
  },
  swaps(c, b) { const n = c.n, out = []; for (let i = 0; i < n * n; i++) for (const d of [1, n]) { if (d === 1 && i % n === n - 1) continue; const j = i + d; if (j >= n * n || b[i] === b[j]) continue; const q = b.slice(); q[i] = b[j]; q[j] = b[i]; const l = this.lines(c, q); if (l.size) out.push([l.size, i, j]); } return out; },
  group(c, b, i) { const n = c.n, S = new Set([i]), q = [i]; for (const k of q) for (const d of [1, -1, n, -n]) { const j = k + d; if (j < 0 || j >= n * n || (d === 1 && k % n === n - 1) || (d === -1 && k % n === 0) || S.has(j) || b[j] !== b[i]) continue; S.add(j); q.push(j); } return S; },
  ensure(g) { const c = g.cfg, s = g.st; for (let k = 0; k < 50; k++) { if (c.mode === 'swap' ? this.swaps(c, s.b).length : s.b.some((v, i) => this.group(c, s.b, i).size > 1)) return; s.b = g.r.shuffle(s.b); if (c.mode === 'swap') for (const i of this.lines(c, s.b)) s.b[i] = g.r.int(1, c.kinds); } },
  slide(c, b, dir) {
    const n = c.n, out = b.slice(); let gain = 0;
    for (let l = 0; l < n; l++) { const at = k => dir === 'left' ? l * n + k : dir === 'right' ? l * n + n - 1 - k : dir === 'up' ? k * n + l : (n - 1 - k) * n + l; const v = []; for (let k = 0; k < n; k++) if (b[at(k)]) v.push(b[at(k)]); const r = []; for (let k = 0; k < v.length; k++) if (v[k] === v[k + 1]) { r.push(v[k] * 2); gain += v[k] * 2; k++; } else r.push(v[k]); for (let k = 0; k < n; k++) out[at(k)] = r[k] || 0; }
    return { b: out, gain, moved: out.some((v, i) => v !== b[i]) };
  },
  fall(g) { const c = g.cfg, s = g.st, n = c.n; s.drop = new Array(n * n).fill(0); for (let x = 0; x < n; x++) { let w = n - 1; for (let y = n - 1; y >= 0; y--) if (s.b[y * n + x]) { s.b[w * n + x] = s.b[y * n + x]; s.drop[w * n + x] = w - y; if (w !== y) s.b[y * n + x] = 0; w--; } const add = w + 1; for (; w >= 0; w--) { s.b[w * n + x] = g.r.int(1, c.kinds); s.drop[w * n + x] = add; } } },
  cell(g, p) { const c = g.cfg, ox = (c.W - c.n * c.T) / 2, x = Math.floor((p.x - ox) / c.T), y = Math.floor((p.y - c.m) / c.T); return x < 0 || y < 0 || x >= c.n || y >= c.n ? -1 : y * c.n + x; },
  xy(g, i) { const c = g.cfg; return [(c.W - c.n * c.T) / 2 + (i % c.n + 0.5) * c.T, c.m + (Math.floor(i / c.n) + 0.5) * c.T]; },
  clear(g, S, pts) { const s = g.st; let x = 0, y = 0; for (const i of S) { const [a, b] = this.xy(g, i); x += a; y += b; g.burst(a, b, s.cols[(s.b[i] - 1) % s.cols.length], 4); s.b[i] = 0; } g.add(pts, x / S.size, y / S.size); s.phase = 'gone'; s.t = 0.18; },
  update(g, dt) {
    const c = g.cfg, s = g.st;
    if (c.mode === 'merge') {
      s.t = Math.max(0, s.t - dt); const d = g.dir4(true); if (!d || s.t > 0) return;
      const r = this.slide(c, s.b, d[2]); if (!r.moved) return; s.b = r.b; if (r.gain) g.add(r.gain); s.t = 0.1; this.tile(g);
      if (!['left', 'right', 'up', 'down'].some(k => this.slide(c, s.b, k).moved)) g.end(); return;
    }
    if (s.phase !== 'idle') {
      if ((s.t -= dt) > 0) return;
      if (s.phase === 'back') { const [i, j] = s.sw;[s.b[i], s.b[j]] = [s.b[j], s.b[i]]; s.phase = 'idle'; }
      else if (s.phase === 'gone') { this.fall(g); s.phase = 'fall'; s.t = 0.2; }
      else { s.drop = null; const l = c.mode === 'swap' ? this.lines(c, s.b) : new Set(); if (l.size) { s.chain++; this.clear(g, l, l.size * 10 * s.chain); } else { s.phase = 'idle'; this.ensure(g); if (c.limit === 'moves' && s.left <= 0) return g.end(true); } }
      return;
    }
    if (c.limit === 'time' && g.t >= c.time) return g.end(true);
    for (const p of g.clicks('left')) {
      const i = this.cell(g, p); if (i < 0) { s.sel = null; continue; }
      if (c.mode === 'pop') { const S = this.group(c, s.b, i); if (S.size > 1) { s.left--; this.clear(g, S, S.size * (S.size - 1)); } break; }
      if (s.sel === null || s.sel === i) { s.sel = s.sel === i ? null : i; continue; }
      const a = s.sel, n = c.n, near = Math.abs(a % n - i % n) + Math.abs(Math.floor(a / n) - Math.floor(i / n)) === 1; if (!near) { s.sel = i; continue; }
      s.sel = null; [s.b[a], s.b[i]] = [s.b[i], s.b[a]]; const l = this.lines(c, s.b); s.sw = [a, i];
      if (l.size) { s.left--; s.chain = 1; this.clear(g, l, l.size * 10); } else { s.phase = 'back'; s.t = 0.25; } break;
    }
  },
  draw(g, c) {
    const q = g.cfg, s = g.st, T = q.T, S = g.skin, ox = (q.W - q.n * T) / 2;
    c.fillStyle = S.bg3; c.fillRect(ox - 8, q.m - 8, q.n * T + 16, q.n * T + 16);
    c.save(); c.beginPath(); c.rect(ox, q.m, q.n * T, q.n * T); c.clip();
    s.b.forEach((v, i) => {
      let [x, y] = this.xy(g, i); c.fillStyle = S.bg; c.fillRect(x - T / 2 + 2, y - T / 2 + 2, T - 4, T - 4); if (!v) return;
      if (s.drop && s.phase === 'fall') y -= s.drop[i] * T * Math.max(0, s.t / 0.2);
      if (q.mode === 'merge') { const e = Math.round(Math.log2(v / q.base)), col = s.cols[(e + S.dseed) % s.cols.length]; c.fillStyle = col; c.fillRect(x - T / 2 + 4, y - T / 2 + 4, T - 8, T - 8); g.text(c, String(v), x, y + 1, T * 0.36, { align: 'center', max: T - 14, color: S.inv }); return; }
      const col = s.cols[(v - 1) % s.cols.length], z = T * 0.64;
      if (q.look === 'letters') { c.fillStyle = col; c.beginPath(); c.roundRect(x - z / 2, y - z / 2, z, z, 8); c.fill(); g.text(c, 'ABCDEFG'[v - 1], x, y + 1, z * 0.62, { align: 'center', color: S.inv }); return; }
      c.save(); c.translate(x, y); PA.shapePath(c, q.look === 'both' ? PA.SHAPES[(v - 1 + S.dseed) % 7] : 'circle', z, z); c.fillStyle = col; c.fill(); if (S.style === 'outline') { c.strokeStyle = S.fg; c.lineWidth = 2; c.stroke(); } c.restore();
    });
    if (s.sel !== null) { const [x, y] = this.xy(g, s.sel); c.strokeStyle = S.fg; c.lineWidth = 4; c.strokeRect(x - T / 2 + 3, y - T / 2 + 3, T - 6, T - 6); }
    c.restore();
  },
  hud(g) { const c = g.cfg; return c.mode === 'merge' ? [] : c.limit === 'moves' ? [['Moves', g.st.left]] : [['Time', Math.max(0, Math.ceil(c.time - g.t))]]; },
  objects(g) { const T = g.cfg.T, s = g.st; return s.b.map((v, i) => { const [x, y] = this.xy(g, i); return v ? { cls: 'pickup', name: 'tile', text: String(v), x, y, w: T * 0.8, h: T * 0.8 } : null; }).filter(Boolean); },
  oracle(g) {
    const c = g.cfg, s = g.st;
    if (c.mode === 'merge') {
      const n = c.n, W = []; for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) W[y * n + x] = Math.pow(3, y * n + (y & 1 ? n - 1 - x : x) - n * n + 1);
      const ev = b => { let v = 0, e = 0; for (let i = 0; i < n * n; i++) { v += b[i] * W[i]; if (!b[i]) e++; } return v + e * 3 * c.base; };
      const best = (b, d) => { let m = -1, k = null; for (const q of ['down', 'left', 'right', 'up']) { const r = this.slide(c, b, q); if (!r.moved) continue; let v = ev(r.b) + r.gain * 0.3; if (d) { const e = []; r.b.forEach((z, i) => { if (!z) e.push(i); }); let t = 0; const pick = e.filter((_, i) => i % Math.max(1, Math.floor(e.length / 5)) === 0); for (const i of pick) { const z = r.b.slice(); z[i] = c.base; t += best(z, d - 1).m; } v = v * 0.3 + t / Math.max(1, pick.length); } if (v > m) { m = v; k = q; } } return { m, k }; };
      const r = best(s.b, 2); return r.k ? { tap: [r.k] } : {};
    }
    if (s.phase !== 'idle') return {};
    if (c.mode === 'pop') {                 // grow one colour's group by clearing others, then cash it in
      const n = c.n, all = b => { const seen = new Set(), o = []; b.forEach((v, i) => { if (!v || seen.has(i)) return; const S = this.group(c, b, i); S.forEach(j => seen.add(j)); o.push([S.size, i, v]); }); return o.sort((a, b) => b[0] - a[0]); };
      const G = all(s.b), big = G[0], last = c.limit === 'moves' ? s.left <= 2 : c.time - g.t < 2.5; let pick = big;
      if (!last && big[0] < n * n * 0.42) { let m = -1; for (const q of G) { if (q[0] < 2 || q[2] === big[2]) continue; const b = s.b.slice(); for (const i of this.group(c, b, q[1])) b[i] = 0; for (let x = 0; x < n; x++) { const col = []; for (let y = n - 1; y >= 0; y--) if (b[y * n + x]) col.push(b[y * n + x]); for (let y = n - 1; y >= 0; y--) b[y * n + x] = col[n - 1 - y] || 0; } const same = all(b).find(k => k[2] === big[2]); const v = (same ? same[0] : 0) + q[0] * 0.3; if (v > m) { m = v; pick = q; } } }
      return { at: this.xy(g, pick[1]), click: true };
    }
    const w = this.swaps(c, s.b).sort((a, b) => b[0] - a[0] || b[1] - a[1])[0]; if (!w) return {};
    const to = s.sel === null ? w[1] : s.sel === w[1] ? w[2] : s.sel === w[2] ? w[1] : s.sel; return { at: this.xy(g, to), click: true };
  },
});
