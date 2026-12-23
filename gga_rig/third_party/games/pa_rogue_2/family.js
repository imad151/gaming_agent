/* rogue: turn-based dungeon with a fuel limit, items, monsters and stairs. */
PA.family('rogue', {
  genre: 'Adventure', titles: ['Lamp Oil', 'Deep Errand', 'Below the Mill', 'Cellar Crawl', 'Ember Descent', 'Last Lantern'],
  config(r) {
    const T = r.int(32, 40), vw = r.int(18, 23), vh = r.int(12, 15), scroll = r.chance(0.45), res = r.pick(['Fuel', 'Oil', 'Battery', 'Food', 'Air']);
    return { T, vw, vh, w: scroll ? Math.round(vw * 1.4) : vw, h: scroll ? Math.round(vh * 1.4) : vh, W: vw * T, H: vh * T, res, fuel: r.int(70, 100), refill: r.int(28, 40), mode: r.pick(['sum', 'sum', 'mult']), item: r.pick([1, 5, 10]), deep: r.pick([10, 25, 50]), foes: r.chance(0.75), bite: r.int(6, 10), anim: r.int(5, 9), labels: ['Score', 'SCORE', 'Loot', 'Score'] };
  },
  brief(g) {
    const c = g.cfg;
    return {
      description: `Explore a turn-based dungeon: gather ${g.describe('pickup')}, pick up ${g.skin.roles.goal.name} canisters for +${c.refill} ${c.res.toLowerCase()}, and take the stairs down before the ${c.res.toLowerCase()} runs out.${c.foes ? ` The ${g.describe('enemy')} move when you move; each hit costs ${c.bite} ${c.res.toLowerCase()}, and walking into one kills it.` : ''} Score is ${c.mode === 'mult' ? 'the current floor number times the items gathered' : `${c.item} per item plus ${c.deep} per floor descended`}.`,
      controls: `Press ${g.moveText()} for one step per press (presses made while a step is still animating are ignored). Every step costs 1 ${c.res.toLowerCase()}, bumping a wall included; at 0 the run ends.`,
    };
  },
  init(g) { g.st = { floor: 1, fuel: g.cfg.fuel, items: 0, a: 0 }; this.build(g); },
  build(g) {
    const c = g.cfg, r = g.r, s = g.st, { w, h } = c, open = new Set(), id = (x, y) => y * w + x, rooms = []; s.a = 0; s.from = null;
    const want = Math.max(4, Math.round(w * h / 50));
    for (let k = 0; k < 80 && rooms.length < want; k++) { const a = r.int(3, 6), b = r.int(2, 4), x = r.int(1, w - a - 1), y = r.int(1, h - b - 1); if (rooms.some(q => x < q.x + q.a + 1 && q.x < x + a + 1 && y < q.y + q.b + 1 && q.y < y + b + 1)) continue; rooms.push({ x, y, a, b }); for (let i = 0; i < a; i++) for (let j = 0; j < b; j++) open.add(id(x + i, y + j)); }
    const mid = q => [q.x + (q.a >> 1), q.y + (q.b >> 1)];
    for (let i = 1; i < rooms.length; i++) { let [x, y] = mid(rooms[i - 1]); const [X, Y] = mid(rooms[i]), hor = r.chance(0.5); const go = ax => { while (ax ? x !== X : y !== Y) { if (ax) x += Math.sign(X - x); else y += Math.sign(Y - y); open.add(id(x, y)); } }; go(hor); go(!hor); }
    const [px, py] = mid(rooms[0]); s.open = open; s.p = [px, py]; const st = mid(rooms[rooms.length - 1]); s.stairs = st; s.dir = [1, 0];
    const free = r.shuffle([...open]).filter(k => Math.abs(k % w - px) + Math.abs(Math.floor(k / w) - py) > 2 && k !== id(...st)), take = n => free.splice(0, n).map(k => [k % w, Math.floor(k / w)]);
    s.loot = take(r.int(4, 7)); s.cans = take(s.floor < 4 ? r.int(1, 2) : 1); s.foes = c.foes ? take(Math.min(6, 1 + Math.floor(s.floor / 2) + r.int(0, 1))) : [];
    this.camera(g);
  },
  camera(g) { const c = g.cfg, s = g.st, T = c.T, [x, y] = this.pp(g); g.cam.x = PA.clamp(x - c.W / 2, 0, c.w * T - c.W); g.cam.y = PA.clamp(y - c.H / 2, 0, c.h * T - c.H); },
  pp(g) { const s = g.st, T = g.cfg.T, f = s.from ? s.a / g.cfg.anim : 0; return [(s.p[0] + 0.5 - (f ? s.from[0] * f : 0)) * T, (s.p[1] + 0.5 - (f ? s.from[1] * f : 0)) * T]; },
  update(g) {
    const c = g.cfg, s = g.st, w = c.w, T = c.T;
    if (s.a > 0) { s.a--; this.camera(g); return; }
    const d = g.dir4(true); if (!d) return; s.dir = d;
    const x = s.p[0] + d[0], y = s.p[1] + d[1], same = k => k[0] === x && k[1] === y; s.a = c.anim; s.from = null; s.fuel--;
    const i = s.foes.findIndex(same);
    if (i >= 0) { s.foes.splice(i, 1); g.burst((x + 0.5) * T, (y + 0.5) * T, 'enemy', 14); }
    else if (x >= 0 && y >= 0 && x < w && y < c.h && s.open.has(y * w + x)) { s.p = [x, y]; s.from = [d[0], d[1]]; }
    const got = (a, f) => { const j = a.findIndex(k => k[0] === s.p[0] && k[1] === s.p[1]); if (j >= 0) { a.splice(j, 1); f(); } }, X = (s.p[0] + 0.5) * T, Y = (s.p[1] + 0.5) * T;
    got(s.loot, () => { s.items++; if (c.mode === 'sum') g.score += c.item; g.pop(X, Y, '+1'); g.burst(X, Y, 'pickup'); }); got(s.cans, () => { s.fuel += c.refill; g.pop(X, Y, '+' + c.refill); g.burst(X, Y, 'goal'); });
    for (const f of s.foes) {
      const dx = s.p[0] - f[0], dy = s.p[1] - f[1], near = Math.abs(dx) + Math.abs(dy); if (near === 1) { s.fuel -= c.bite; g.burst(X, Y, 'player', 12); g.pop(X, Y, '-' + c.bite); continue; }
      let m = near < 7 ? (Math.abs(dx) > Math.abs(dy) ? [Math.sign(dx), 0] : [0, Math.sign(dy)]) : g.r.pick([[1, 0], [-1, 0], [0, 1], [0, -1]]); const nx = f[0] + m[0], ny = f[1] + m[1];
      if (s.open.has(ny * w + nx) && !s.foes.some(k => k[0] === nx && k[1] === ny) && !(nx === s.p[0] && ny === s.p[1])) { f[0] = nx; f[1] = ny; }
    }
    if (s.p[0] === s.stairs[0] && s.p[1] === s.stairs[1]) { s.floor++; if (c.mode === 'sum') g.score += c.deep; this.build(g); }
    if (c.mode === 'mult') g.score = s.floor * s.items;
    if (s.fuel <= 0) { s.fuel = 0; g.end(); }
    this.camera(g);
  },
  draw(g, c) {
    const q = g.cfg, s = g.st, T = q.T, S = g.skin, x0 = Math.floor(g.cam.x / T), y0 = Math.floor(g.cam.y / T), P = k => [(k[0] + 0.5) * T, (k[1] + 0.5) * T];
    for (let y = y0; y <= y0 + q.vh; y++) for (let x = x0; x <= x0 + q.vw; x++) { if (x >= q.w || y >= q.h) continue; if (s.open.has(y * q.w + x)) { c.fillStyle = (x + y) & 1 ? S.bg : S.bg2; c.fillRect(x * T, y * T, T + 0.5, T + 0.5); } else g.block(c, x * T, y * T, T + 0.5, T + 0.5, S.wallLo); }
    const [sx, sy] = P(s.stairs); c.fillStyle = S.fg; for (let i = 0; i < 4; i++) c.fillRect(sx - T * 0.4 + i * T * 0.2, sy - T * 0.4 + i * T * 0.2, T * 0.8 - i * T * 0.2, T * 0.13);
    for (const k of s.loot) g.spr(c, 'pickup', ...P(k), T * 0.58);
    for (const k of s.cans) { const [x, y] = P(k); c.fillStyle = g.color('goal'); c.fillRect(x - T * 0.22, y - T * 0.25, T * 0.44, T * 0.56); c.fillRect(x - T * 0.1, y - T * 0.37, T * 0.2, T * 0.12); c.fillStyle = S.bg; c.fillRect(x - T * 0.12, y - 2, T * 0.24, 4); }
    for (const k of s.foes) g.spr(c, 'enemy', ...P(k), T * 0.72);
    const [x, y] = this.pp(g); g.spr(c, 'player', x, y, T * 0.72);
  },
  hud(g) { return [[g.cfg.res, g.st.fuel], ['Floor', g.st.floor], ['Items', g.st.items]]; },
  objects(g) { const s = g.st, T = g.cfg.T, o = (cls, name, k) => ({ cls, name, x: (k[0] + 0.5) * T, y: (k[1] + 0.5) * T, w: T * 0.72, h: T * 0.72 }); const [x, y] = this.pp(g); return [{ cls: 'player', x, y, w: T * 0.72, h: T * 0.72 }, o('goal', 'stairs', s.stairs), ...s.loot.map(k => o('pickup', 'item', k)), ...s.cans.map(k => o('pickup', 'fuel', k)), ...s.foes.map(k => o('enemy', 'monster', k))]; },
  oracle(g) {
    const c = g.cfg, s = g.st; if (s.a > 0) return {};
    const w = c.w, free = (x, y) => s.open.has(y * w + x), is = a => (x, y) => a.some(k => k[0] === x && k[1] === y), stairs = is([s.stairs]);
    const go = (goal, avoid) => PA.bfs(s.p[0], s.p[1], w, c.h, (x, y) => free(x, y) && !(avoid && stairs(x, y)), goal, { move: true });
    const out = go(stairs), need = out ? out.length : 99; let best = null;
    const can = go(is(s.cans), true), loot = go(is(s.loot), true);
    if (can && can.length < c.refill * 0.8 && can.length < s.fuel) best = can;
    if (loot && s.fuel > loot.length + need + 8 && loot.length < 14 && (!best || loot.length < best.length)) best = loot;
    const path = best || out || loot; if (!path || !path.length) return {};
    const near = s.foes.find(f => Math.abs(f[0] - s.p[0]) + Math.abs(f[1] - s.p[1]) === 1); const t = near || path[0];
    return { tap: [PA.dirName(t[0] - s.p[0], t[1] - s.p[1])] };
  },
});
