/* sokoban: push crates onto marks; levels are made by pulling crates backwards, so each has a solution. */
PA.family('sokoban', {
  genre: 'Puzzle', titles: ['Crate Shift', 'Push Room', 'Tidy Warehouse', 'Box Logic', 'Shove', 'Storeroom'],
  config(r) {
    const w = r.int(8, 10), h = r.int(7, 8), T = r.int(56, 68);
    return { w, h, T, W: w * T + (r.chance(0.4) ? 120 : 0), H: h * T, crates: r.int(1, 2), walls: r.int(4, 9), keys: { undo: [r.pick(['z', 'u'])], reset: [r.pick(['x', 'Backspace', 't'])] }, per: r.pick([1, 10, 100]), budget: r.chance(0.7), labels: ['Solved', 'Score', 'Score', 'Levels'], anim: r.int(5, 9) };
  },
  brief(g) {
    const c = g.cfg;
    return {
      description: `Push every ${g.skin.roles.extra.name} crate onto a ${g.skin.roles.goal.name} mark to finish a level; crates can be pushed, one at a time, but never pulled. ${c.budget ? 'Each level has a limited number of steps, shown on screen; running out ends the run. ' : ''}Score is ${c.per > 1 ? c.per + ' per level solved' : 'the number of levels solved'}.`,
      controls: `Press ${g.moveText()} for one step per press. ${PA.keyName(c.keys.undo[0])} takes back a step and ${PA.keyName(c.keys.reset[0])} resets the level${c.budget ? ' (used steps are not refunded)' : ''}.`,
    };
  },
  init(g) { g.st = { level: 1, a: 0 }; this.build(g); },
  build(g) {
    const c = g.cfg, r = g.r, s = g.st, { w, h } = c, n = Math.min(3, c.crates + Math.floor((s.level - 1) / 3)), id = (x, y) => y * w + x;
    for (let tries = 0; tries < 200; tries++) {
      const wall = new Set(); for (let x = 0; x < w; x++) { wall.add(id(x, 0)); wall.add(id(x, h - 1)); } for (let y = 0; y < h; y++) { wall.add(id(0, y)); wall.add(id(w - 1, y)); }
      for (let i = 0; i < c.walls; i++) wall.add(id(r.int(1, w - 2), r.int(1, h - 2)));
      const open = []; for (let k = 0; k < w * h; k++) if (!wall.has(k)) open.push(k);
      if (open.length < 16) continue; const p0 = r.pick(open), reach = this.flood(p0, wall, w); if (reach.size !== open.length) continue;
      const marks = r.shuffle(open).slice(0, n); let boxes = marks.slice(), p = r.pick(open.filter(k => !marks.includes(k)));
      const D = [1, -1, w, -w]; let last = 0;
      for (let k = 0; k < 160; k++) { const d = r.chance(0.55) ? last : r.pick(D); last = d; const q = p + d, b = p - d; if (wall.has(q) || boxes.includes(q)) continue; if (boxes.includes(b) && r.chance(0.8)) boxes[boxes.indexOf(b)] = p; p = q; }
      if (boxes.some(b => marks.includes(b))) continue;
      const sol = this.solve(w, wall, marks, boxes, p); if (!sol || sol.length < 4 + 2 * Math.min(s.level, 4)) continue;
      Object.assign(s, { wall, marks, boxes, p, start: [boxes.slice(), p], hist: [], left: Math.max(30, sol.length * 3 + 10), from: null, a: 0, face: 'right', done: 0 }); g.memo = {}; return;
    }
    g.end(true);
  },
  flood(p, wall, w) { const S = new Set([p]), q = [p]; for (const k of q) for (const d of [1, -1, w, -w]) if (!wall.has(k + d) && !S.has(k + d)) { S.add(k + d); q.push(k + d); } return S; },
  solve(w, wall, marks, boxes, p, cap = 60000) {
    const D = [[1, 'right'], [-1, 'left'], [w, 'down'], [-w, 'up']], M = marks.slice().sort((a, b) => a - b).join(), key = (b, p) => b.join() + '|' + p;
    const corner = k => !marks.includes(k) && (wall.has(k - 1) || wall.has(k + 1)) && (wall.has(k - w) || wall.has(k + w));
    const b0 = boxes.slice().sort((a, b) => a - b), q = [[b0, p, -1, '']], seen = new Set([key(b0, p)]);
    for (let i = 0; i < q.length && i < cap; i++) {
      const [b, x] = q[i]; if (b.join() === M) { const out = []; let j = i; while (q[j][2] >= 0) { out.push(q[j][3]); j = q[j][2]; } return out.reverse(); }
      for (const [d, n] of D) { const y = x + d; if (wall.has(y)) continue; let nb = b; const j = b.indexOf(y); if (j >= 0) { const z = y + d; if (wall.has(z) || b.includes(z) || corner(z)) continue; nb = b.slice(); nb[j] = z; nb.sort((a, e) => a - e); } const k = key(nb, y); if (seen.has(k)) continue; seen.add(k); q.push([nb, y, i, n]); }
    }
    return null;
  },
  update(g) {
    const c = g.cfg, s = g.st, w = c.w;
    if (s.done) { if (--s.done === 0) { s.level++; this.build(g); } return; }
    if (s.a > 0) { s.a--; return; }
    if (g.pressed('undo') && s.hist.length) { [s.boxes, s.p] = s.hist.pop(); return; }
    if (g.pressed('reset')) { s.boxes = s.start[0].slice(); s.p = s.start[1]; s.hist = []; return; }
    const d = g.dir4(true); if (!d) return; s.face = d[2];
    const k = d[0] + d[1] * w, q = s.p + k, j = s.boxes.indexOf(q);
    if (s.wall.has(q) || (j >= 0 && (s.wall.has(q + k) || s.boxes.includes(q + k)))) return;
    s.hist.push([s.boxes.slice(), s.p]); if (s.hist.length > 300) s.hist.shift();
    s.from = [d[0], d[1], j]; s.a = c.anim; s.p = q; if (j >= 0) s.boxes[j] = q + k; s.left--;
    if (s.boxes.every(b => s.marks.includes(b))) { g.add(c.per, c.w * c.T / 2, c.H / 2); g.burst(c.w * c.T / 2, c.H / 2, 'goal', 30); s.done = 40; }
    else if (c.budget && s.left <= 0) g.end();
  },
  at(g, k, move) { const c = g.cfg, s = g.st, T = c.T, ox = (c.W - c.w * T) / 2, f = move && s.from ? s.a / c.anim : 0; return [ox + (k % c.w + 0.5 - (f ? s.from[0] * f : 0)) * T, (Math.floor(k / c.w) + 0.5 - (f ? s.from[1] * f : 0)) * T]; },
  draw(g, c) {
    const q = g.cfg, s = g.st, T = q.T, S = g.skin;
    for (const k of s.wall) { const [x, y] = this.at(g, k); g.block(c, x - T / 2, y - T / 2, T + 0.5, T + 0.5); }
    for (const k of s.marks) { const [x, y] = this.at(g, k); c.strokeStyle = g.color('goal'); c.lineWidth = 5; c.strokeRect(x - T * 0.32, y - T * 0.32, T * 0.64, T * 0.64); c.fillStyle = g.color('goal'); c.fillRect(x - 5, y - 5, 10, 10); }
    s.boxes.forEach((k, i) => { const [x, y] = this.at(g, k, s.from && s.from[2] === i), on = s.marks.includes(k); c.fillStyle = g.color('extra'); c.fillRect(x - T * 0.38, y - T * 0.38, T * 0.76, T * 0.76); c.strokeStyle = on ? g.color('goal') : 'rgba(0,0,0,.45)'; c.lineWidth = on ? 6 : 4; c.strokeRect(x - T * 0.34, y - T * 0.34, T * 0.68, T * 0.68); c.beginPath(); c.moveTo(x - T * 0.3, y - T * 0.3); c.lineTo(x + T * 0.3, y + T * 0.3); c.stroke(); });
    const [x, y] = this.at(g, s.p, true); g.spr(c, 'player', x, y, T * 0.62);
  },
  hud(g) { const h = [['Level', g.st.level]]; if (g.cfg.budget) h.push(['Steps left', g.st.left]); return h; },
  objects(g) { const s = g.st, T = g.cfg.T, o = (cls, name, k, z) => { const [x, y] = this.at(g, k); return { cls, name, x, y, w: T * z, h: T * z }; }; return [o('player', 'player', s.p, 0.62), ...s.boxes.map(k => o('pickup', 'crate', k, 0.76)), ...s.marks.map(k => o('goal', 'mark', k, 0.7)), ...[...s.wall].map(k => o('platform', 'wall', k, 1))]; },
  oracle(g) {
    const s = g.st, m = g.memo, key = s.boxes.join() + '|' + s.p; if (s.done || s.a > 0) return {};
    if (!m.plan || m.plan[key] === undefined) {
      m.plan = {}; const sol = this.solve(g.cfg.w, s.wall, s.marks, s.boxes, s.p);
      if (!sol) m.plan[key] = 'reset'; else { let b = s.boxes.slice(), p = s.p; const w = g.cfg.w, K = { right: 1, left: -1, down: w, up: -w }; for (const d of sol) { m.plan[b.join() + '|' + p] = d; const q = p + K[d], j = b.indexOf(q); if (j >= 0) { b = b.slice(); b[j] = q + K[d]; } p = q; } if (!sol.length) return {}; }
    }
    return { tap: [m.plan[key]] };
  },
});
