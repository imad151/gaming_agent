/* towerdef: buy towers in a shop, place them beside the path, survive waves. Mouse only (hotkeys optional). */
PA.family('towerdef', {
  genre: 'Strategy', noOverlay: true, schemes: ['none'], titles: ['Garden Gate', 'Path Keepers', 'Toll Road', 'Bastion Lane', 'Hedge Fort', 'The Long Bend'],
  config(r) {
    const T = r.int(50, 58), cols = r.int(11, 13), rows = r.int(7, 9), side = r.pick(['right', 'right', 'bottom']), names = r.shuffle(['Archer', 'Cannon', 'Frost', 'Zapper', 'Mortar', 'Dart', 'Laser']);
    const kinds = [{ cost: 50, range: 1.9, rate: 0.55, dmg: 9 }, { cost: 110, range: 1.6, rate: 1.1, dmg: 38 }, { cost: 160, range: 2.8, rate: 0.9, dmg: 42 }].slice(0, r.int(2, 3)).map((k, i) => ({ ...k, name: names[i], range: k.range * r.range(0.9, 1.15), dmg: Math.round(k.dmg * r.range(0.85, 1.2)) }));
    return {
      T, cols, rows, side, kinds, mw: cols * T, mh: rows * T, W: cols * T + (side === 'right' ? 170 : 0), H: rows * T + (side === 'bottom' ? 92 : 0),
      gold: r.pick([120, 150, 170]), lives: r.int(8, 15), manual: r.chance(0.45), reward: r.int(8, 12), hp: r.int(30, 42), grow: r.range(1.17, 1.22), ev: r.int(55, 75), keep: r.chance(0.5), hot: r.chance(0.4), per: r.pick([1, 10]), upgrade: r.chance(0.5),
      labels: ['Kills', 'Score', 'Score'],
    };
  },
  brief(g) {
    const c = g.cfg;
    return {
      description: `Place towers next to the road so they shoot the ${g.describe('enemy')} walking along it. Each kill pays gold for more towers; every enemy that reaches the end costs a life, and the run ends at 0 of ${c.lives} lives. Waves get stronger. Score is ${c.per > 1 ? c.per + ' per enemy killed' : 'the number of enemies killed'}.`,
      controls: `Use the mouse: click a tower in the ${c.side === 'right' ? 'panel on the right' : 'panel at the bottom'}${c.hot ? ` (or press 1-${c.kinds.length})` : ''} to select it, then click a free square off the road to build it${c.keep ? '; the selection stays for more of the same' : ''}. ${c.upgrade ? 'With nothing selected, click a tower to upgrade it. ' : ''}${c.manual ? 'Click the Next wave button to send each wave.' : 'Waves come by themselves.'}`,
    };
  },
  init(g) {
    const c = g.cfg, r = g.r, s = g.st = { gold: c.gold, lives: c.lives, wave: 0, en: [], tw: [], sh: [], sel: -1, queue: 0, gap: 0, timer: 12, n: 0 };
    let y = r.int(1, c.rows - 2), x = 0; const cells = [[0, y]];
    while (x < c.cols - 1) { const run = Math.min(r.int(2, 3), c.cols - 1 - x); for (let i = 0; i < run; i++) cells.push([++x, y]); if (x < c.cols - 1) { let ny = r.int(0, c.rows - 1); if (Math.abs(ny - y) < 2) ny = y > c.rows / 2 ? y - 3 : y + 3; ny = PA.clamp(ny, 0, c.rows - 1); while (y !== ny) { y += Math.sign(ny - y); cells.push([x, y]); } } }
    s.path = cells.map(k => [(k[0] + 0.5) * c.T, (k[1] + 0.5) * c.T]); s.road = new Set(cells.map(k => k.join())); s.len = (cells.length - 1) * c.T;
    const R = c.side === 'right', n = c.kinds.length; s.shop = c.kinds.map((k, i) => R ? { x: c.mw + 14, y: 14 + i * 84, w: 142, h: 74 } : { x: 12 + i * 156, y: c.mh + 10, w: 146, h: 72 });
    s.next = R ? { x: c.mw + 14, y: c.H - 62, w: 142, h: 48, label: 'Next wave' } : { x: c.W - 144, y: c.mh + 18, w: 130, h: 54, label: 'Next wave' };
  },
  pos(g, d) { const T = g.cfg.T, p = g.st.path, i = Math.min(p.length - 2, Math.max(0, Math.floor(d / T))), f = PA.clamp(d / T - i, -0.5, 1.5), a = p[i], b = p[i + 1]; return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, b[0] - a[0], b[1] - a[1]]; },
  start(g) { const s = g.st; s.wave++; s.queue += 4 + s.wave * 2; s.gap = 0; s.timer = 22; },
  up(g, t) { return Math.round(g.cfg.kinds[t.k].cost * 0.8 * t.lv); },
  update(g, dt) {
    const c = g.cfg, s = g.st, T = c.T, In = (p, b) => p.x >= b.x && p.x <= b.x + b.w && p.y >= b.y && p.y <= b.y + b.h;
    if (c.hot) for (let i = 0; i < c.kinds.length; i++) if (g.in.pressed.has(String(i + 1))) s.sel = i;
    if (g.in.clicks.some(k => k.b === 'right')) s.sel = -1;
    for (const p of g.clicks('left')) {
      const i = s.shop.findIndex(b => In(p, b));
      if (i >= 0) { s.sel = s.sel === i ? -1 : i; continue; }
      if (c.manual && In(p, s.next)) { if (!s.queue) this.start(g); continue; }
      const cx = Math.floor(p.x / T), cy = Math.floor(p.y / T); if (cx < 0 || cy < 0 || cx >= c.cols || cy >= c.rows) continue;
      const t = s.tw.find(q => q.cx === cx && q.cy === cy);
      if (t) { if (c.upgrade && s.sel < 0 && t.lv < 4 && s.gold >= this.up(g, t)) { s.gold -= this.up(g, t); t.lv++; g.burst(t.x, t.y, 'goal'); } continue; }
      if (s.sel >= 0 && !s.road.has(cx + ',' + cy) && s.gold >= c.kinds[s.sel].cost) { s.gold -= c.kinds[s.sel].cost; s.tw.push({ cx, cy, x: (cx + 0.5) * T, y: (cy + 0.5) * T, k: s.sel, cool: 0, lv: 1, a: 0 }); if (!c.keep) s.sel = -1; }
    }
    if (!c.manual && (s.timer -= dt) <= 0) this.start(g);
    if (s.queue && (s.gap -= dt) <= 0) { s.queue--; s.gap = 0.75; const hp = c.hp * Math.pow(c.grow, s.wave - 1), big = s.n++ % 7 === 6; s.en.push({ d: -T / 2, hp: hp * (big ? 3 : 1), max: hp * (big ? 3 : 1), v: c.ev * (big ? 0.7 : 1), z: big ? 1.35 : 1, x: -99, y: 0, vx: 0, vy: 0 }); }
    for (const e of s.en) { e.d += e.v * dt; const [x, y, dx, dy] = this.pos(g, e.d); e.x = x; e.y = y; e.vx = Math.sign(dx) * e.v; e.vy = Math.sign(dy) * e.v; if (e.d > s.len) { e.hp = -1e9; e.out = true; g.burst(x, y, 'hazard', 14); if (--s.lives <= 0) return g.end(); } }
    for (const t of s.tw) {
      const k = c.kinds[t.k]; if ((t.cool -= dt) > 0) continue; let m = null;
      for (const e of s.en) if (e.hp > 0 && Math.hypot(e.x - t.x, e.y - t.y) < k.range * T && (!m || e.d > m.d)) m = e;
      if (m) { t.cool = k.rate; t.a = Math.atan2(m.y - t.y, m.x - t.x); s.sh.push({ x: t.x, y: t.y, m, dmg: k.dmg * (1 + 0.7 * (t.lv - 1)), vx: 0, vy: 0, k: t.k }); }
    }
    for (const b of s.sh) { const d = Math.hypot(b.m.x - b.x, b.m.y - b.y), v = 460; if (b.m.hp <= 0) { b.dead = true; continue; } if (d < v * dt + 6) { b.dead = true; b.m.hp -= b.dmg; if (b.m.hp <= 0) { g.add(c.per, b.m.x, b.m.y); s.gold += c.reward * (b.m.z > 1 ? 3 : 1); g.burst(b.m.x, b.m.y, 'enemy'); } } else { b.vx = (b.m.x - b.x) / d * v; b.vy = (b.m.y - b.y) / d * v; b.x += b.vx * dt; b.y += b.vy * dt; } }
    s.sh = s.sh.filter(b => !b.dead); s.en = s.en.filter(e => e.hp > 0);
  },
  draw(g, c) {
    const q = g.cfg, s = g.st, T = q.T, S = g.skin, m = g.mouse;
    c.strokeStyle = S.bg3; c.lineWidth = 1; for (let i = 0; i <= q.cols; i++) { c.beginPath(); c.moveTo(i * T, 0); c.lineTo(i * T, q.mh); c.stroke(); } for (let j = 0; j <= q.rows; j++) { c.beginPath(); c.moveTo(0, j * T); c.lineTo(q.mw, j * T); c.stroke(); }
    c.fillStyle = S.wall; for (const k of s.road) { const [x, y] = k.split(',').map(Number); c.fillRect(x * T, y * T, T + 0.5, T + 0.5); }
    const e = s.path[s.path.length - 1]; c.fillStyle = g.color('goal'); c.fillRect(e[0] - T * 0.1, e[1] - T * 0.45, T * 0.55, T * 0.9); g.text(c, 'END', e[0] + T * 0.17, e[1], 13, { align: 'center', color: S.inv });
    const col = i => g.color(['player', 'projectile', 'extra'][i]);
    const tower = (x, y, k, z, a) => { c.fillStyle = S.bg3; c.fillRect(x - z * 0.42, y - z * 0.42, z * 0.84, z * 0.84); c.strokeStyle = S.dim; c.lineWidth = 1.5; c.strokeRect(x - z * 0.42, y - z * 0.42, z * 0.84, z * 0.84); c.save(); c.translate(x, y); c.rotate(a); c.fillStyle = S.fg; c.fillRect(0, -z * 0.07, z * 0.42, z * 0.14); c.restore(); c.fillStyle = col(k); c.save(); c.translate(x, y); PA.shapePath(c, ['circle', 'square', 'diamond'][k], z * 0.46, z * 0.46); c.fill(); c.restore(); };
    for (const t of s.tw) { tower(t.x, t.y, t.k, T, t.a); if (t.lv > 1) g.text(c, String(t.lv), t.x + T * 0.3, t.y + T * 0.28, 13, { align: 'center', halo: true }); }
    for (const n of s.en) { g.spr(c, 'enemy', n.x, n.y, T * 0.5 * n.z); c.fillStyle = '#000'; c.fillRect(n.x - 15, n.y - T * 0.34 * n.z - 4, 30, 5); c.fillStyle = g.color('goal'); c.fillRect(n.x - 15, n.y - T * 0.34 * n.z - 4, 30 * Math.max(0, n.hp / n.max), 5); }
    for (const b of s.sh) { c.fillStyle = col(b.k); c.beginPath(); c.arc(b.x, b.y, 4.5, 0, 7); c.fill(); }
    c.fillStyle = S.bg2; if (q.side === 'right') c.fillRect(q.mw, 0, 170, q.H); else c.fillRect(0, q.mh, q.W, 92);
    s.shop.forEach((b, i) => { const k = q.kinds[i], ok = s.gold >= k.cost; c.fillStyle = S.bg3; c.fillRect(b.x, b.y, b.w, b.h); c.strokeStyle = s.sel === i ? g.color('goal') : S.dim; c.lineWidth = s.sel === i ? 4 : 1.5; c.strokeRect(b.x, b.y, b.w, b.h); tower(b.x + 32, b.y + b.h / 2, i, 46, -0.8); g.text(c, k.name, b.x + 62, b.y + b.h * 0.32, 16, { max: b.w - 66 }); g.text(c, `$${k.cost}`, b.x + 62, b.y + b.h * 0.7, 17, { color: ok ? g.color('goal') : S.dim }); if (q.hot) g.text(c, String(i + 1), b.x + b.w - 14, b.y + b.h * 0.72, 13, { color: S.dim }); });
    if (q.manual) g.button(c, s.next, { off: s.queue > 0 });
    if (s.sel >= 0 && m.x > 0 && m.y > 0 && m.x < q.mw && m.y < q.mh) { const x = (Math.floor(m.x / T) + 0.5) * T, y = (Math.floor(m.y / T) + 0.5) * T; c.strokeStyle = s.road.has(Math.floor(m.x / T) + ',' + Math.floor(m.y / T)) ? g.color('hazard') : S.fg; c.lineWidth = 2; c.strokeRect(x - T / 2 + 2, y - T / 2 + 2, T - 4, T - 4); c.beginPath(); c.arc(x, y, q.kinds[s.sel].range * T, 0, 7); c.stroke(); }
  },
  hud(g) { return [['Gold', g.st.gold], ['Lives', g.st.lives], ['Wave', g.st.wave]]; },
  objects(g) {
    const c = g.cfg, s = g.st, T = c.T, u = (b, text) => ({ cls: 'ui_button', x: b.x + b.w / 2, y: b.y + b.h / 2, w: b.w, h: b.h, text }), e = s.path[s.path.length - 1];
    return [...s.tw.map(t => ({ cls: 'player', name: 'tower', x: t.x, y: t.y, w: T * 0.84, h: T * 0.84 })), ...s.en.map(n => ({ cls: 'enemy', x: n.x, y: n.y, w: T * 0.5 * n.z, h: T * 0.5 * n.z, vx: n.vx, vy: n.vy })), ...s.sh.map(b => ({ cls: 'projectile', x: b.x, y: b.y, w: 9, h: 9, vx: b.vx, vy: b.vy })), { cls: 'goal', name: 'base', x: e[0], y: e[1], w: T, h: T }, ...s.shop.map((b, i) => u(b, `${c.kinds[i].name} $${c.kinds[i].cost}`)), ...(c.manual ? [u(s.next, 'Next wave')] : [])];
  },
  oracle(g) {
    const c = g.cfg, s = g.st, T = c.T, mid = b => [b.x + b.w / 2, b.y + b.h / 2];
    let best = null;
    const cover = (x, y, k) => { let n = 0; for (const p of s.path) if (Math.hypot(p[0] - x, p[1] - y) < k.range * T) n++; return n; };
    c.kinds.forEach((k, i) => { if (s.tw.length < 4 && s.gold < k.cost) return; for (let x = 0; x < c.cols; x++) for (let y = 0; y < c.rows; y++) { if (s.road.has(x + ',' + y) || s.tw.some(t => t.cx === x && t.cy === y)) continue; const v = cover((x + 0.5) * T, (y + 0.5) * T, k) * k.dmg / k.rate / k.cost; if (v > 0 && (!best || v > best.v)) best = { v, i, x, y, cost: k.cost }; } });
    if (c.upgrade && s.tw.length > 3) for (const t of s.tw) { const k = c.kinds[t.k], cost = this.up(g, t), v = cover(t.x, t.y, k) * k.dmg * 0.7 / k.rate / cost; if (t.lv < 4 && (!best || v > best.v)) best = { v, t, cost }; }
    if (best && s.gold >= best.cost) {
      if (best.t) { if (s.sel >= 0) return { at: mid(s.shop[s.sel]), click: true }; return { at: [best.t.x, best.t.y], click: true }; }
      if (s.sel !== best.i) return { at: mid(s.shop[best.i]), click: true };
      return { at: [(best.x + 0.5) * T, (best.y + 0.5) * T], click: true };
    }
    if (c.manual && !s.queue && !s.en.length && s.tw.length) return { at: mid(s.next), click: true };
    return {};
  },
});
