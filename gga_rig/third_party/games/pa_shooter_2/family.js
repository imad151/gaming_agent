/* shooter: top-down arena, move with the keys, aim and fire with the mouse. */
PA.family('shooter', {
  genre: 'Shooter', titles: ['Last Stand', 'Turret Heart', 'Swarmbreaker', 'Hold the Square', 'Night Patrol', 'Bug Hunt'],
  config(r) {
    return {
      W: r.int(40, 48) * 20, H: r.int(27, 31) * 20, size: r.int(28, 36), speed: r.int(170, 260), hp: r.int(3, 6), rate: r.range(0.14, 0.26), bspeed: r.int(480, 700),
      auto: r.chance(0.75), ehp: r.int(1, 2), espeed: r.int(60, 100), esize: r.int(26, 36), every: r.range(0.9, 1.4), shooters: r.chance(0.45), value: r.pick([1, 10, 25, 100]),
      ammo: r.chance(0.3), heal: r.chance(0.5), labels: ['Score', 'Kills', 'Score', 'SCORE', 'Bounty'],
    };
  },
  brief(g) {
    const c = g.cfg;
    return {
      description: `Hold off the ${g.describe('enemy')} that close in from the edges${c.shooters ? '; some of them shoot back' : ''}. A touch${c.shooters ? ' or a bullet' : ''} costs 1 of ${c.hp} health points; at 0 the run ends.${c.heal ? ` The ${g.describe('pickup')} dropped by some enemies restore 1 health.` : ''} Score is ${c.value} per enemy destroyed.`,
      controls: `Use ${g.moveText()} to move, move the mouse to aim, and ${c.auto ? 'hold the left mouse button to fire continuously' : 'click the left mouse button to fire (one shot per click)'}.`,
    };
  },
  init(g) { const c = g.cfg; g.st = { p: { x: c.W / 2, y: c.H / 2, w: c.size, h: c.size, vx: 0, vy: 0, inv: 1, a: 0 }, hp: c.hp, en: [], sh: [], bad: [], it: [], cool: 0, next: 1, n: 0 }; },
  spawn(g) {
    const c = g.cfg, r = g.r, s = g.st, side = r.int(0, 3), k = Math.min(1.7, 1 + g.t / 150), big = r.chance(Math.min(0.25, g.t / 300)), z = big ? 1.45 : 1;
    const x = side === 0 ? -20 : side === 1 ? c.W + 20 : r.range(0, c.W), y = side === 2 ? -20 : side === 3 ? c.H + 20 : r.range(0, c.H);
    s.en.push({ x, y, w: c.esize * z, h: c.esize * z, hp: big ? c.ehp + 3 : c.ehp, v: c.espeed * k * r.range(0.8, 1.2) / z, vx: 0, vy: 0, gun: c.shooters && r.chance(0.35), cool: r.range(1.5, 3) }); s.n++;
  },
  update(g, dt) {
    const c = g.cfg, s = g.st, p = s.p, m = g.mouse;
    const dx = (g.held('right') ? 1 : 0) - (g.held('left') ? 1 : 0), dy = (g.held('down') ? 1 : 0) - (g.held('up') ? 1 : 0), n = Math.hypot(dx, dy) || 1;
    p.vx = dx / n * c.speed; p.vy = dy / n * c.speed;
    p.x = PA.clamp(p.x + p.vx * dt, p.w / 2, c.W - p.w / 2); p.y = PA.clamp(p.y + p.vy * dt, p.h / 2, c.H - p.h / 2); p.inv = Math.max(0, p.inv - dt);
    if (g.in.moved) p.a = Math.atan2(m.y - p.y, m.x - p.x);
    s.cool -= dt;
    if (s.cool <= 0 && (c.auto ? g.mdown() || g.clicks('left').length : g.clicks('left').length)) { s.cool = c.rate; s.sh.push({ x: p.x + Math.cos(p.a) * p.w * 0.7, y: p.y + Math.sin(p.a) * p.w * 0.7, w: 8, h: 8, vx: Math.cos(p.a) * c.bspeed, vy: Math.sin(p.a) * c.bspeed }); }
    s.next -= dt; if (s.next <= 0) { s.next = Math.max(0.28, c.every * (1 - g.t / 200)); if (s.en.length < 45) this.spawn(g); }
    const hurt = () => { if (p.inv) return; s.hp--; p.inv = 1; g.burst(p.x, p.y, 'player', 14); if (s.hp <= 0) g.end(); };
    for (const e of s.en) {
      const d = Math.hypot(p.x - e.x, p.y - e.y) || 1, stop = e.gun && d < 230;
      e.vx = stop ? 0 : (p.x - e.x) / d * e.v; e.vy = stop ? 0 : (p.y - e.y) / d * e.v;
      for (const o of s.en) if (o !== e) { const q = Math.hypot(e.x - o.x, e.y - o.y) || 1; if (q < e.w) { e.x += (e.x - o.x) / q * 30 * dt; e.y += (e.y - o.y) / q * 30 * dt; } }
      e.x += e.vx * dt; e.y += e.vy * dt;
      if (e.gun && (e.cool -= dt) <= 0 && d < 420) { e.cool = 2.4; s.bad.push({ x: e.x, y: e.y, w: 11, h: 11, vx: (p.x - e.x) / d * 190, vy: (p.y - e.y) / d * 190 }); }
      if (d < (e.w + p.w) * 0.43) hurt();
    }
    for (const b of s.sh) {
      b.x += b.vx * dt; b.y += b.vy * dt;
      for (const e of s.en) if (e.hp > 0 && Math.hypot(e.x - b.x, e.y - b.y) < e.w * 0.55 + 4) { b.dead = true; if (--e.hp <= 0) { g.add(c.value, e.x, e.y); g.burst(e.x, e.y, 'enemy', 12); if (c.heal && g.r.chance(0.06)) s.it.push({ x: PA.clamp(e.x, 20, c.W - 20), y: PA.clamp(e.y, 20, c.H - 20), w: 22, h: 22, t: 10 }); } break; }
    }
    for (const b of s.bad) { b.x += b.vx * dt; b.y += b.vy * dt; if (Math.hypot(b.x - p.x, b.y - p.y) < p.w * 0.45 + 4) { b.dead = true; hurt(); } }
    for (const i of s.it) { i.t -= dt; if (PA.hit(p, i)) { i.t = 0; s.hp = Math.min(c.hp, s.hp + 1); g.burst(i.x, i.y, 'pickup'); } }
    const inside = b => !b.dead && b.x > -10 && b.y > -10 && b.x < c.W + 10 && b.y < c.H + 10;
    s.sh = s.sh.filter(inside); s.bad = s.bad.filter(inside); s.en = s.en.filter(e => e.hp > 0); s.it = s.it.filter(i => i.t > 0);
  },
  draw(g, c) {
    const s = g.st, p = s.p, m = g.mouse;
    for (const i of s.it) g.spr(c, 'pickup', i.x, i.y, i.w, i.h, { flash: i.t < 2 });
    for (const e of s.en) g.spr(c, 'enemy', e.x, e.y, e.w, e.h);
    c.fillStyle = g.color('projectile'); for (const b of s.sh) { c.beginPath(); c.arc(b.x, b.y, 4.5, 0, 7); c.fill(); }
    c.fillStyle = g.color('hazard'); for (const b of s.bad) { c.beginPath(); c.arc(b.x, b.y, 6, 0, 7); c.fill(); }
    c.save(); c.translate(p.x, p.y); c.rotate(p.a); c.fillStyle = g.skin.wallHi; c.fillRect(p.w * 0.2, -4, p.w * 0.65, 8); c.restore();
    g.spr(c, 'player', p.x, p.y, p.w, p.h, { flash: p.inv > 0 && g.state === 'playing' });
    if (g.in.moved) { c.strokeStyle = g.skin.fg; c.lineWidth = 2; c.beginPath(); c.arc(m.x, m.y, 9, 0, 7); c.moveTo(m.x - 14, m.y); c.lineTo(m.x + 14, m.y); c.moveTo(m.x, m.y - 14); c.lineTo(m.x, m.y + 14); c.stroke(); }
  },
  hud(g) { return [['Health', `${g.st.hp}/${g.cfg.hp}`]]; },
  objects(g) { const s = g.st, m = (a, cls, name) => a.map(o => ({ cls, name, x: o.x, y: o.y, w: o.w, h: o.h, vx: o.vx, vy: o.vy })); return [...m([s.p], 'player'), ...m(s.en, 'enemy'), ...m(s.sh, 'projectile', 'own'), ...m(s.bad, 'projectile', 'enemy'), ...m(s.it, 'pickup')]; },
  oracle(g) {
    const c = g.cfg, s = g.st, p = s.p; let e = null, bd = 1e9;
    for (const q of s.en) { const d = Math.hypot(q.x - p.x, q.y - p.y) - (q.gun ? 60 : 0) + (q.x < 0 || q.y < 0 || q.x > c.W || q.y > c.H ? 300 : 0); if (d < bd) { bd = d; e = q; } }
    const th = s.en.map(q => ({ x: q.x, y: q.y, vx: q.vx, vy: q.vy, r: q.w / 2 })).concat(s.bad.map(b => ({ x: b.x, y: b.y, vx: b.vx, vy: b.vy, r: 6 })));
    const it = s.hp < c.hp && s.it[0];
    const out = { hold: PA.steer(p, c.speed, p.w / 2, th, it ? [it.x, it.y] : null, [0, 0, c.W, c.H], { margin: 110, centre: 0.5 }) };
    if (e) { const t = Math.hypot(e.x - p.x, e.y - p.y) / c.bspeed + 0.05; out.at = [PA.clamp(e.x + e.vx * t, 1, c.W - 1), PA.clamp(e.y + e.vy * t, 1, c.H - 1)]; if (c.auto) out.down = true; else out.click = true; }
    return out;
  },
});
