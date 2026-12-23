/* snake: grid snake with ticks of 0.2 s or more, optional walls, wrap-around and rocks. */
PA.family('snake', {
  genre: 'Arcade', noOverlay: true, titles: ['Long Lunch', 'Noodle', 'Ribbon Eater', 'Worm Works', 'Tail Trouble', 'Slither Lane'],
  config(r) {
    const T = r.int(30, 38), w = r.int(15, 22), h = r.int(12, 16);
    return { T, w, h, W: w * T, H: h * T, tick: r.int(12, 18), min: r.int(12, 13), wrap: r.chance(0.35), rocks: r.chance(0.5) ? r.int(4, 10) : 0, value: r.pick([1, 1, 5, 10]), grow: r.int(1, 2), foods: r.int(1, 3), body: r.pick(['blocks', 'round', 'gaps']), labels: ['Score', 'Score', 'Food', 'Points'] };
  },
  brief(g) {
    const c = g.cfg;
    return {
      description: `Steer a ${g.flow.steps.some(s => s.choose) ? '' : g.skin.roles.player.name + ' '}snake to eat ${g.describe('pickup')}; each one makes it longer. ${c.wrap ? 'The edges wrap around, but running into your own body' : 'Hitting the edge or your own body'}${c.rocks ? ` or a rock (${g.skin.roles.hazard.name})` : ''} ends the run. Score is ${c.value} per item eaten.`,
      controls: `The snake moves by itself; press ${g.moveText()} to turn. It cannot reverse.`,
    };
  },
  init(g) {
    const c = g.cfg, y = Math.floor(c.h / 2), s = g.st = { b: [], d: [1, 0], q: [], n: 0, grow: 0, rocks: [], food: [] };
    for (let i = 0; i < 4; i++) s.b.push([Math.floor(c.w / 3) - i, y]);
    while (s.rocks.length < c.rocks) { const k = [g.r.int(1, c.w - 2), g.r.int(1, c.h - 2)]; if (Math.abs(k[1] - y) > 1) s.rocks.push(k); }
    for (let i = 0; i < c.foods; i++) this.food(g);
  },
  used(g, x, y, tail) { const s = g.st, e = k => k[0] === x && k[1] === y; return s.rocks.some(e) || s.b.slice(0, tail ? s.b.length : -1).some(e); },
  food(g) { const c = g.cfg, s = g.st; for (let k = 0; k < 300; k++) { const x = g.r.int(0, c.w - 1), y = g.r.int(0, c.h - 1); if (!this.used(g, x, y, true) && !s.food.some(f => f[0] === x && f[1] === y)) { s.food.push([x, y]); return; } } },
  update(g) {
    const c = g.cfg, s = g.st, e = g.dir4(true);
    if (e && s.q.length < 2) s.q.push(e);
    if (++s.n < Math.max(c.min, c.tick - Math.floor(s.b.length / 12))) return;
    s.n = 0;
    let d = s.q.shift() || (g.dir4() || null);
    if (d && (d[0] !== -s.d[0] || d[1] !== -s.d[1]) ) s.d = [d[0], d[1]];
    let x = s.b[0][0] + s.d[0], y = s.b[0][1] + s.d[1];
    if (c.wrap) { x = (x + c.w) % c.w; y = (y + c.h) % c.h; }
    if (x < 0 || y < 0 || x >= c.w || y >= c.h || this.used(g, x, y, s.grow > 0)) { g.burst((s.b[0][0] + 0.5) * c.T, (s.b[0][1] + 0.5) * c.T, 'player', 24); return g.end(); }
    s.b.unshift([x, y]); if (s.grow > 0) s.grow--; else s.b.pop();
    const i = s.food.findIndex(f => f[0] === x && f[1] === y);
    if (i >= 0) { s.food.splice(i, 1); s.grow += c.grow; g.add(c.value, (x + 0.5) * c.T, (y + 0.5) * c.T); g.burst((x + 0.5) * c.T, (y + 0.5) * c.T, 'pickup'); this.food(g); if (!s.food.length) g.end(true); }
  },
  draw(g, c) {
    const q = g.cfg, s = g.st, T = q.T;
    if (!q.wrap) { c.strokeStyle = g.skin.wallHi; c.lineWidth = 6; c.strokeRect(0, 0, q.W, q.H); }
    for (const k of s.rocks) g.block(c, k[0] * T + 2, k[1] * T + 2, T - 4, T - 4, g.color('hazard'));
    for (const f of s.food) g.spr(c, 'pickup', (f[0] + 0.5) * T, (f[1] + 0.5) * T, T * 0.7);
    s.b.forEach((b, i) => {
      const x = b[0] * T, y = b[1] * T, m = q.body === 'gaps' ? 4 : 1.5; c.fillStyle = i ? g.color('player') : PA.shade(g.color('player'), g.skin.dark ? 1.45 : 0.6);
      if (q.body === 'round') { c.beginPath(); c.arc(x + T / 2, y + T / 2, T * 0.48, 0, 7); c.fill(); } else c.fillRect(x + m, y + m, T - 2 * m, T - 2 * m);
      if (!i) { c.fillStyle = g.skin.bg; const [dx, dy] = s.d; for (const k of [-1, 1]) c.fillRect(x + T / 2 + dx * T * 0.2 + dy * k * T * 0.2 - 2.5, y + T / 2 + dy * T * 0.2 + dx * k * T * 0.2 - 2.5, 5, 5); }
    });
  },
  hud(g) { return [['Length', g.st.b.length]]; },
  objects(g) {
    const c = g.cfg, s = g.st, T = c.T, v = T * 60 / c.tick, o = (cls, name, k, e) => ({ cls, name, x: (k[0] + 0.5) * T, y: (k[1] + 0.5) * T, w: T, h: T, ...e });
    return [o('player', 'head', s.b[0], { vx: s.d[0] * v, vy: s.d[1] * v }), ...s.b.slice(1).map(k => o('hazard', 'body', k)), ...s.rocks.map(k => o('hazard', 'rock', k)), ...s.food.map(k => o('pickup', 'food', k))];
  },
  oracle(g) {
    const c = g.cfg, s = g.st, [hx, hy] = s.b[0], N = s.b.length, at = new Map(s.b.map((b, i) => [b[1] * c.w + b[0], i])), rock = new Set(s.rocks.map(k => k[1] * c.w + k[0]));
    const free = (x, y) => { const k = y * c.w + x; return !rock.has(k) && !(at.has(k) && at.get(k) < N - 1); };
    const step = (dx, dy) => { let x = hx + dx, y = hy + dy; if (c.wrap) { x = (x + c.w) % c.w; y = (y + c.h) % c.h; } return x < 0 || y < 0 || x >= c.w || y >= c.h || !free(x, y) ? null : [x, y]; };
    const area = (x, y) => { const seen = new Set([y * c.w + x]), q = [[x, y]]; for (let i = 0; i < q.length && i < N * 2 + 40; i++) for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) { let a = q[i][0] + dx, b = q[i][1] + dy; if (c.wrap) { a = (a + c.w) % c.w; b = (b + c.h) % c.h; } const k = b * c.w + a; if (a < 0 || b < 0 || a >= c.w || b >= c.h || seen.has(k) || !free(a, b)) continue; seen.add(k); q.push([a, b]); } return q.length; };
    const path = PA.bfs(hx, hy, c.w, c.h, free, (x, y) => s.food.some(f => f[0] === x && f[1] === y), { wrap: c.wrap });
    let best = null, bv = -1;
    for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
      if (dx === -s.d[0] && dy === -s.d[1]) continue;
      const q = step(dx, dy); if (!q) continue;
      const a = area(q[0], q[1]); let v = Math.min(a, N * 1.5 + 20) * 10 + (path && path[0][0] === q[0] && path[0][1] === q[1] ? 6 : 0) + (dx === s.d[0] && dy === s.d[1] ? 1 : 0);
      if (v > bv) { bv = v; best = [dx, dy]; }
    }
    if (!best || (best[0] === s.d[0] && best[1] === s.d[1])) return {};
    return { hold: [PA.dirName(best[0], best[1])] };
  },
});
