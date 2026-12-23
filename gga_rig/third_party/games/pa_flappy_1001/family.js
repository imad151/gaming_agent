/* flappy: one-button flight through gaps; three physics: flap, hold-to-thrust, gravity flip. */
PA.family('flappy', {
  genre: 'Arcade', schemes: ['arrows'], titles: ['Paper Glider', 'Mind the Gap', 'Canary Run', 'Up and Down', 'Tunnel Moth', 'Feather Light'],
  config(r) {
    const mode = r.pick(['flap', 'flap', 'thrust', 'flip']), key = r.pick(['Space', 'Space', 'ArrowUp', 'click', 'click', 'w']);
    return {
      mode, key, W: r.int(30, 46) * 20, H: r.int(24, 30) * 20, keys: key === 'click' ? {} : { act: [key] }, g: mode === 'flap' ? r.int(750, 950) : mode === 'thrust' ? r.int(480, 640) : r.int(700, 950), imp: r.int(265, 310),
      gap: r.int(165, 205), space: r.int(290, 370), v: r.int(140, 185), pw: r.int(50, 84), size: r.int(26, 34), value: r.pick([1, 1, 10]), stars: r.chance(0.4), move: r.chance(0.25), labels: ['Score', 'Gates', 'Score', 'Distance'].slice(0, 3),
    };
  },
  brief(g) {
    const c = g.cfg, k = c.key === 'click' ? 'Click the left mouse button' : `Press ${PA.keyName(c.key)}`, h = c.key === 'click' ? 'Hold the left mouse button' : `Hold ${PA.keyName(c.key)}`;
    return {
      description: `Fly through the gaps between the walls that scroll towards you${c.move ? '; some gaps slide up and down' : ''}. Touching a wall, the floor or the ceiling ends the run. Score is ${c.value} per wall passed${c.stars ? ` plus ${c.value} per ${g.describe('pickup', false)} collected` : ''}.`,
      controls: c.mode === 'flap' ? `${k} to flap upwards; gravity pulls you down between flaps.` : c.mode === 'thrust' ? `${h} to rise and release to sink.` : `${k} to flip gravity: you fall towards the ceiling, then towards the floor.`,
    };
  },
  init(g) { const c = g.cfg; g.st = { p: { x: c.W * 0.24, y: c.H / 2, vy: 0, dir: 1, w: c.size, h: c.size }, walls: [], next: c.W * 0.25, hover: 1.2, scroll: 0 }; this.pipe(g, c.W * 0.95); },
  pipe(g, x) { const c = g.cfg, s = g.st, m = c.gap / 2 + 34, last = s.last || c.H / 2; const y = s.last = PA.clamp(last + g.r.range(-1, 1) * 150, m, c.H - m); const w = { x, y, amp: c.move && g.r.chance(0.5) ? g.r.range(15, 32) : 0, ph: g.r.range(0, 6), star: c.stars && g.r.chance(0.6) }; s.walls.push(w); },
  gapY(g, w, t) { return w.y + (w.amp ? Math.sin(w.ph + t * 1.5) * w.amp : 0); },
  /** One substep of flight: on is the button held, edge the press itself. */
  fly(c, p, on, edge, dt) {
    if (c.mode === 'flap') { if (edge) p.vy = -c.imp; p.vy = Math.min(p.vy + c.g * dt, 420); }
    else if (c.mode === 'thrust') p.vy = PA.clamp(p.vy + (on ? -c.g : c.g) * dt, -230, 230);
    else { if (edge) p.dir = -p.dir; p.vy = PA.clamp(p.vy + p.dir * c.g * dt, -230, 230); }
    p.y += p.vy * dt;
  },
  dead(g, p, t, dx) { const c = g.cfg; if (p.y < p.h * 0.45 || p.y > c.H - p.h * 0.45) return true; for (const w of g.st.walls) if (Math.abs(w.x - dx - p.x) < (c.pw + p.w * 0.84) / 2 && Math.abs(this.gapY(g, w, t) - p.y) > (c.gap - p.h * 0.84) / 2) return true; return false; },
  on(g) { return g.cfg.key === 'click' ? g.mdown() : g.held('act'); },
  update(g, dt) {
    const c = g.cfg, s = g.st, p = s.p, edge = c.key === 'click' ? g.clicks('left').length > 0 : g.pressed('act');
    if (s.hover > 0) { s.hover = edge ? 0 : s.hover - dt; if (!edge) { p.y = c.H / 2 + Math.sin(s.hover * 5) * 6; return; } }
    this.fly(c, p, this.on(g) || edge, edge, dt); s.scroll += c.v * dt;
    for (const w of s.walls) {
      w.x -= c.v * dt;
      if (w.star && Math.abs(w.x - p.x) < 24 && Math.abs(this.gapY(g, w, g.t) - p.y) < 30) { w.star = false; g.add(c.value, w.x, p.y); g.burst(w.x, p.y, 'pickup'); }
      if (!w.done && w.x + c.pw / 2 < p.x - p.w / 2) { w.done = true; g.add(c.value, p.x, p.y - 10); }
    }
    s.walls = s.walls.filter(w => w.x > -c.pw);
    const far = s.walls[s.walls.length - 1]; if (!far || far.x < c.W + c.pw - c.space + 60) this.pipe(g, (far ? far.x : c.W) + c.space);
    if (this.dead(g, p, g.t, 0)) { g.burst(p.x, p.y, 'player', 24); g.end(); }
  },
  draw(g, c) {
    const q = g.cfg, s = g.st, p = s.p;
    for (const w of s.walls) {
      const y = this.gapY(g, w, g.t), a = y - q.gap / 2, b = y + q.gap / 2, col = g.color('hazard');
      g.block(c, w.x - q.pw / 2, -4, q.pw, a + 4, col); g.block(c, w.x - q.pw / 2, b, q.pw, q.H - b + 4, col);
      c.fillStyle = 'rgba(0,0,0,.25)'; c.fillRect(w.x - q.pw / 2, a - 14, q.pw, 14); c.fillRect(w.x - q.pw / 2, b, q.pw, 14);
      if (w.star) g.spr(c, 'pickup', w.x, y, 24);
    }
    c.fillStyle = g.skin.wall; c.fillRect(0, q.H - 6, q.W, 6); c.fillRect(0, 0, q.W, 6); c.fillStyle = g.skin.wallHi; for (let x = -(s.scroll % 40); x < q.W; x += 40) { c.fillRect(x, q.H - 6, 20, 6); c.fillRect(x, 0, 20, 6); }
    g.spr(c, 'player', p.x, p.y, p.w, p.h, { angle: PA.clamp(p.vy / 700, -0.5, 0.6) });
  },
  objects(g) {
    const c = g.cfg, s = g.st, o = [{ cls: 'player', ...s.p }];
    for (const w of s.walls) { const y = this.gapY(g, w, g.t), a = y - c.gap / 2, b = y + c.gap / 2; o.push({ cls: 'hazard', name: 'wall', x: w.x, y: a / 2, w: c.pw, h: a, vx: -c.v }, { cls: 'hazard', name: 'wall', x: w.x, y: (b + c.H) / 2, w: c.pw, h: c.H - b, vx: -c.v }); if (w.star) o.push({ cls: 'pickup', x: w.x, y, w: 24, h: 24, vx: -c.v }); }
    return o;
  },
  oracle(g) {
    const c = g.cfg, s = g.st, out = on => !on ? {} : c.key === 'click' ? { at: [c.W / 2, c.H / 2], down: true } : { hold: ['act'] };
    if (s.hover > 0.25) return {};
    const D = c.mode === 'thrust' ? 8 : 9; let best = -1e9, act = 0, n = 0;
    const next = (x) => s.walls.find(w => w.x - x + c.pw / 2 > s.p.x - 20);
    const go = (p, held, d, first, cost) => {
      if (n++ > 2600) return;
      for (const on of [0, 1]) {
        const q = { ...p }, edge = on && !held; let ok = true, k = cost + (edge ? 3 : 0);
        for (let i = 0; i < 12; i++) { this.fly(c, q, on, edge && i === 0, PA.STEP); const t = (d * 12 + i + 1) / 60; if (this.dead(g, q, g.t + t, c.v * t)) { ok = false; break; } }
        const x = c.v * (d + 1) * 0.2, w = next(x), y = w ? this.gapY(g, w, g.t + (d + 1) * 0.2) : c.H / 2; k += Math.abs(q.y - y) * 0.12;
        const f = d === 0 ? on : first;
        if (!ok) { const v = d * 1000 - 1e5 - k; if (v > best) { best = v; act = f; } } else if (d === D - 1) { if (-k > best) { best = -k; act = f; } } else go(q, on, d + 1, f, k);
      }
    };
    go({ ...s.p }, this.on(g), 0, 0, 0);
    return out(act);
  },
});
