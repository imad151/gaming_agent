/* stealth: a maze with patrolling guards that see along corridors; collect everything, then leave. */
PA.family('stealth', {
  genre: 'Adventure', titles: ['Museum After Dark', 'Quiet Feet', 'Vault Mouse', 'No Alarm', 'Shadow Clerk', 'Gallery Heist'],
  config(r) {
    const w = r.int(8, 11) * 2 + 1, h = r.int(5, 7) * 2 + 1, T = r.int(34, 40);
    return { w, h, T, W: w * T, H: h * T, cell: r.pick([12, 12, 14]), loops: r.range(0.18, 0.35), guards: r.int(1, 3), view: r.int(2, 4), gcell: r.pick([24, 28, 32]), gems: r.int(4, 7), val: r.pick([1, 10, 25]), exit: r.pick([25, 50, 100]), lives: r.int(2, 4), dark: r.chance(0.3), time: r.chance(0.4) ? r.pick([60, 90]) : 0, labels: ['Score', 'Loot', 'SCORE', 'Points'] };
  },
  brief(g) {
    const c = g.cfg;
    return {
      description: `Sneak through a maze, collect all ${g.describe('pickup')} and then reach the ${g.skin.roles.goal.name} exit, which opens when none are left. The ${g.describe('enemy')} patrol fixed routes and see ${c.view} squares ahead (the shaded squares): being seen or touched costs one of ${c.lives} lives.${c.dark ? ' Only the area around you is lit.' : ''}${c.time ? ` Each floor has a limit of ${c.time} seconds.` : ''} Score is ${c.val} per item plus ${c.exit} per floor escaped.`,
      controls: `Hold ${g.moveText()} to walk square by square.`,
    };
  },
  init(g) { g.st = { floor: 1, lives: g.cfg.lives }; this.build(g); },
  build(g) { for (let k = 0; k < 25; k++) { this.make(g); if (this.solvable(g, g.st.start, 0) && this.solvable(g, g.st.exit, 97)) return; } this.make(g); g.st.guards = []; },
  /** Whether every item, the exit and the start can be reached from a square without being seen (squares against time). */
  solvable(g, from, lag) {
    const c = g.cfg, s = g.st, w = c.w, need = new Set([...s.gems, s.exit, s.start].map(k => k[1] * w + k[0])), gs = s.guards.map(q => ({ ...q })); let front = new Set([from[1] * w + from[0]]); need.delete(from[1] * w + from[0]);
    const slot = () => { const D = new Set(); for (let i = 0; i < c.cell; i++) { if (i % 4 === 0 || i === c.cell - 1) for (const q of gs) for (const v of this.sight(g, q)) D.add(v[1] * w + v[0]); gs.forEach(q => this.gstep(q, c.gcell)); } return D; };
    for (let i = 0; i < lag; i++) slot();
    let D = slot();
    for (let t = 0; t < 170 && need.size; t++) {
      const nx = new Set(), E = slot();            // a square must stay unseen for the slot after the step too
      for (const k of front) for (const m of [0, 1, -1, w, -w]) if (s.open[k + m] && !D.has(k + m) && !E.has(k + m) && !(m && D.has(k))) { nx.add(k + m); need.delete(k + m); }
      front = nx; D = E; if (!front.size) return false;
    }
    return !need.size;
  },
  make(g) {
    const c = g.cfg, s = g.st, r = g.r, { w, h } = c, open = new Uint8Array(w * h), id = (x, y) => y * w + x, st = [[1, 1]]; open[id(1, 1)] = 1;
    while (st.length) { const [x, y] = st[st.length - 1], d = r.shuffle([[2, 0], [-2, 0], [0, 2], [0, -2]]).find(([a, b]) => x + a > 0 && y + b > 0 && x + a < w && y + b < h && !open[id(x + a, y + b)]); if (!d) { st.pop(); continue; } open[id(x + d[0] / 2, y + d[1] / 2)] = 1; open[id(x + d[0], y + d[1])] = 1; st.push([x + d[0], y + d[1]]); }
    for (let y = 1; y < h - 1; y++) for (let x = 1; x < w - 1; x++) if (!open[id(x, y)] && ((x & 1) !== (y & 1)) && r.chance(c.loops)) open[id(x, y)] = 1;
    Object.assign(s, { open, start: [1, h - 2], exit: [w - 2, 1], lt: 0 }); const cells = []; for (let y = 1; y < h; y += 2) for (let x = 1; x < w; x += 2) if (x + (h - y) > 7) cells.push([x, y]);
    const pick = r.shuffle(cells.filter(k => !(k[0] === w - 2 && k[1] === 1))); s.gems = pick.splice(0, c.gems); s.guards = [];
    for (let i = 0; i < Math.min(3, c.guards + Math.floor((s.floor - 1) / 2)); i++) { let route = null; for (let k = 0; k < 30 && !route; k++) { const a = r.pick(pick), b = r.pick(pick); const p = PA.bfs(a[0], a[1], w, h, (x, y) => open[id(x, y)], (x, y) => x === b[0] && y === b[1]); if (p && p.length >= 5 && p.length <= 14) route = [a, ...p]; } if (route) s.guards.push({ route, i: 0, d: 1, n: 0 }); }
    this.spawn(g);
  },
  spawn(g) { const s = g.st; s.p = { c: s.start.slice(), to: null, n: 0, inv: 90, dir: [1, 0] }; },
  gstep(q, cell) { if (++q.n >= cell) { q.n = 0; q.i += q.d; if (q.i + q.d < 0 || q.i + q.d >= q.route.length) q.d = -q.d; } },
  gpos(q, cell) { const a = q.route[q.i], b = q.route[q.i + q.d] || a, f = q.n / cell; return { x: a[0] + (b[0] - a[0]) * f, y: a[1] + (b[1] - a[1]) * f, c: f < 0.5 ? a : b, dir: [b[0] - a[0], b[1] - a[1]] }; },
  sight(g, q) { const s = g.st, c = g.cfg, o = this.gpos(q, c.gcell), out = [o.c]; let [x, y] = o.c; for (let i = 0; i < c.view; i++) { x += o.dir[0]; y += o.dir[1]; if (!s.open[y * c.w + x]) break; out.push([x, y]); } return out; },
  ppos(g) { const p = g.st.p, f = p.to ? p.n / g.cfg.cell : 0; return [p.c[0] + (p.to ? (p.to[0] - p.c[0]) * f : 0), p.c[1] + (p.to ? (p.to[1] - p.c[1]) * f : 0)]; },
  update(g, dt) {
    const c = g.cfg, s = g.st, p = s.p; s.lt += dt; p.inv = Math.max(0, p.inv - 1);
    if (p.to && ++p.n >= c.cell) { p.c = p.to; p.to = null; p.n = 0; }
    if (!p.to) { const d = g.dir4(); if (d) { p.dir = d; const x = p.c[0] + d[0], y = p.c[1] + d[1]; if (s.open[y * c.w + x]) { p.to = [x, y]; p.n = 0; } } }
    for (const q of s.guards) this.gstep(q, c.gcell);
    const [x, y] = this.ppos(g), at = [Math.round(x), Math.round(y)], T = c.T, i = s.gems.findIndex(k => k[0] === at[0] && k[1] === at[1]);
    if (i >= 0) { s.gems.splice(i, 1); g.add(c.val, (x + 0.5) * T, (y + 0.5) * T); g.burst((x + 0.5) * T, (y + 0.5) * T, 'pickup'); }
    const late = c.time && s.lt > c.time;
    if (late || (!p.inv && s.guards.some(q => this.sight(g, q).some(k => k[0] === at[0] && k[1] === at[1])))) { g.burst((x + 0.5) * T, (y + 0.5) * T, 'player', 20); if (--s.lives <= 0) return g.end(); if (late) s.lt = 0; this.spawn(g); return; }
    if (!s.gems.length && at[0] === s.exit[0] && at[1] === s.exit[1]) { g.add(c.exit, (x + 0.5) * T, (y + 0.5) * T); s.floor++; this.build(g); }
  },
  lit(g, x, y, m = 0) { if (!g.cfg.dark) return true; const [a, b] = this.ppos(g); return Math.hypot(x - a, y - b) < 4.6 + m; },
  draw(g, c) {
    const q = g.cfg, s = g.st, T = q.T, S = g.skin, C = v => (v + 0.5) * T;
    for (let y = 0; y < q.h; y++) for (let x = 0; x < q.w; x++) if (!s.open[y * q.w + x]) g.block(c, x * T, y * T, T + 0.5, T + 0.5);
    const e = s.exit; c.fillStyle = s.gems.length ? S.dim : g.color('goal'); c.fillRect(e[0] * T + 4, e[1] * T + 3, T - 8, T - 6); c.fillStyle = S.bg; c.fillRect(e[0] * T + 9, e[1] * T + 8, T - 18, T - 11); g.text(c, 'EXIT', C(e[0]), C(e[1]) + 1, 11, { align: 'center', color: s.gems.length ? S.dim : g.color('goal') });
    c.globalAlpha = 0.33; c.fillStyle = g.color('enemy'); for (const k of s.guards) for (const v of this.sight(g, k)) c.fillRect(v[0] * T, v[1] * T, T, T); c.globalAlpha = 1;
    for (const k of s.gems) g.spr(c, 'pickup', C(k[0]), C(k[1]), T * 0.52);
    for (const k of s.guards) { const o = this.gpos(k, q.gcell); g.spr(c, 'enemy', C(o.x), C(o.y), T * 0.74); }
    const [x, y] = this.ppos(g); g.spr(c, 'player', C(x), C(y), T * 0.68, T * 0.68, { flash: s.p.inv > 0 && g.state === 'playing' });
    if (q.dark) { const d = c.createRadialGradient(C(x), C(y), T * 3, C(x), C(y), T * 4.8); d.addColorStop(0, 'rgba(0,0,0,0)'); d.addColorStop(1, S.dark ? '#000' : '#3a3a3a'); c.fillStyle = d; c.fillRect(0, 0, q.W, q.H); }
  },
  hud(g) { const h = [['Lives', g.st.lives], ['Left', g.st.gems.length], ['Floor', g.st.floor]]; if (g.cfg.time) h.push(['Time', Math.max(0, Math.ceil(g.cfg.time - g.st.lt))]); return h; },
  objects(g) {
    const c = g.cfg, s = g.st, T = c.T, o = (cls, name, x, y, z, vx, vy) => ({ cls, name, x: (x + 0.5) * T, y: (y + 0.5) * T, w: T * z, h: T * z, vx, vy }), [x, y] = this.ppos(g), v = T * 60 / c.cell, gv = T * 60 / c.gcell, p = s.p, L = k => this.lit(g, k.x / T - 0.5, k.y / T - 0.5);
    return [o('player', 'player', x, y, 0.68, p.to ? (p.to[0] - p.c[0]) * v : 0, p.to ? (p.to[1] - p.c[1]) * v : 0), ...s.guards.map(q => { const k = this.gpos(q, c.gcell); return o('enemy', 'guard', k.x, k.y, 0.74, k.dir[0] * gv, k.dir[1] * gv); }), ...s.guards.flatMap(q => this.sight(g, q).slice(1).map(k => o('hazard', 'sight', k[0], k[1], 1))), ...s.gems.map(k => o('pickup', 'item', k[0], k[1], 0.52)), o('goal', s.gems.length ? 'exit_closed' : 'exit', s.exit[0], s.exit[1], 0.8)].filter(L);
  },
  oracle(g) {                              // search over (square, time) against the guards' predicted sight
    const c = g.cfg, s = g.st, p = s.p, w = c.w, from = p.to || p.c, D = 100, wait0 = p.to ? c.cell - p.n : 0;
    const gs = s.guards.map(q => ({ ...q })), danger = [];
    for (let i = 0; i < wait0; i++) gs.forEach(q => this.gstep(q, c.gcell));
    for (let k = 0; k <= D; k++) { const S = new Set(); for (let i = 0; i < c.cell; i++) { if (i % 4 === 0 || i === c.cell - 1) if (k * c.cell + i + wait0 >= p.inv - 12) for (const q of gs) for (const v of this.sight(g, q)) S.add(v[1] * w + v[0]); gs.forEach(q => this.gstep(q, c.gcell)); } danger.push(S); }
    const goals = new Set((s.gems.length ? s.gems : [s.exit]).map(k => k[1] * w + k[0])), f = from[1] * w + from[0], M = [[0, 0], [1, 0], [-1, 0], [0, 1], [0, -1]];
    let front = [{ k: f, first: null }], deep = null;
    for (let t = 0; t < D && front.length; t++) {
      const seen = new Set(), nx = [];
      for (const e of front) for (const m of M) {
        const k = e.k + m[1] * w + m[0]; if (!s.open[k] || seen.has(k) || danger[t].has(k) || (m[0] || m[1] ? danger[t].has(e.k) : false) || (danger[t + 1] && danger[t + 1].has(k))) continue;
        const q = { k, first: e.first || m }; if (goals.has(k)) { const d = q.first; return d[0] || d[1] ? { hold: [PA.dirName(d[0], d[1])] } : {}; } seen.add(k); nx.push(q);
      }
      front = nx; if (nx.length) deep = nx[0];
    }
    const d = deep && deep.first; return d && (d[0] || d[1]) ? { hold: [PA.dirName(d[0], d[1])] } : {};
  },
});
