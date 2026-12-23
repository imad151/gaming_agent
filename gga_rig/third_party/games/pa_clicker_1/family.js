/* clicker: click for money, buy upgrades that click for you, before the time runs out. */
PA.family('clicker', {
  genre: 'Simulation', noOverlay: true, schemes: ['none'], titles: ['Bakery Boom', 'Tiny Tycoon', 'Coin Orchard', 'Idle Mill', 'Pickle Empire', 'Penny Works'],
  config(r) {
    const side = r.pick(['right', 'left', 'bottom']), n = r.int(3, 5), good = r.pick(['coins', 'cookies', 'gold', 'pickles', 'gears']);
    const names = r.shuffle(['Cursor', 'Helper', 'Oven', 'Farm', 'Robot', 'Mine', 'Windmill', 'Factory', 'Truck']);
    let cost = r.int(10, 18), gain = r.pick([0.5, 1]); const ups = [];
    for (let i = 0; i < n; i++) { const click = i === 1 && r.chance(0.7); ups.push({ name: click ? 'Stronger click' : names[i], cost: Math.round(cost), gain: click ? 1 : gain, click }); cost *= r.range(4, 6); gain *= r.range(3.5, 5); }
    return { side, ups, good, W: side === 'bottom' ? 760 : r.int(42, 47) * 20, H: r.int(27, 30) * 20, time: r.pick([90, 120, 180]), growth: r.range(1.13, 1.2), bonus: r.chance(0.6), labels: [good[0].toUpperCase() + good.slice(1) + ' earned', 'Total', 'Earned'] };
  },
  brief(g) {
    const c = g.cfg;
    return {
      description: `Earn as many ${c.good} as possible in ${c.time} seconds. Every click on the big ${g.skin.roles.goal.name} ${this.big(g)} earns ${c.good}; spend them on upgrades that raise the income per second or per click, each more expensive every time you buy it.${c.bonus ? ` A ${g.describe('pickup', false)} that appears now and then gives a bonus when clicked.` : ''} Score is the total earned in the current run (spending does not lower it).`,
      controls: `Mouse only: click the big ${this.big(g)} to earn, and click an upgrade in the list ${c.side === 'bottom' ? 'below' : 'on the ' + c.side} to buy it.`,
    };
  },
  big(g) { return g.skin.style === 'pixel' ? 'button' : g.skin.roles.goal.shape; },
  init(g) {
    const c = g.cfg, n = c.ups.length, s = g.st = { money: 0, own: c.ups.map(() => 0), pulse: 0, gold: null, nextGold: 10, blds: [] };
    const area = c.side === 'bottom' ? [0, 0, c.W, c.H * 0.58] : c.side === 'right' ? [0, 0, c.W - 300, c.H] : [300, 0, c.W, c.H]; s.area = area;
    s.big = { x: (area[0] + area[2]) / 2 + g.r.range(-40, 40), y: (area[1] + area[3]) / 2 + g.r.range(-20, 40), r: g.r.int(64, 90) };
    if (c.side === 'bottom') { const cols = 3, w = (c.W - 40) / cols, h = c.H * 0.42 / Math.ceil(n / cols) - 8; c.ups.forEach((_, i) => s.blds.push({ x: 20 + (i % cols) * w, y: c.H * 0.58 + Math.floor(i / cols) * (h + 6), w: w - 8, h: Math.min(h, 96) })); }
    else { const x = c.side === 'right' ? c.W - 290 : 10, h = Math.min(92, (c.H - 20) / n - 8); c.ups.forEach((_, i) => s.blds.push({ x, y: 10 + i * (h + 8), w: 280, h })); }
  },
  cost(g, i) { return Math.ceil(g.cfg.ups[i].cost * Math.pow(g.cfg.growth, g.st.own[i])); },
  rate(g) { return g.cfg.ups.reduce((a, u, i) => a + (u.click ? 0 : u.gain * g.st.own[i]), 0); },
  per(g) { return 1 + g.cfg.ups.reduce((a, u, i) => a + (u.click ? u.gain * g.st.own[i] : 0), 0) + this.rate(g) * 0.03; },
  update(g, dt) {
    const c = g.cfg, s = g.st, earn = v => { s.money += v; g.score += v; };
    earn(this.rate(g) * dt); s.pulse = Math.max(0, s.pulse - dt * 5);
    if (c.bonus) { if (!s.gold && g.t > s.nextGold) { const a = s.area; s.gold = { x: g.r.range(a[0] + 40, a[2] - 40), y: g.r.range(a[1] + 60, a[3] - 40), t: 6 }; } else if (s.gold && (s.gold.t -= dt) <= 0) { s.gold = null; s.nextGold = g.t + g.r.range(10, 18); } }
    for (const p of g.clicks('left')) {
      if (s.gold && Math.hypot(p.x - s.gold.x, p.y - s.gold.y) < 26) { const v = 20 + Math.round(this.rate(g) * 10 + this.per(g) * 10); earn(v); g.pop(s.gold.x, s.gold.y, '+' + v); g.burst(s.gold.x, s.gold.y, 'pickup', 20); s.gold = null; s.nextGold = g.t + g.r.range(10, 18); continue; }
      const i = s.blds.findIndex(b => p.x >= b.x && p.x <= b.x + b.w && p.y >= b.y && p.y <= b.y + b.h);
      if (i >= 0) { const k = this.cost(g, i); if (s.money >= k) { s.money -= k; s.own[i]++; g.burst(s.blds[i].x + 30, s.blds[i].y + 30, 'goal'); } continue; }
      if (Math.hypot(p.x - s.big.x, p.y - s.big.y) < s.big.r) { const v = this.per(g); earn(v); s.pulse = 1; g.pop(p.x, p.y - 10, '+' + Math.round(v * 10) / 10); }
    }
    if (g.t >= c.time) g.end(true);
  },
  fmt(v) { return v < 1e4 ? String(Math.floor(v)) : v < 1e6 ? (v / 1e3).toFixed(1) + 'K' : (v / 1e6).toFixed(2) + 'M'; },
  draw(g, c) {
    const q = g.cfg, s = g.st, S = g.skin, b = s.big, z = b.r * 2 * (1 - 0.06 * s.pulse);
    c.fillStyle = S.bg2; if (q.side === 'bottom') c.fillRect(0, q.H * 0.58 - 8, q.W, q.H); else c.fillRect(q.side === 'right' ? q.W - 300 : 0, 0, 300, q.H);
    c.save(); c.translate(b.x, b.y); PA.shapePath(c, S.style === 'pixel' ? 'square' : S.roles.goal.shape, z, z); c.fillStyle = g.color('goal'); c.fill(); c.lineWidth = 6; c.strokeStyle = S.fg; c.stroke(); c.restore();
    g.text(c, 'CLICK', b.x, b.y + b.r * 0.12, b.r * 0.3, { align: 'center', color: S.inv });
    g.text(c, `${this.fmt(s.money)} ${q.good}`, (s.area[0] + s.area[2]) / 2, 34, 28, { align: 'center', halo: true }); g.text(c, `${this.fmt(this.rate(g) * 10) / 10 || 0} per second`, (s.area[0] + s.area[2]) / 2, 64, 17, { align: 'center', color: S.dim, halo: true });
    s.blds.forEach((k, i) => { const u = q.ups[i], cost = this.cost(g, i), ok = s.money >= cost; c.fillStyle = S.bg3; c.beginPath(); c.roundRect(k.x, k.y, k.w, k.h, 6); c.fill(); c.strokeStyle = ok ? g.color('goal') : S.dim; c.lineWidth = ok ? 3 : 1; c.stroke(); g.text(c, u.name, k.x + 12, k.y + k.h * 0.28, 18, { max: k.w - 60 }); g.text(c, `Cost ${this.fmt(cost)}`, k.x + 12, k.y + k.h * 0.68, 15, { color: ok ? S.fg : S.dim, max: k.w * 0.45 }); g.text(c, `+${Math.round(u.gain * 10) / 10}${u.click ? '/click' : '/s'}`, k.x + k.w - 12, k.y + k.h * 0.68, 15, { align: 'right', color: S.dim }); g.text(c, String(s.own[i]), k.x + k.w - 12, k.y + k.h * 0.28, 18, { align: 'right' }); });
    if (s.gold) g.spr(c, 'pickup', s.gold.x, s.gold.y, 42, 42, { angle: Math.sin(g.t * 4) * 0.3 });
  },
  hud(g) { return [['Time left', Math.max(0, Math.ceil(g.cfg.time - g.t))]]; },
  objects(g) { const s = g.st, c = g.cfg, o = [{ cls: 'goal', name: 'clicker', x: s.big.x, y: s.big.y, w: s.big.r * 2, h: s.big.r * 2 }, ...s.blds.map((b, i) => ({ cls: 'ui_button', name: s.money >= this.cost(g, i) ? 'affordable' : 'locked', text: `${c.ups[i].name} ${this.cost(g, i)}`, x: b.x + b.w / 2, y: b.y + b.h / 2, w: b.w, h: b.h }))]; if (s.gold) o.push({ cls: 'pickup', name: 'bonus', x: s.gold.x, y: s.gold.y, w: 42, h: 42 }); return o; },
  oracle(g) {
    const c = g.cfg, s = g.st; if (s.gold) return { at: [s.gold.x, s.gold.y], click: true };
    const left = c.time - g.t, inc = this.rate(g) + this.per(g) * 2.5; let best = -1, bt = 1e9;
    c.ups.forEach((u, i) => { const k = this.cost(g, i), gain = u.click ? u.gain * 2.5 : u.gain * 1.075, wait = Math.max(0, k - s.money) / inc, pay = wait + k / gain; if (pay < left * 0.8 && pay < bt) { bt = pay; best = i; } });
    if (best >= 0 && s.money >= this.cost(g, best)) { const b = s.blds[best]; return { at: [b.x + b.w / 2, b.y + b.h / 2], click: true }; }
    return { at: [s.big.x, s.big.y], click: true };
  },
});
