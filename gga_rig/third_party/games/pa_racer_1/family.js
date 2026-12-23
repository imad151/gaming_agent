/* racer: traffic avoidance on a multi-lane road, vertical or horizontal, lane steps or free steering. */
PA.family('racer', {
  genre: 'Racing', schemes: ['arrows', 'wasd', 'both'], titles: ['Lane Fever', 'Late for Work', 'Road Hopper', 'Turbo Commute', 'Highway Hush', 'Red Eye Express'],
  config(r) {
    const vert = r.chance(0.6), lanes = r.int(3, 5), lw = r.int(74, 96);
    const len = vert ? r.int(27, 32) * 20 : r.int(42, 50) * 20, across = vert ? r.int(28, 42) * 20 : r.int(24, 29) * 20;
    return {
      vert, lanes, lw: Math.min(lw, Math.floor((across - 40) / lanes)), W: vert ? across : len, H: vert ? len : across, step: r.chance(0.5), v0: r.int(230, 300), vmax: r.int(430, 540), acc: r.range(2, 4),
      lat: r.int(260, 380), lives: r.pick([1, 1, 2, 3]), fuel: r.chance(0.4), coins: r.chance(0.7), coin: r.pick([5, 10, 20]), gap: r.range(1.0, 1.35), len: r.int(56, 72), labels: ['Distance', 'Score', 'Score', 'Metres'],
    };
  },
  brief(g) {
    const c = g.cfg;
    return {
      description: `Drive ${c.vert ? 'up' : 'along'} a ${c.lanes}-lane road that keeps getting faster and avoid the ${g.skin.roles.enemy.name} traffic and ${g.skin.roles.hazard.name} barriers. ${c.lives > 1 ? `The run ends after ${c.lives} crashes` : 'One crash ends the run'}${c.fuel ? `, and also when the fuel is gone: ${g.skin.roles.goal.name} cans refill it` : ''}. Score is the distance driven${c.coins ? ` plus ${c.coin} per ${g.skin.roles.pickup.name} coin` : ''}.`,
      controls: c.step ? `Press ${g.moveText(c.vert ? 'x' : 'y')} to change lane, one lane per press.` : `Hold ${g.moveText(c.vert ? 'x' : 'y')} to steer across the road.`,
    };
  },
  // logic runs in road coordinates: a along the road (0 far, L near the player), b across it
  init(g) {
    const c = g.cfg, L = c.vert ? c.H : c.W, A = c.vert ? c.W : c.H;
    g.st = { L, b0: (A - c.lanes * c.lw) / 2, lane: Math.floor(c.lanes / 2), v: c.v0, d: 0, obs: [], next: 420, lives: c.lives, fuel: 100, inv: 1, pa: L - c.len * 0.5 - 40, free: Math.floor(c.lanes / 2) };
    g.st.b = this.lb(g, g.st.lane);
  },
  lb(g, i) { return g.st.b0 + (i + 0.5) * g.cfg.lw; },
  row(g) {
    const c = g.cfg, s = g.st, r = g.r;
    s.free = PA.clamp(s.free + r.int(-1, 1), 0, c.lanes - 1);          // a lane one step from the last free one stays open
    const others = r.shuffle([...Array(c.lanes).keys()].filter(i => i !== s.free)), n = r.int(1, Math.max(1, Math.min(c.lanes - 1, 1 + Math.floor(g.t / 20) + (r.chance(0.4) ? 1 : 0))));
    const bar = r.chance(0.3);
    for (let i = 0; i < n; i++) s.obs.push({ k: bar ? 'barrier' : 'car', lane: others[i], a: -c.len, w: c.lw * 0.62, len: bar ? 26 : c.len });
    const rest = others.slice(n).concat([s.free]);
    if (c.fuel && s.d > (s.lastFuel || 0) + 900) { s.lastFuel = s.d; s.obs.push({ k: 'fuel', lane: s.free, a: -c.len, w: 30, len: 34 }); }
    else if (c.coins && r.chance(0.65)) { const l = r.pick(rest); for (let i = 0; i < 2; i++) s.obs.push({ k: 'coin', lane: l, a: -c.len + i * 34, w: 22, len: 22 }); }
  },
  update(g, dt) {
    const c = g.cfg, s = g.st, neg = c.vert ? 'left' : 'up', pos = c.vert ? 'right' : 'down';
    s.v = Math.min(c.vmax, s.v + c.acc * dt); s.inv = Math.max(0, s.inv - dt);
    const ds = s.v * dt; s.d += ds; g.score += ds / 20;
    if (c.step) {
      if (g.pressed(neg)) s.lane = Math.max(0, s.lane - 1); if (g.pressed(pos)) s.lane = Math.min(c.lanes - 1, s.lane + 1);
      const t = this.lb(g, s.lane), q = c.lw / 0.13 * dt; s.vb = 0; if (Math.abs(t - s.b) <= q) s.b = t; else { s.vb = Math.sign(t - s.b) * c.lw / 0.13; s.b += Math.sign(t - s.b) * q; }
    } else { s.vb = ((g.held(pos) ? 1 : 0) - (g.held(neg) ? 1 : 0)) * c.lat; s.b = PA.clamp(s.b + s.vb * dt, s.b0 + c.lw * 0.3, s.b0 + c.lanes * c.lw - c.lw * 0.3); }
    if (c.fuel && (s.fuel -= 5.2 * dt) <= 0) return g.end();
    s.next -= ds; if (s.next <= 0) { s.next = s.v * c.gap * 0.62 + c.len + 60; this.row(g); }
    for (const o of s.obs) {
      o.a += ds;
      if (Math.abs(o.a - s.pa) * 2 < (o.len + c.len) * 0.92 && Math.abs(this.lb(g, o.lane) - s.b) * 2 < (o.w + c.lw * 0.55) * 0.92) {
        const [x, y] = this.xy(g, o.a, this.lb(g, o.lane));
        if (o.k === 'coin') { o.gone = true; g.add(c.coin, x, y); g.burst(x, y, 'pickup', 6); }
        else if (o.k === 'fuel') { o.gone = true; s.fuel = Math.min(100, s.fuel + 55); g.burst(x, y, 'goal'); }
        else if (!s.inv) { o.gone = true; s.lives--; s.inv = 1.8; s.v = Math.max(c.v0, s.v * 0.7); g.burst(x, y, 'enemy', 20); if (s.lives <= 0) return g.end(); }
      }
    }
    s.obs = s.obs.filter(o => !o.gone && o.a < s.L + c.len);
  },
  xy(g, a, b) { return g.cfg.vert ? [b, a] : [g.cfg.W - a, b]; },
  draw(g, c) {
    const q = g.cfg, s = g.st, S = g.skin, w = q.lanes * q.lw;
    const R = (a, b, la, lb, f) => { const [x, y] = this.xy(g, a, b), W = q.vert ? lb : la, H = q.vert ? la : lb; f(x, y, W, H); };
    R(s.L / 2, s.b0 + w / 2, s.L, w, (x, y, W, H) => { c.fillStyle = S.dark ? '#34343a' : '#c9c9cf'; c.fillRect(x - W / 2, y - H / 2, W, H); });
    c.fillStyle = S.fg; for (const e of [0, w]) R(s.L / 2, s.b0 + e, s.L, 5, (x, y, W, H) => c.fillRect(x - W / 2, y - H / 2, W, H));
    c.fillStyle = S.dim; for (let i = 1; i < q.lanes; i++) for (let a = (s.d % 80) - 80; a < s.L; a += 80) R(a + 20, s.b0 + i * q.lw, 36, 4, (x, y, W, H) => c.fillRect(x - W / 2, y - H / 2, W, H));
    for (let a = (s.d % 160) - 160; a < s.L; a += 160) for (const e of [-s.b0 / 2, w + s.b0 / 2]) if (s.b0 > 26) R(a, s.b0 + e, 20, 20, (x, y, W, H) => { c.fillStyle = S.bg3; c.beginPath(); c.arc(x, y, 12, 0, 7); c.fill(); });
    const car = (a, b, len, wd, color, me) => R(a, b, len, wd, (x, y, W, H) => {
      c.fillStyle = color; c.beginPath(); c.roundRect(x - W / 2, y - H / 2, W, H, S.style === 'pixel' ? 0 : 8); c.fill();
      c.fillStyle = 'rgba(0,0,0,.45)'; const k = me ? -0.12 : 0.1; if (q.vert) { c.fillRect(x - W * 0.36, y + H * (k - 0.08), W * 0.72, H * 0.18); } else { c.fillRect(x - W * (k + 0.08), y - H * 0.36, W * 0.18, H * 0.72); }
    });
    for (const o of s.obs) {
      const b = this.lb(g, o.lane), [x, y] = this.xy(g, o.a, b);
      if (o.k === 'car') car(o.a, b, o.len, o.w, g.color('enemy'));
      else if (o.k === 'barrier') R(o.a, b, o.len, o.w, (X, Y, W, H) => { c.fillStyle = g.color('hazard'); c.fillRect(X - W / 2, Y - H / 2, W, H); c.fillStyle = 'rgba(0,0,0,.55)'; for (let i = 0; i < 3; i++) q.vert ? c.fillRect(X - W / 2 + W * (0.12 + i * 0.3), Y - H / 2, W * 0.14, H) : c.fillRect(X - W / 2, Y - H / 2 + H * (0.12 + i * 0.3), W, H * 0.14); });
      else if (o.k === 'coin') { c.fillStyle = g.color('pickup'); c.beginPath(); c.arc(x, y, 11, 0, 7); c.fill(); }
      else { c.fillStyle = g.color('goal'); c.fillRect(x - 15, y - 17, 30, 34); g.text(c, 'F', x, y + 1, 20, { align: 'center', color: S.inv }); }
    }
    if (!(s.inv > 0 && g.state === 'playing' && Math.floor(g.clock / 5) % 2)) car(s.pa, s.b, q.len, q.lw * 0.55, g.color('player'), true);
  },
  hud(g) { const h = []; if (g.cfg.lives > 1) h.push(['Lives', g.st.lives]); if (g.cfg.fuel) h.push(['Fuel', Math.max(0, Math.ceil(g.st.fuel)) + '%']); h.push(['Speed', Math.round(g.st.v / 3)]); return h; },
  objects(g) {
    const c = g.cfg, s = g.st, box = (cls, name, a, b, len, wd, va, vb) => { const [x, y] = this.xy(g, a, b); return { cls, name, x, y, w: c.vert ? wd : len, h: c.vert ? len : wd, vx: c.vert ? vb : -va, vy: c.vert ? va : vb }; };
    return [box('player', 'car', s.pa, s.b, c.len, c.lw * 0.55, 0, s.vb || 0), ...s.obs.map(o => box({ car: 'enemy', barrier: 'hazard', coin: 'pickup', fuel: 'pickup' }[o.k], o.k, o.a, this.lb(g, o.lane), o.len, o.w, s.v, 0))];
  },
  oracle(g) {
    const c = g.cfg, s = g.st, neg = c.vert ? 'left' : 'up', pos = c.vert ? 'right' : 'down', cur = PA.clamp(Math.round((s.b - s.b0) / c.lw - 0.5), 0, c.lanes - 1);
    // beam over time slots of 0.2 s: which lane to be in
    const slot = 0.2, N = 12, dl = c.step ? 1 : Math.min(1, c.lat * slot / c.lw), bad = (l, t0, t1) => s.obs.some(o => (o.k === 'car' || o.k === 'barrier') && o.lane === l && o.a + s.v * t1 + (o.len + c.len) / 2 + 12 > s.pa && o.a + s.v * t0 - (o.len + c.len) / 2 - 8 < s.pa);
    const val = (l, t) => { let v = 0; for (const o of s.obs) if (o.lane === l && Math.abs(o.a + s.v * (t + slot / 2) - s.pa) < s.v * slot / 2 + 6) v += o.k === 'fuel' ? 60 : o.k === 'coin' ? 6 : 0; return v; };
    let front = new Map([[cur, { v: 0, first: cur }]]); const per = Math.max(1, Math.ceil(1 / dl - 0.05));
    for (let i = 0; i < N; i++) {
      const nx = new Map();
      for (const [l, e] of front) for (const d of [0, -1, 1]) {
        const m = l + d; if (m < 0 || m >= c.lanes) continue;
        const span = d ? per : 1, a = i * slot, b = a + span * slot;
        let v = e.v - Math.abs(d) * 1.5 + val(m, a) - (bad(m, a, b) ? 300 / (i + 1) + 40 : 0) - (d && bad(l, a, a + slot * 0.8 * span) ? 200 / (i + 1) : 0) - Math.abs(m - (c.lanes - 1) / 2) * 0.05;
        const f = i === 0 ? m : e.first; if (!nx.has(m) || nx.get(m).v < v) nx.set(m, { v, first: f });
      }
      front = nx;
    }
    let best = null; for (const e of front.values()) if (!best || e.v > best.v) best = e;
    const want = best.first;
    if (c.step) return want === s.lane ? {} : { tap: [want < s.lane ? neg : pos] };
    const d = this.lb(g, want) - s.b, eps = c.lat * 0.11;
    return Math.abs(d) < eps ? {} : { hold: [d < 0 ? neg : pos] };
  },
});
