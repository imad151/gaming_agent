/* rhythm: notes travel along lanes to a hit line; press the lane's key when they arrive. */
PA.family('rhythm', {
  genre: 'Rhythm', schemes: ['none'], titles: ['Four on the Floor', 'Beat Porch', 'Lane Tempo', 'Metronome Kid', 'Night Drums', 'Tap Parade'],
  config(r) {
    const lanes = r.int(3, 4), sets = lanes === 3 ? [['ArrowLeft', 'ArrowDown', 'ArrowRight'], ['a', 's', 'd'], ['j', 'k', 'l'], ['1', '2', '3']] : [['ArrowLeft', 'ArrowDown', 'ArrowUp', 'ArrowRight'], ['d', 'f', 'j', 'k'], ['a', 's', 'k', 'l'], ['1', '2', '3', '4']];
    const vert = r.chance(0.65), K = r.pick(sets), keys = {}; K.forEach((k, i) => { keys['l' + i] = [k]; });
    return { lanes, K, keys, vert, up: vert && r.chance(0.25), W: vert ? r.int(28, 42) * 20 : r.int(42, 48) * 20, H: vert ? r.int(28, 31) * 20 : r.int(22, 26) * 20, lw: r.int(76, 100), beat: r.range(0.42, 0.62), v: r.int(210, 300), time: r.pick([60, 75, 90]), dense: r.range(0.72, 0.92), hp: r.int(8, 14), perfect: r.pick([100, 50, 10]), combo: r.chance(0.5), labels: ['Score', 'SCORE', 'Points'] };
  },
  brief(g) {
    const c = g.cfg;
    return {
      description: `Notes travel along ${c.lanes} lanes towards the line ${c.vert ? (c.up ? 'at the top' : 'at the bottom') : 'on the left'}. Press the lane's key as a note crosses the line: a precise hit gives ${c.perfect} points, a near one half of that${c.combo ? ', and every 10 hits in a row raise the multiplier (up to x4)' : ''}. A missed note or a press with no note near the line costs health; at 0 the run ends, otherwise it lasts ${c.time} seconds. Score is the points of the current run.`,
      controls: `The lanes, ${c.vert ? 'left to right' : 'top to bottom'}, use the keys ${c.K.map(PA.keyName).join(', ')}; they are also drawn on the lanes.`,
    };
  },
  init(g) {
    const c = g.cfg, r = g.r, s = g.st = { notes: [], hp: c.hp, combo: 0, fx: c.K.map(() => 0), msg: '', msgT: 0 }; let last = -1, t = 2.6; const busy = c.K.map(() => -9);
    while (t < c.time - 1) { if (r.chance(c.dense)) { let l = r.int(0, c.lanes - 1); if (t - busy[l] < 0.55) l = (l + 1) % c.lanes; if (t - busy[l] >= 0.55) { s.notes.push({ l, t }); busy[l] = t; } if (r.chance(0.12)) { const m = (l + 1 + r.int(0, c.lanes - 2)) % c.lanes; if (t - busy[m] >= 0.55) { s.notes.push({ l: m, t }); busy[m] = t; } } } t += c.beat * (r.chance(0.2) ? 0.5 : 1) * (c.beat < 0.5 ? 1 : 0.9); }
    s.b0 = ((c.vert ? c.W : c.H) - c.lanes * c.lw) / 2 + (c.vert ? 0 : 8);
  },
  mult(g) { return g.cfg.combo ? Math.min(4, 1 + Math.floor(g.st.combo / 10)) : 1; },
  hurt(g, m) { const s = g.st; s.hp--; s.combo = 0; s.msg = m; s.msgT = 0.5; if (s.hp <= 0) g.end(); },
  update(g, dt) {
    const c = g.cfg, s = g.st; s.msgT = Math.max(0, s.msgT - dt);
    for (let l = 0; l < c.lanes; l++) {
      s.fx[l] = Math.max(0, s.fx[l] - dt * 5); if (!g.pressed('l' + l)) continue; s.fx[l] = 1;
      let n = null; for (const k of s.notes) if (k.l === l && !k.done && Math.abs(k.t - g.t) < 0.26 && (!n || k.t < n.t)) n = k;
      if (!n || Math.abs(n.t - g.t) > 0.19) { if (g.t > 1) this.hurt(g, 'Miss'); if (g.state !== 'playing') return; continue; }
      const p = Math.abs(n.t - g.t) < 0.085, [x, y] = this.xy(g, l, 0); n.done = true; s.combo++; s.hp = Math.min(c.hp, s.hp + 0.25); s.msg = p ? 'Perfect!' : 'Good'; s.msgT = 0.5; g.add((p ? c.perfect : c.perfect / 2) * this.mult(g), x, y); g.burst(x, y, 'projectile', p ? 14 : 6);
    }
    for (const n of s.notes) if (!n.done && g.t - n.t > 0.2) { n.done = true; this.hurt(g, 'Miss'); if (g.state !== 'playing') return; }
    s.notes = s.notes.filter(n => !n.done); if (g.t > c.time) g.end(true);
  },
  xy(g, l, d) { const c = g.cfg, b = g.st.b0 + (l + 0.5) * c.lw; return c.vert ? [b, c.up ? 76 + d : c.H - 76 - d] : [96 + d, b]; },
  draw(g, c) {
    const q = g.cfg, s = g.st, S = g.skin, A = q.lanes * q.lw, roles = ['enemy', 'pickup', 'goal', 'projectile'];
    for (let l = 0; l < q.lanes; l++) {
      const b = s.b0 + l * q.lw; c.fillStyle = l & 1 ? S.bg3 : S.bg2; q.vert ? c.fillRect(b, 0, q.lw, q.H) : c.fillRect(0, b, q.W, q.lw);
      const [x, y] = this.xy(g, l, 0); c.lineWidth = 4; c.strokeStyle = S.fg; c.fillStyle = s.fx[l] > 0.3 ? S.dim : S.bg; c.beginPath(); c.arc(x, y, q.lw * 0.36, 0, 7); c.fill(); c.stroke();
      const lab = { ArrowLeft: '\u2190', ArrowRight: '\u2192', ArrowUp: '\u2191', ArrowDown: '\u2193' }[q.K[l]] || q.K[l].toUpperCase(); const [kx, ky] = q.vert ? [x, y + (q.up ? -1 : 1) * 50] : [x - 66, y]; g.text(c, lab, kx, ky, 26, { align: 'center' });
    }
    c.fillStyle = S.fg; const [x, y] = this.xy(g, 0, 0); if (q.vert) c.fillRect(s.b0, y - 1.5, A, 3); else c.fillRect(x - 1.5, s.b0, 3, A);
    for (const n of s.notes) { const d = (n.t - g.t) * q.v; if (d > 1100) continue; const [a, b] = this.xy(g, n.l, d), z = q.lw * 0.56; g.spr(c, roles[n.l], a, b, z, z, { style: S.style === 'glyph' ? 'flat' : undefined }); }
    if (s.msgT > 0) g.text(c, s.msg, q.vert ? q.W / 2 : q.W * 0.6, q.vert ? q.H * 0.45 : Math.max(24, s.b0 - 18), 30, { align: 'center', halo: true });
  },
  hud(g) { const h = [['Health', Math.ceil(g.st.hp)]]; if (g.cfg.combo) h.push([`x${this.mult(g)}`, g.st.combo]); return h; },
  objects(g) {
    const c = g.cfg, s = g.st, z = c.lw * 0.56, o = []; for (let l = 0; l < c.lanes; l++) { const [x, y] = this.xy(g, l, 0); o.push({ cls: 'goal', name: 'target', text: c.K[l], x, y, w: c.lw * 0.72, h: c.lw * 0.72 }); }
    for (const n of s.notes) { const d = (n.t - g.t) * c.v; if (d > 1100) continue; const [x, y] = this.xy(g, n.l, d); o.push({ cls: 'pickup', name: 'note', x, y, w: z, h: z, vx: c.vert ? 0 : -c.v, vy: c.vert ? (c.up ? -c.v : c.v) : 0 }); } return o;
  },
  oracle(g) { const s = g.st, tap = []; for (const n of s.notes) if (n.t - g.t < 0.09 && n.t - g.t > -0.17) tap.push('l' + n.l); return { tap }; },
});
