/* dodge: collect pickups in an arena (sometimes larger than the screen) while avoiding moving enemies. */
PA.family('dodge', {
  genre: 'Action', titles: ['Gem Rush', 'Crumb Chase', 'Dodge Yard', 'Spark Collector', 'Hopper Field', 'Busy Garden'],
  config(r) {
    const scroll = r.chance(0.35), W = r.int(34, 48) * 20, H = r.int(24, 31) * 20;
    return {
      W, H, scroll, ww: scroll ? Math.round(W * 1.7) : W, wh: scroll ? Math.round(H * 1.6) : H,
      size: r.int(24, 34), speed: r.int(200, 310), kinds: r.pick([['bounce'], ['chase'], ['cross'], ['bounce', 'chase'], ['bounce', 'cross']]),
      n0: r.int(2, 4), espeed: r.int(85, 150), esize: r.int(24, 38), every: r.int(9, 16), cap: r.int(8, 11),
      items: r.int(3, 6), value: r.pick([1, 1, 5, 10]), lives: r.int(1, 3), time: r.chance(0.3) ? r.pick([60, 90, 120]) : 0,
      labels: ['Score', 'Score', 'Points', 'Gems', 'SCORE'],
    };
  },
  brief(g) {
    const c = g.cfg, many = c.value > 1 ? `${c.value} points each` : 'one point each';
    return {
      description: `Collect ${g.describe('pickup')} (${many}) while dodging the ${g.describe('enemy')} that ${c.kinds.includes('chase') ? 'hunt you' : 'move around'}; more of them appear over time. ${c.lives > 1 ? `You have ${c.lives} lives.` : 'One touch ends the run.'}${c.time ? ` Each run lasts at most ${c.time} seconds.` : ''} Score is the points collected in the current run.`,
      controls: `Use ${g.moveText()} to move (hold to keep moving).${c.scroll ? ' The view scrolls with you: the arena is larger than the screen.' : ''}`,
    };
  },
  init(g) {
    const c = g.cfg, s = g.st;
    s.p = { x: c.ww / 2, y: c.wh / 2, w: c.size, h: c.size, vx: 0, vy: 0, inv: 1 }; s.lives = c.lives; s.en = []; s.it = []; s.next = c.every;
    for (let i = 0; i < c.n0; i++) this.spawn(g);
    for (let i = 0; i < c.items; i++) this.item(g);
    this.camera(g);
  },
  spawn(g) {
    const c = g.cfg, s = g.st, r = g.r, kind = r.pick(c.kinds), v = c.espeed * r.range(0.8, 1.2), a = r.range(0, 6.283);
    let x, y;
    for (let k = 0; k < 30; k++) { x = r.range(30, c.ww - 30); y = r.range(30, c.wh - 30); if (Math.hypot(x - s.p.x, y - s.p.y) > 240) break; }
    const e = { kind, x, y, w: c.esize, h: c.esize, v, vx: Math.cos(a) * v, vy: Math.sin(a) * v };
    if (kind === 'cross') { const hor = r.chance(0.5), q = r.pick([-1, 1]); e.vx = hor ? q * v * 1.2 : 0; e.vy = hor ? 0 : q * v * 1.2; if (hor) e.x = q > 0 ? 0 : c.ww; else e.y = q > 0 ? 0 : c.wh; }
    if (kind === 'chase') e.v = Math.min(v * 0.75, c.speed * 0.55);
    s.en.push(e);
  },
  item(g) {
    const c = g.cfg, r = g.r; let x, y;
    for (let k = 0; k < 20; k++) { x = r.range(40, c.ww - 40); y = r.range(50, c.wh - 50); if (Math.hypot(x - g.st.p.x, y - g.st.p.y) > 90) break; }
    g.st.it.push({ x, y, w: 22, h: 22 });
  },
  camera(g) { const c = g.cfg, p = g.st.p; g.cam.x = PA.clamp(p.x - c.W / 2, 0, c.ww - c.W); g.cam.y = PA.clamp(p.y - c.H / 2, 0, c.wh - c.H); },
  update(g, dt) {
    const c = g.cfg, s = g.st, p = s.p;
    let dx = (g.held('right') ? 1 : 0) - (g.held('left') ? 1 : 0), dy = (g.held('down') ? 1 : 0) - (g.held('up') ? 1 : 0); const n = Math.hypot(dx, dy) || 1;
    p.vx = dx / n * c.speed; p.vy = dy / n * c.speed;
    p.x = PA.clamp(p.x + p.vx * dt, p.w / 2, c.ww - p.w / 2); p.y = PA.clamp(p.y + p.vy * dt, p.h / 2, c.wh - p.h / 2);
    p.inv = Math.max(0, p.inv - dt);
    if (g.t > s.next && s.en.length < c.cap) { s.next += c.every; this.spawn(g); }
    for (const e of s.en) {
      if (e.kind === 'chase') {
        const d = Math.hypot(p.x - e.x, p.y - e.y) || 1, k = 1.6 * dt;
        e.vx += ((p.x - e.x) / d * e.v - e.vx) * k; e.vy += ((p.y - e.y) / d * e.v - e.vy) * k;
        for (const o of s.en) if (o !== e) { const q = Math.hypot(e.x - o.x, e.y - o.y) || 1; if (q < e.w * 1.2) { e.x += (e.x - o.x) / q * 40 * dt; e.y += (e.y - o.y) / q * 40 * dt; } }
      }
      e.x += e.vx * dt; e.y += e.vy * dt;
      if (e.kind === 'cross') { if (e.x < -30) e.x = c.ww + 30; if (e.x > c.ww + 30) e.x = -30; if (e.y < -30) e.y = c.wh + 30; if (e.y > c.wh + 30) e.y = -30; }
      else { if (e.x < e.w / 2 || e.x > c.ww - e.w / 2) { e.vx = Math.abs(e.vx) * (e.x < c.ww / 2 ? 1 : -1); } if (e.y < e.h / 2 || e.y > c.wh - e.h / 2) { e.vy = Math.abs(e.vy) * (e.y < c.wh / 2 ? 1 : -1); } }
      if (!p.inv && Math.hypot(e.x - p.x, e.y - p.y) < (e.w + p.w) * 0.43) {
        s.lives--; p.inv = 1.6; g.burst(p.x, p.y, 'player', 18);
        if (s.lives <= 0) return g.end();
      }
    }
    for (let i = s.it.length - 1; i >= 0; i--) if (PA.hit(p, s.it[i])) { const q = s.it.splice(i, 1)[0]; g.add(c.value, q.x, q.y); g.burst(q.x, q.y, 'pickup'); this.item(g); }
    if (c.time && g.t >= c.time) return g.end(true);
    this.camera(g);
  },
  draw(g, c) {
    const s = g.st, q = g.cfg;
    if (q.scroll) { c.strokeStyle = g.skin.wall; c.lineWidth = 6; c.strokeRect(3, 3, q.ww - 6, q.wh - 6); }
    for (const i of s.it) g.spr(c, 'pickup', i.x, i.y, i.w, i.h);
    for (const e of s.en) g.spr(c, 'enemy', e.x, e.y, e.w, e.h);
    g.spr(c, 'player', s.p.x, s.p.y, s.p.w, s.p.h, { flash: s.p.inv > 0 && g.state === 'playing' });
  },
  hud(g) { const h = []; if (g.cfg.lives > 1) h.push(['Lives', g.st.lives]); if (g.cfg.time) h.push(['Time', Math.max(0, Math.ceil(g.cfg.time - g.t))]); return h; },
  objects(g) { const s = g.st, m = (a, cls) => a.map(o => ({ cls, x: o.x, y: o.y, w: o.w, h: o.h, vx: o.vx, vy: o.vy })); return [...m([s.p], 'player'), ...m(s.en, 'enemy'), ...m(s.it, 'pickup')]; },
  oracle(g) {
    const c = g.cfg, s = g.st, p = s.p; let best = null, bd = 1e9;
    for (const i of s.it) { let d = Math.hypot(i.x - p.x, i.y - p.y); for (const e of s.en) if (Math.hypot(e.x + e.vx * 0.5 - i.x, e.y + e.vy * 0.5 - i.y) < 80) d += 260; if (d < bd) { bd = d; best = i; } }
    return { hold: PA.steer(p, c.speed, p.w / 2, s.en.map(e => ({ x: e.x, y: e.y, vx: e.vx, vy: e.vy, r: e.w / 2 })), best && [best.x, best.y], [0, 0, c.ww, c.wh], { margin: 34, centre: 0.05 }) };
  },
});
