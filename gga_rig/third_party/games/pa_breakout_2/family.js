/* breakout: keep the ball up with a paddle and clear bricks. */
PA.family('breakout', {
  genre: 'Arcade', titles: ['Brick Weather', 'Wall Eater', 'Bounce House', 'Chip Away', 'Paddle Days', 'Last Brick'],
  config(r) {
    const mouse = r.chance(0.45);
    return {
      W: r.int(34, 46) * 20, H: r.int(26, 31) * 20, mouse, pw: r.int(108, 160), pv: r.int(300, 380), rad: r.int(8, 12), bv: r.int(240, 310), launch: r.pick(mouse ? ['click', 'auto'] : ['Space', 'Space', 'auto', 'ArrowUp']),
      cols: r.int(8, 12), rows: r.int(4, 6), pattern: r.pick(['full', 'checker', 'random', 'pyramid', 'stripes']), hard: r.chance(0.4), value: r.pick([1, 10, 50]), lives: r.int(2, 4), power: r.chance(0.5), paint: r.pick(['row', 'one', 'random']),
      labels: ['Score', 'SCORE', 'Points', 'Bricks'],
    };
  },
  brief(g) {
    const c = g.cfg;
    return {
      description: `Bounce the ball off your paddle to break the bricks above${c.hard ? ' (bricks with a border need two hits)' : ''}; a new wall comes when all are gone and the ball speeds up. Missing the ball costs one of ${c.lives} lives.${c.power ? ` Catch falling ${g.describe('pickup')} for a wider paddle.` : ''} Score is ${c.value} per brick destroyed.`,
      controls: `${c.mouse ? 'Move the mouse left and right to move the paddle' : `Hold ${g.moveText('x')} to move the paddle`}. ${c.launch === 'auto' ? 'The ball launches by itself.' : c.launch === 'click' ? 'Click to launch the ball.' : `Press ${PA.keyName(c.launch)} to launch the ball.`}`,
    };
  },
  init(g) { const c = g.cfg; if (c.launch === 'ArrowUp' || c.launch === 'Space') g.map.launch = [c.launch]; g.st = { px: c.W / 2, pw: c.pw, lives: c.lives, wall: 0, drops: [], py: c.H - 34, wide: 0, pvx: 0 }; this.wall(g); this.serve(g); },
  wall(g) {
    const c = g.cfg, s = g.st, r = g.r, m = 24, w = (c.W - 2 * m) / c.cols, h = 24; s.wall++; s.bricks = [];
    const pal = Object.values(g.skin.pal), one = g.color('enemy'); let rc = r.shuffle(pal.filter(x => x !== g.color('projectile')));
    for (let j = 0; j < c.rows; j++) for (let i = 0; i < c.cols; i++) {
      if (c.pattern === 'checker' && (i + j) % 2) continue; if (c.pattern === 'random' && r.chance(0.3)) continue;
      if (c.pattern === 'pyramid' && Math.abs(i - (c.cols - 1) / 2) > j + 1.5) continue; if (c.pattern === 'stripes' && i % 3 === 1) continue;
      const hard = c.hard && r.chance(0.25);
      s.bricks.push({ x: m + (i + 0.5) * w, y: 58 + (j + 0.5) * (h + 4), w: w - 5, h, hp: hard ? 2 : 1, hard, color: c.paint === 'one' ? one : c.paint === 'row' ? rc[j % rc.length] : r.pick(rc) });
    }
  },
  serve(g) { const s = g.st; s.ball = { x: s.px, y: s.py - 22, vx: 0, vy: 0, stuck: true, t: 0 }; },
  update(g, dt) {
    const c = g.cfg, s = g.st, b = s.ball, was = s.px, half = () => s.pw / 2;
    s.wide = Math.max(0, s.wide - dt); s.pw = s.wide ? c.pw * 1.5 : c.pw;
    if (c.mouse) { if (g.in.moved) { const d = PA.clamp(g.mouse.x, half(), c.W - half()) - s.px; s.px += PA.clamp(d, -1400 * dt, 1400 * dt); } }
    else s.px += ((g.held('right') ? 1 : 0) - (g.held('left') ? 1 : 0)) * c.pv * dt;
    s.px = PA.clamp(s.px, half(), c.W - half()); s.pvx = (s.px - was) / dt;
    for (const d of s.drops) { d.y += 130 * dt; if (Math.abs(d.y - s.py) < 18 && Math.abs(d.x - s.px) < half() + 10) { d.y = 1e4; s.wide = 12; g.burst(d.x, s.py, 'pickup'); } }
    s.drops = s.drops.filter(d => d.y < c.H + 20);
    if (b.stuck) {
      b.x = s.px; b.y = s.py - 9 - c.rad; b.t += dt;
      if (c.launch === 'auto' ? b.t > 1 : c.launch === 'click' ? g.clicks('left').length : g.pressed('launch')) { const v = c.bv * Math.min(1.5, 1 + 0.08 * (s.wall - 1)), a = g.r.range(-0.6, 0.6); b.stuck = false; b.v = v; b.vx = Math.sin(a) * v; b.vy = -Math.cos(a) * v; }
      return;
    }
    b.x += b.vx * dt; b.y += b.vy * dt;
    if (b.x < c.rad) { b.x = c.rad; b.vx = Math.abs(b.vx); } if (b.x > c.W - c.rad) { b.x = c.W - c.rad; b.vx = -Math.abs(b.vx); } if (b.y < c.rad) { b.y = c.rad; b.vy = Math.abs(b.vy); }
    if (b.vy > 0 && b.y > s.py - 9 - c.rad && b.y < s.py + 10 && Math.abs(b.x - s.px) < half() + c.rad * 0.7) { const a = PA.clamp((b.x - s.px) / half(), -1, 1) * 1.02 + g.r.range(-0.07, 0.07); b.v = Math.min(c.bv * 1.7, b.v * 1.012); b.vx = Math.sin(a) * b.v; b.vy = -Math.cos(a) * b.v; b.y = s.py - 9 - c.rad; }
    for (const k of s.bricks) {
      const dx = b.x - PA.clamp(b.x, k.x - k.w / 2, k.x + k.w / 2), dy = b.y - PA.clamp(b.y, k.y - k.h / 2, k.y + k.h / 2);
      if (dx * dx + dy * dy > c.rad * c.rad) continue;
      if (Math.abs(dx) > Math.abs(dy)) b.vx = Math.sign(dx) * Math.abs(b.vx); else b.vy = (dy === 0 ? -Math.sign(b.vy) : Math.sign(dy)) * Math.abs(b.vy);
      if (--k.hp <= 0) { g.add(c.value, k.x, k.y); g.burst(k.x, k.y, k.color, 8); if (c.power && g.r.chance(0.1)) s.drops.push({ x: k.x, y: k.y, w: 24, h: 24 }); }
      break;
    }
    s.bricks = s.bricks.filter(k => k.hp > 0);
    if (!s.bricks.length) { this.wall(g); this.serve(g); return; }
    if (b.y > c.H + 20) { if (--s.lives <= 0) return g.end(); this.serve(g); }
  },
  draw(g, c) {
    const s = g.st, q = g.cfg;
    for (const k of s.bricks) { g.block(c, k.x - k.w / 2, k.y - k.h / 2, k.w, k.h, k.color); if (k.hard) { c.strokeStyle = g.skin.fg; c.lineWidth = k.hp > 1 ? 4 : 1; c.strokeRect(k.x - k.w / 2 + 3, k.y - k.h / 2 + 3, k.w - 6, k.h - 6); } }
    for (const d of s.drops) g.spr(c, 'pickup', d.x, d.y, d.w, d.h);
    c.fillStyle = g.color('player'); c.beginPath(); c.roundRect(s.px - s.pw / 2, s.py - 9, s.pw, 18, g.skin.style === 'pixel' ? 0 : 8); c.fill();
    c.fillStyle = g.color('projectile'); c.beginPath(); c.arc(s.ball.x, s.ball.y, q.rad, 0, 7); c.fill();
  },
  hud(g) { return [['Lives', g.st.lives]]; },
  objects(g) { const s = g.st, r = g.cfg.rad * 2; return [{ cls: 'player', name: 'paddle', x: s.px, y: s.py, w: s.pw, h: 18, vx: s.pvx }, { cls: 'projectile', name: 'ball', x: s.ball.x, y: s.ball.y, w: r, h: r, vx: s.ball.vx, vy: s.ball.vy }, ...s.bricks.map(k => ({ cls: 'goal', name: 'brick', x: k.x, y: k.y, w: k.w, h: k.h })), ...s.drops.map(k => ({ cls: 'pickup', ...k, vy: 130 }))]; },
  oracle(g) {
    const c = g.cfg, s = g.st, b = s.ball; let x = s.px;
    if (b.stuck) { x = c.W / 2 + 0.2 * c.W * Math.sin(g.t); if (c.launch === 'click') return { at: [x, s.py], click: true }; if (c.launch !== 'auto' && Math.abs(x - s.px) < 40) return { tap: ['launch'] }; }
    else {
      let bx = b.x, by = b.y, vx = b.vx, vy = b.vy;
      for (let i = 0; i < 400 && !(vy > 0 && by > s.py - 9 - c.rad); i++) { bx += vx / 60; by += vy / 60; if (bx < c.rad || bx > c.W - c.rad) vx = bx < c.rad ? Math.abs(vx) : -Math.abs(vx); if (by < c.rad) vy = Math.abs(vy); if (vy < 0 && s.bricks.some(k => Math.abs(k.x - bx) < k.w / 2 + 4 && Math.abs(k.y - by) < k.h / 2 + 4)) vy = Math.abs(vy); }
      // hit off-centre so the ball flies towards a remaining brick
      let k = null; for (const q of s.bricks) if (!k || q.y > k.y || (q.y === k.y && Math.abs(q.x - bx) < Math.abs(k.x - bx))) k = q;
      let off = 0.35 * Math.sin(g.t) * s.pw / 2; if (k && Math.sin(g.t * 0.9) < 0.6) off = PA.clamp(Math.atan2(k.x - bx, s.py - k.y) / 1.02, -0.6, 0.6) * s.pw / 2;
      x = bx - off;
    }
    x = PA.clamp(x, s.pw / 2, c.W - s.pw / 2);
    if (c.mouse) return { at: [x, s.py] };
    return Math.abs(x - s.px) < c.pv * 0.1 ? {} : { hold: [x < s.px ? 'left' : 'right'] };
  },
});
