/* platformer: run and jump through generated side-scrolling levels to the goal. */
PA.family('platformer', {
  genre: 'Platformer', titles: ['Ledge Runner', 'Tiny Hops', 'Cliff Courier', 'Jumpwell', 'Pocket Peaks', 'Over the Gap'],
  config(r) {
    const jump = r.pick([['Space'], ['ArrowUp'], ['Space', 'ArrowUp'], ['w', 'Space'], ['z'], ['x']]), T = 40;
    return {
      W: T * r.int(18, 23), H: T * r.int(11, 13), T, keys: { jump }, speed: r.int(200, 270), grav: r.int(1700, 2300), rise: r.range(2.7, 3.3) * T,
      lives: r.int(2, 4), len: r.int(36, 52), coin: r.pick([1, 5, 10]), bonus: r.pick([50, 100]), foes: r.chance(0.7), stomp: r.chance(0.5), spikes: r.chance(0.8), plats: r.chance(0.8),
      time: r.chance(0.3) ? 90 : 0, labels: ['Score', 'SCORE', 'Points', 'Score'],
    };
  },
  brief(g) {
    const c = g.cfg, bad = [c.spikes && `${g.skin.roles.hazard.name} spikes`, c.foes && (g.describe('enemy') + (c.stomp ? ' (jumping on top of them destroys them)' : ''))].filter(Boolean);
    return {
      description: `Run and jump to the ${g.skin.roles.goal.name} flag at the right end of each level. Falling into a gap${bad.length ? ` or touching ${bad.join(' or ')}` : ''} costs one of ${c.lives} lives.${c.time ? ` Each level must be finished within ${c.time} seconds.` : ''} Score is ${c.bonus} per level completed plus ${c.coin} per ${g.skin.roles.pickup.name} coin.`,
      controls: `Use ${g.moveText('x')} to run and ${c.keys.jump.map(PA.keyName).join(' or ')} to jump.`,
    };
  },
  init(g) { g.st.lives = g.cfg.lives; g.st.level = 1; this.build(g); },
  build(g) {
    const c = g.cfg, s = g.st, r = g.r, T = c.T, rows = c.H / T, L = c.len + Math.min(20, s.level * 3), h = [];
    s.solid = new Set(); s.spikes = []; s.coins = []; s.foes = []; let y = 3, x = 0;
    const flat = n => { for (let i = 0; i < n; i++) h[x++] = y; };
    flat(6);
    while (x < L - 7) {
      const k = r.f(), d = Math.min(1, s.level * 0.15);
      if (k < 0.3) { const w = r.int(2, r.chance(d) ? 3 : 2); for (let i = 0; i < w; i++) h[x++] = 0; flat(r.int(3, 5)); }
      else if (k < 0.55) { y = PA.clamp(y + r.pick([-2, -1, 1, 1, 2]), 1, 5); flat(r.int(3, 5)); }
      else if (k < 0.72 && c.spikes) { flat(3); for (let i = r.int(1, 2); i > 0; i--) { s.spikes.push({ x: x * T + T / 2, y: (rows - y) * T - 9, w: T * 0.8, h: 18 }); flat(1); } flat(3); }
      else if (k < 0.88 && c.foes) { const a = x + 1; flat(r.int(6, 8)); s.foes.push({ x: (a + 3) * T, y: (rows - y) * T - 15, w: 30, h: 30, a: a * T, b: (x - 1) * T, vx: r.pick([-1, 1]) * r.int(45, 80 + s.level * 5) }); }
      else { const a = x; flat(6); if (c.plats) { const py = y + 3; if (py < rows - 2) for (let i = 1; i < 5; i++) { s.solid.add((a + i) + ',' + (rows - py)); if (i % 2) s.coins.push({ x: (a + i + 0.5) * T, y: (rows - py - 0.5) * T, w: 20, h: 20 }); } } }
      if (r.chance(0.7)) s.coins.push({ x: (x - 1.5) * T, y: (rows - y - r.pick([0.5, 0.5, 1.8])) * T, w: 20, h: 20 });
    }
    flat(9); s.cols = x;
    for (let i = 0; i < x; i++) for (let j = 1; j <= h[i]; j++) s.solid.add(i + ',' + (rows - j));
    s.goal = { x: (x - 4) * T, y: (rows - y) * T - 40, w: 34, h: 80 }; s.h = h; s.rows = rows;
    this.spawn(g); s.lt = 0;
  },
  spawn(g) { const c = g.cfg, s = g.st; s.p = { x: 2 * c.T, y: (s.rows - 3) * c.T - 17, w: 28, h: 34, vx: 0, vy: 0, ground: false, inv: 1 }; this.camera(g); },
  camera(g) { const c = g.cfg, s = g.st; g.cam.x = PA.clamp(s.p.x - c.W * 0.4, 0, s.cols * c.T - c.W); },
  at(g, x, y) { const T = g.cfg.T, i = Math.floor(x / T); return i < 0 || i >= g.st.cols || g.st.solid.has(i + ',' + Math.floor(y / T)); },
  /** One physics substep of body b. Used by the game and by the scripted player's look-ahead. */
  move(g, b, dir, jump, dt) {
    const c = g.cfg, T = c.T;
    b.vx = dir * c.speed;
    if (jump && b.ground) { b.vy = -Math.sqrt(2 * c.grav * c.rise); b.ground = false; }
    b.vy = Math.min(b.vy + c.grav * dt, 900);
    let nx = b.x + b.vx * dt; const hw = b.w / 2, hh = b.h / 2;
    if (dir) { const e = nx + dir * hw; if (this.at(g, e, b.y - hh + 2) || this.at(g, e, b.y) || this.at(g, e, b.y + hh - 2)) nx = dir > 0 ? Math.floor(e / T) * T - hw - 0.01 : (Math.floor(e / T) + 1) * T + hw + 0.01; }
    b.x = nx;
    let ny = b.y + b.vy * dt; b.ground = false;
    if (b.vy > 0) { const e = ny + hh; if (this.at(g, b.x - hw + 2, e) || this.at(g, b.x + hw - 2, e)) { ny = Math.floor(e / T) * T - hh - 0.01; b.vy = 0; b.ground = true; } }
    else { const e = ny - hh; if (e > 0 && (this.at(g, b.x - hw + 2, e) || this.at(g, b.x + hw - 2, e))) { ny = (Math.floor(e / T) + 1) * T + hh + 0.01; b.vy = 0; } }
    b.y = ny;
  },
  foe(f, dt) { f.x += f.vx * dt; if (f.x < f.a + 15) f.vx = Math.abs(f.vx); if (f.x > f.b - 15) f.vx = -Math.abs(f.vx); },
  update(g, dt) {
    const c = g.cfg, s = g.st, p = s.p; s.lt += dt; p.inv = Math.max(0, p.inv - dt);
    this.move(g, p, (g.held('right') ? 1 : 0) - (g.held('left') ? 1 : 0), g.held('jump'), dt);
    let dead = p.y > c.H + 40;
    for (let i = s.foes.length - 1; i >= 0; i--) {
      const f = s.foes[i]; this.foe(f, dt);
      if (PA.hit(p, f, 0.85)) { if (c.stomp && p.vy > 60 && p.y < f.y - 8) { s.foes.splice(i, 1); p.vy = -420; g.burst(f.x, f.y, 'enemy', 14); } else if (!p.inv) dead = true; }
    }
    for (const k of s.spikes) if (PA.hit(p, k, 0.8)) dead = true;
    for (let i = s.coins.length - 1; i >= 0; i--) if (PA.hit(p, s.coins[i])) { const q = s.coins.splice(i, 1)[0]; g.add(c.coin, q.x, q.y); g.burst(q.x, q.y, 'pickup', 6); }
    if (c.time && s.lt > c.time) { dead = true; s.lt = 0; }
    if (dead) { s.lives--; g.burst(p.x, Math.min(p.y, c.H - 10), 'player', 16); if (s.lives <= 0) return g.end(); this.spawn(g); return; }
    if (PA.hit(p, s.goal)) { g.add(c.bonus, p.x, p.y - 20); s.level++; this.build(g); }
    this.camera(g);
  },
  draw(g, c) {
    const s = g.st, q = g.cfg, T = q.T, a = Math.floor(g.cam.x / T);
    for (let i = a; i <= a + q.W / T + 1; i++) for (let j = 0; j < s.rows; j++) if (s.solid.has(i + ',' + j)) { const top = !s.solid.has(i + ',' + (j - 1)); g.block(c, i * T, j * T, T + 0.5, T + 0.5, top ? g.skin.wallHi : g.skin.wall); }
    c.fillStyle = g.color('hazard'); for (const k of s.spikes) { const n = 3, w = k.w / n; for (let i = 0; i < n; i++) { c.beginPath(); c.moveTo(k.x - k.w / 2 + i * w, k.y + k.h / 2); c.lineTo(k.x - k.w / 2 + (i + 0.5) * w, k.y - k.h / 2 - 4); c.lineTo(k.x - k.w / 2 + (i + 1) * w, k.y + k.h / 2); c.fill(); } }
    c.fillStyle = g.color('pickup'); for (const k of s.coins) { c.beginPath(); c.arc(k.x, k.y, 9, 0, 7); c.fill(); c.fillStyle = 'rgba(0,0,0,.25)'; c.fillRect(k.x - 1.5, k.y - 5, 3, 10); c.fillStyle = g.color('pickup'); }
    const f = s.goal; c.fillStyle = g.skin.fg; c.fillRect(f.x - 14, f.y - 40, 5, 80); c.fillStyle = g.color('goal'); c.beginPath(); c.moveTo(f.x - 9, f.y - 40); c.lineTo(f.x + 24, f.y - 26); c.lineTo(f.x - 9, f.y - 12); c.fill();
    for (const e of s.foes) g.spr(c, 'enemy', e.x, e.y, e.w, e.h);
    g.spr(c, 'player', s.p.x, s.p.y, s.p.w, s.p.h, { flash: s.p.inv > 0 && g.state === 'playing' });
  },
  hud(g) { const h = [['Lives', g.st.lives], ['Level', g.st.level]]; if (g.cfg.time) h.push(['Time', Math.ceil(g.cfg.time - g.st.lt)]); return h; },
  objects(g) {
    const s = g.st, T = g.cfg.T, o = [Object.assign({ cls: 'player' }, s.p), { cls: 'goal', ...s.goal }];
    for (const e of s.foes) o.push({ cls: 'enemy', x: e.x, y: e.y, w: e.w, h: e.h, vx: e.vx });
    for (const e of s.spikes) o.push({ cls: 'hazard', ...e }); for (const e of s.coins) o.push({ cls: 'pickup', name: 'coin', ...e });
    for (let j = 0; j < s.rows; j++) for (let i = 0; i < s.cols; i++) {       // tops of the ground, merged into runs
      const top = k => s.solid.has(k + ',' + j) && !s.solid.has(k + ',' + (j - 1));
      if (!top(i)) continue; let e = i; while (e < s.cols && top(e)) e++;
      o.push({ cls: 'platform', x: (i + e) / 2 * T, y: (j + 0.5) * T, w: (e - i) * T, h: T }); i = e;
    }
    return o;
  },
  oracle(g) {
    const s = g.st, c = g.cfg, dt = PA.STEP;
    // [direction for 0.2 s, substep of the jump or -1, direction afterwards]; each is followed until it lands
    const plans = [[1, -1, 0], [1, -1, 1], [1, 0, 1], [1, 0, 0], [1, 12, 1], [0, -1, 0], [0, 0, 1], [0, 0, 0], [0, -1, 1], [-1, -1, 0], [-1, 0, -1]];
    let best = plans[5], bv = -1e9;
    plans.forEach(([d, j, d2], n) => {
      const b = { ...s.p }, foes = s.foes.map(f => ({ ...f })), got = new Set(); let v = 0, i = 0;
      for (; i < 90; i++) {
        this.move(g, b, i < 12 ? d : d2, j >= 0 && i >= j && i < j + 12, dt);
        foes.forEach(f => this.foe(f, dt));
        if (foes.some(f => PA.hit(b, f, 1.1) && !(c.stomp && b.vy > 60 && b.y < f.y - 8)) || s.spikes.some(k => PA.hit(b, k, 0.84)) || b.y > c.H + 20) { v = -3000 + i * 20; break; }
        s.coins.forEach((k, q) => { if (!got.has(q) && PA.hit(b, k)) { got.add(q); v += 60; } });
        if (PA.hit(b, s.goal)) { v += 600; break; }
        if (b.ground && i >= Math.max(11, j + 3)) break;
      }
      v += (b.x - s.p.x) / (i + 1) * 12 - n * 0.5;
      if (v > bv) { bv = v; best = [d, j]; }
    });
    if (best[0] || best[1] >= 0) g.memo.moved = g.t;                 // standing for a second: step back for a run-up
    else if (g.t - (g.memo.moved || 0) > 1 && s.p.ground && this.at(g, s.p.x - 60, s.p.y + 30) && !s.spikes.some(k => Math.abs(k.x - s.p.x + 50) < 50)) { g.memo.moved = g.t; return { hold: ['left'] }; }
    const hold = []; if (best[0] > 0) hold.push('right'); if (best[0] < 0) hold.push('left'); if (best[1] === 0) hold.push('jump');
    return { hold };
  },
});
