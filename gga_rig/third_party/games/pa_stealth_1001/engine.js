/* ProcArcade engine. Plain script, no dependencies.
 *
 * A Game is one (family, seed) instance with its own canvas, input and RNG streams, so one page can
 * hold a single game driven by requestAnimationFrame (PA.boot, the harness path) or many games
 * stepped by hand (PA.vec*, the fast rollout path in src/procarcade/env.py). Both run the same code.
 *
 * Coordinates:  play  0..W x 0..H, what a family works in (world = play + camera)
 *               frame play area plus the HUD strip, 0..W x 0..FH
 *               page  CSS pixels of the viewport:  page = bx + s * frame
 * Logic runs in fixed 1/60 s substeps (three per 20 fps frame) and uses only g.r; drawing never does.
 */
(function () {
'use strict';
const PA = window.PA = { families: {}, order: [], STEP: 1 / 60, SUB: 3 };
PA.family = (id, f) => { f.id = id; PA.families[id] = f; PA.order.push(id); };

// ------------------------------------------------------------------ random
function hash(str) {
  let h = 2166136261;
  for (let i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); }
  h ^= h >>> 15; h = Math.imul(h, 2246822507); h ^= h >>> 13;
  return h >>> 0;
}
class Rng {
  constructor(seed) { this.s = seed >>> 0; }
  f() {
    this.s = (this.s + 0x6D2B79F5) >>> 0;
    let v = Math.imul(this.s ^ (this.s >>> 15), this.s | 1);
    v ^= v + Math.imul(v ^ (v >>> 7), v | 61);
    return ((v ^ (v >>> 14)) >>> 0) / 4294967296;
  }
  range(a, b) { return a + (b - a) * this.f(); }
  int(a, b) { return a + Math.floor(this.f() * (b - a + 1)); }
  pick(a) { return a[Math.floor(this.f() * a.length)]; }
  chance(p) { return this.f() < p; }
  shuffle(a) { a = a.slice(); for (let i = a.length - 1; i > 0; i--) { const j = this.int(0, i); [a[i], a[j]] = [a[j], a[i]]; } return a; }
}
PA.Rng = Rng; PA.hash = hash;
const clamp = PA.clamp = (v, a, b) => v < a ? a : v > b ? b : v;
PA.hit = (a, b, k = 1) => Math.abs(a.x - b.x) * 2 < (a.w + b.w) * k && Math.abs(a.y - b.y) * 2 < (a.h + b.h) * k;

// ------------------------------------------------------------------ look
const DARK = { red: '#ff5555', orange: '#ff9838', yellow: '#ffe14a', green: '#4fdc6a', cyan: '#45e0e8', blue: '#5f90ff', purple: '#b678ff', pink: '#ff82cc', white: '#f6f6f6' };
const LIGHT = { red: '#d32020', orange: '#e87000', brown: '#8a5a2b', green: '#178a35', teal: '#00858f', blue: '#2456d6', purple: '#7b2fc9', pink: '#d6338a', black: '#1c1c1c' };
const SHAPES = ['circle', 'square', 'triangle', 'diamond', 'star', 'hexagon', 'cross'];
const GLYPH = { player: '@', enemy: 'M', hazard: '^', pickup: '*', goal: '>', projectile: '+', extra: '&' };
const ROLES = ['player', 'enemy', 'hazard', 'pickup', 'goal', 'projectile', 'extra'];

function makeSkin(r) {
  const dark = r.chance(0.68), pal = dark ? DARK : LIGHT, hue = r.int(0, 359), sat = r.int(10, 45);
  const L = (l, s = sat) => `hsl(${hue},${s}%,${l}%)`;
  const base = dark ? r.int(7, 15) : r.int(86, 94), up = dark ? 1 : -1;
  const names = Object.keys(pal);
  let order = r.shuffle(names);
  const conventional = r.chance(0.5);
  if (conventional) {                       // reds hurt, yellow or green helps
    const want = dark ? { player: r.pick(['cyan', 'blue', 'white']), enemy: 'red', hazard: 'orange', pickup: 'yellow', goal: 'green' }
                      : { player: r.pick(['blue', 'teal', 'black']), enemy: 'red', hazard: 'orange', pickup: r.pick(['purple', 'brown']), goal: 'green' };
    const rest = order.filter(n => !Object.values(want).includes(n));
    order = ROLES.map(k => want[k] || rest.shift()).concat(rest);
  }
  const shapes = r.shuffle(SHAPES), style = r.pick(['flat', 'flat', 'outline', 'pixel', 'pixel', 'glyph']);
  const roles = {};
  ROLES.forEach((k, i) => {
    const pat = [];
    for (let y = 0; y < 8; y++) for (let x = 0; x < 4; x++) {
      const inner = y > 0 && y < 7 && x > 0;
      pat.push(r.chance(inner ? 0.8 : 0.42) ? (r.chance(0.25) ? 2 : 1) : 0);
    }
    roles[k] = { color: pal[order[i]], name: order[i], shape: shapes[i], pat };
  });
  return {
    dark, pal, style, roles, spare: order.slice(ROLES.length),
    bg: L(base), bg2: L(base + 5 * up), bg3: L(base + 10 * up), page: r.chance(0.5) ? L(base + 16 * up, 12) : (dark ? '#000' : '#fff'),
    wall: L(dark ? r.int(36, 46) : r.int(52, 62)), wallHi: L(dark ? 56 : 74), wallLo: L(dark ? 24 : 40),
    fg: dark ? '#f2f2f2' : '#161616', dim: dark ? '#b4b4b4' : '#555555', inv: dark ? '#101010' : '#ffffff',
    font: r.pick(['monospace', 'sans-serif', 'serif', 'sans-serif']), bold: r.chance(0.6) ? 'bold ' : '',
    backdrop: r.pick(['plain', 'grid', 'dots', 'stripes', 'checker', 'gradient']),
    distract: r.pick(['none', 'none', 'bubbles', 'clouds', 'stars', 'beams']),
    dseed: r.int(1, 1e9), particles: r.chance(0.7), popups: r.chance(0.5),
  };
}
const plural = w => /(s|x)$/.test(w) ? w + 'es' : w + 's';

// ------------------------------------------------------------------ input
const DOMKEY = { ' ': 'Space', Spacebar: 'Space' };
const canonKey = k => DOMKEY[k] || (k.length === 1 ? k.toLowerCase() : k);
PA.canonKey = canonKey;
class Input {
  constructor() { this.keys = new Set(); this.btn = new Set(); this.x = -1; this.y = -1; this.moved = false; this.clear(); }
  clear() { this.pressed = new Set(); this.clicks = []; }
  key(k, down) { k = canonKey(k); if (down) { if (!this.keys.has(k)) this.pressed.add(k); this.keys.add(k); } else this.keys.delete(k); }
  move(x, y) { this.x = x; this.y = y; this.moved = true; }
  button(b, down) { if (down) { if (!this.btn.has(b)) this.clicks.push({ px: this.x, py: this.y, b }); this.btn.add(b); } else this.btn.delete(b); }
}
const KEYSETS = {
  arrows: { left: ['ArrowLeft'], right: ['ArrowRight'], up: ['ArrowUp'], down: ['ArrowDown'] },
  wasd: { left: ['a'], right: ['d'], up: ['w'], down: ['s'] },
  both: { left: ['ArrowLeft', 'a'], right: ['ArrowRight', 'd'], up: ['ArrowUp', 'w'], down: ['ArrowDown', 's'] },
};
const KEYNAME = { ArrowLeft: 'Left arrow', ArrowRight: 'Right arrow', ArrowUp: 'Up arrow', ArrowDown: 'Down arrow' };
const keyName = PA.keyName = k => KEYNAME[k] || (k.length === 1 ? k.toUpperCase() : k);

// ------------------------------------------------------------------ game
class Game {
  constructor(family, seed, o = {}) {
    const fam = PA.families[family];
    if (!fam) throw new Error('unknown family ' + family);
    this.fam = fam; this.family = family; this.seed = seed; this.opt = o;
    const R = l => new Rng(hash(`${family}:${seed}:${l}`));
    this.skin = makeSkin(R('skin'));
    const u = R('ui');
    this.schemeName = u.pick(fam.schemes || ['arrows', 'wasd', 'both']);
    this.map = Object.assign({}, KEYSETS[this.schemeName] || {});
    this.cfg = fam.config(R('cfg'), this);
    Object.assign(this.map, this.cfg.keys || {});
    this.W = this.cfg.W; this.H = this.cfg.H;
    this.viewport = u.pick([[1600, 1000], [1600, 1000], [1600, 1000], [1280, 720], [1600, 900], [960, 640], [800, 600], [1024, 768], [640, 640]]);
    this.title = u.pick(fam.titles);
    const unit = this.cfg.value || this.cfg.per || 1;       // "Kills: 50" would be wrong at 25 points a kill
    const labels = (this.cfg.labels || ['Score']).filter(l => unit === 1 || !/kills|gems|bricks|food|solved|levels|gates/i.test(l));
    this.hudCfg = {
      overlay: !fam.noOverlay && u.chance(0.4), side: u.pick(['top', 'top', 'bottom']), align: u.pick(['left', 'left', 'center', 'right']),
      label: u.pick(labels), fmt: u.pick(['colon', 'plain', 'pad', 'suffix', 'colon']),
      size: u.int(19, 25),
    };
    this.strip = this.hudCfg.overlay ? 0 : 40;
    this.FH = this.H + this.strip;
    this.boxed = u.chance(0.35) ? { k: u.range(0.66, 0.9), ax: u.pick([0.5, 0.5, 0.15, 0.8]), ay: u.pick([0.5, 0.5, 0.2]) } : null;
    this.border = this.boxed && u.chance(0.6);
    this.flow = this.makeFlow(u);
    this.sameLayout = u.chance(0.3);
    this.gameOverText = u.pick(['GAME OVER', 'Game Over', 'You lost!', 'THE END', 'Run over']);
    this.winText = u.pick(['YOU WIN!', 'Complete!', 'All done!']);
    this.in = new Input();
    this.state = 'menu'; this.step = 0; this.runs = 0; this.termT = 0; this.stateT = 0;
    this.clock = 0; this.score = 0; this.t = 0; this.cam = { x: 0, y: 0 };
    this.vis = R('vis'); this.parts = []; this.pops = []; this.hudBoxes = [];
    this.sprites = {};
    this.layout(o.vw || this.viewport[0], o.vh || this.viewport[1]);
    this.newRun(true);
  }

  // -- layout and mapping
  layout(vw, vh) {
    this.vw = vw; this.vh = vh;
    const fit = Math.min(vw / this.W, vh / this.FH);
    let s = fit, ax = 0.5, ay = 0.5;
    if (this.boxed) { s = Math.max(fit * this.boxed.k, Math.min(fit, 0.85)); ax = this.boxed.ax; ay = this.boxed.ay; }
    this.s = s;
    this.bx = Math.round((vw - this.W * s) * ax); this.by = Math.round((vh - this.FH * s) * ay);
    this.py = this.by + (this.hudCfg.side === 'top' ? this.strip * s : 0);   // page y of play y = 0
    this.stripY = this.hudCfg.side === 'top' ? 0 : this.FH - this.strip;
  }
  toPlay(px, py) { return { x: (px - this.bx) / this.s, y: (py - this.py) / this.s }; }
  toFrame(px, py) { return { x: (px - this.bx) / this.s, y: (py - this.by) / this.s }; }
  get mouse() { return this.toPlay(this.in.x, this.in.y); }
  clicks(b) { return this.in.clicks.filter(c => b === undefined || c.b === b).map(c => this.toPlay(c.px, c.py)); }
  held(a) { return (this.map[a] || []).some(k => this.in.keys.has(k)); }
  pressed(a) { return (this.map[a] || []).some(k => this.in.pressed.has(k)); }
  mdown() { return this.in.btn.has('left'); }
  dir4(edge) { const f = edge ? a => this.pressed(a) : a => this.held(a); return f('left') ? [-1, 0, 'left'] : f('right') ? [1, 0, 'right'] : f('up') ? [0, -1, 'up'] : f('down') ? [0, 1, 'down'] : null; }

  // -- menus
  makeFlow(u) {
    const btn = (w, h, label) => ({ x: Math.round(u.range(0.12, 0.88 - w / this.W) * this.W), y: Math.round(u.range(0.5, 0.86 - h / this.FH) * this.FH), w, h, label });
    const kinds = ['space', 'enter', 'click', 'button', 'button', 'anykey'];
    const first = { type: u.pick(kinds), title: true };
    if (first.type === 'button') Object.assign(first, { btns: [btn(u.int(130, 190), u.int(44, 60), u.pick(['PLAY', 'Play', 'START', 'Start game', 'GO!']))] });
    const steps = [first];
    if (u.chance(0.4)) {
      if (u.chance(0.5)) {
        const s = { type: u.pick(['space', 'enter', 'click', 'button']), tutorial: true };
        if (s.type === 'button') s.btns = [Object.assign(btn(150, 46, u.pick(['Continue', 'OK', 'Got it'])), { y: Math.round(this.FH * 0.8) })];
        steps.push(s);
      } else {
        const names = u.shuffle([this.skin.roles.player.name].concat(this.skin.spare.slice(0, 2)));
        const w = Math.min(150, this.W / 3 - 30), y = Math.round(this.FH * u.range(0.45, 0.7));
        steps.push({ type: 'button', choose: true, btns: names.map((n, i) => ({ x: Math.round(this.W / 2 + (i - (names.length - 1) / 2) * (w + 20) - w / 2), y, w, h: 54, label: n.toUpperCase(), color: this.skin.pal[n], value: n })) });
      }
    }
    const restart = { type: u.pick(['r', 'r', 'space', 'enter', 'click', 'button']) };
    if (restart.type === 'button') restart.btns = [Object.assign(btn(170, 50, u.pick(['Play again', 'RETRY', 'Restart'])), { y: Math.round(this.FH * 0.68) })];
    return { steps, restart, toMenu: u.chance(0.3) };
  }
  uiHit(s) {
    const P = this.in;
    if (s.type === 'space') return P.pressed.has('Space');
    if (s.type === 'enter') return P.pressed.has('Enter');
    if (s.type === 'r') return P.pressed.has('r');
    if (s.type === 'anykey') return P.pressed.size > 0 || P.clicks.length > 0;
    if (s.type === 'click') return P.clicks.some(c => c.b === 'left');
    for (const c of P.clicks) {
      const f = this.toFrame(c.px, c.py);
      for (const b of s.btns) if (f.x >= b.x && f.x <= b.x + b.w && f.y >= b.y && f.y <= b.y + b.h) { this.chosen = b.value; return true; }
    }
    return false;
  }
  uiAct(s) {                               // what a player does on this screen
    const P = this.in, key = { space: 'Space', enter: 'Enter', r: 'r', anykey: 'Space' }[s.type];
    if (key) return { keys: P.keys.has(key) ? [] : [key], pointer: null, buttons: [] };
    let x = this.W / 2, y = this.FH / 2;
    if (s.btns) { const b = s.btns[0]; x = b.x + b.w / 2; y = b.y + b.h / 2; }
    return { keys: [], pointer: [Math.round(this.bx + x * this.s), Math.round(this.by + y * this.s)], buttons: P.btn.has('left') ? [] : ['left'] };
  }
  uiText(s, again) {
    const verb = again || 'start';
    return { space: `Press SPACE to ${verb}`, enter: `Press ENTER to ${verb}`, r: `Press R to ${verb}`, anykey: `Press any key to ${verb}`, click: `Click to ${verb}`, button: '' }[s.type];
  }
  uiBrief(s, what) {
    return { space: `press Space`, enter: `press Enter`, r: `press R`, anykey: `press any key`, click: `click anywhere`, button: s.choose ? 'click one of the colours' : `click the ${s.btns && s.btns[0].label} button` }[s.type] + (what ? ' ' + what : '');
  }

  // -- runs
  newRun(preview) {
    if (!preview) this.runs++;
    this.r = new Rng(hash(`${this.family}:${this.seed}:run${this.sameLayout ? 1 : Math.max(1, this.runs)}`));
    this.score = 0; this.t = 0; this.cam = { x: 0, y: 0 }; this.st = {}; this.won = false; this.memo = {};
    this.parts = []; this.pops = [];
    this.fam.init(this);
  }
  play() { this.newRun(); this.set('playing'); }
  set(s) { this.state = s; this.stateT = 0; }
  end(won) { if (this.state !== 'playing') return; this.won = !!won; this.termT = 0; this.set('terminal'); }
  add(n, x, y) { this.score += n; if (x !== undefined) this.pop(x, y, (n > 0 ? '+' : '') + n); }

  // -- time
  advance(sub) {
    for (let i = 0; i < sub; i++) {
      this.clock++; this.stateT += PA.STEP;
      if (this.state === 'menu') {
        const s = this.flow.steps[this.step];
        if (this.uiHit(s)) {
          if (s.choose && this.chosen) { const p = this.skin.roles.player; p.color = this.skin.pal[this.chosen]; p.name = this.chosen; this.sprites = {}; }
          this.step++; this.stateT = 0;
          if (this.step >= this.flow.steps.length) this.play();
        }
      } else if (this.state === 'playing') {
        this.t += PA.STEP;
        this.fam.update(this, PA.STEP);
      } else {
        this.termT += PA.STEP;
        if (this.termT > 0.5 && this.uiHit(this.flow.restart)) {
          if (this.flow.toMenu) { this.step = 0; this.newRun(true); this.set('menu'); } else this.play();
        }
      }
      for (const p of this.parts) { p.x += p.vx * PA.STEP; p.y += p.vy * PA.STEP; p.t -= PA.STEP; }
      if (this.parts.length) this.parts = this.parts.filter(p => p.t > 0);
      for (const p of this.pops) { p.y -= 30 * PA.STEP; p.t -= PA.STEP; }
      if (this.pops.length) this.pops = this.pops.filter(p => p.t > 0);
      this.in.clear();
    }
  }
  burst(x, y, role, n = 9) {
    if (!this.skin.particles) return;
    const v = this.vis, color = this.skin.roles[role] ? this.skin.roles[role].color : role;
    for (let i = 0; i < n && this.parts.length < 160; i++) {
      const a = v.range(0, 6.283), q = v.range(40, 170);
      this.parts.push({ x, y, vx: Math.cos(a) * q, vy: Math.sin(a) * q, t: v.range(0.2, 0.5), color, r: v.range(2, 4) });
    }
  }
  pop(x, y, text) { if (this.skin.popups) this.pops.push({ x, y, text, t: 0.7 }); }

  // -- drawing helpers for families (c is in play or world coordinates)
  color(role) { return (this.skin.roles[role] || {}).color || role; }
  /** Draw a role's sprite centred on x, y. o: {angle, color, alpha, flash, style, shape} */
  spr(c, role, x, y, w, h = w, o = {}) {
    if (o.flash && Math.floor(this.clock / 5) % 2) return;
    const R = this.skin.roles[role], style = o.style || this.skin.style, color = o.color || R.color;
    c.save(); c.translate(x, y);
    if (o.angle) c.rotate(o.angle);
    if (o.alpha !== undefined) c.globalAlpha = o.alpha;
    if (style === 'pixel') {
      const key = role + color + (o.pat || '');
      let im = this.sprites[key];
      if (!im) {
        im = this.sprites[key] = document.createElement('canvas'); im.width = im.height = 8;
        const q = im.getContext('2d');
        for (let j = 0; j < 8; j++) for (let i = 0; i < 4; i++) {
          let v = R.pat[j * 4 + i];
          if (role === 'player' && (j === 3) && i === 2) v = 3;
          if (!v) continue;
          q.fillStyle = v === 1 ? color : v === 3 ? this.skin.bg : shade(color, this.skin.dark ? 0.62 : 1.5);
          q.fillRect(i, j, 1, 1); q.fillRect(7 - i, j, 1, 1);
        }
      }
      c.imageSmoothingEnabled = false;
      c.drawImage(im, -w * 0.55, -h * 0.55, w * 1.1, h * 1.1);
    } else if (style === 'glyph') {
      if (o.angle) c.rotate(-o.angle);
      c.fillStyle = color; c.font = `bold ${Math.round(Math.max(w, h) * 1.25)}px monospace`; c.textAlign = 'center'; c.textBaseline = 'middle';
      c.fillText(o.glyph || GLYPH[role], 0, role === 'pickup' ? h * 0.22 : h * 0.04);
    } else {
      shapePath(c, o.shape || R.shape, w, h);
      if (style === 'outline') { c.fillStyle = this.skin.bg; c.fill(); c.lineWidth = Math.max(2, w * 0.13); c.strokeStyle = color; c.lineJoin = 'round'; c.stroke(); }
      else { c.fillStyle = color; c.fill(); }
      if (role === 'player') { c.fillStyle = style === 'outline' ? color : this.skin.bg; const e = Math.max(1.5, w * 0.08); c.fillRect(-w * 0.17 - e / 2, -h * 0.08 - e, e * 1.3, e * 2); c.fillRect(w * 0.17 - e / 2, -h * 0.08 - e, e * 1.3, e * 2); }
    }
    c.restore();
  }
  block(c, x, y, w, h, color, hi) {        // walls, platforms, bricks: top-left corner
    const S = this.skin;
    c.fillStyle = color || S.wall; c.fillRect(x, y, w, h);
    if (S.style === 'pixel' || hi) { c.fillStyle = 'rgba(255,255,255,0.22)'; c.fillRect(x, y, w, Math.max(2, h * 0.12)); c.fillStyle = 'rgba(0,0,0,0.25)'; c.fillRect(x, y + h - Math.max(2, h * 0.12), w, Math.max(2, h * 0.12)); }
    else if (S.style === 'outline') { c.strokeStyle = S.wallHi; c.lineWidth = 2; c.strokeRect(x + 1, y + 1, w - 2, h - 2); }
  }
  text(c, str, x, y, size, o = {}) {
    c.font = `${o.bold === false ? '' : this.skin.bold}${Math.round(size)}px ${this.skin.font}`;
    if (o.max) while (size > 9 && c.measureText(str).width > o.max) { size *= 0.92; c.font = `${this.skin.bold}${Math.round(size)}px ${this.skin.font}`; }
    c.textAlign = o.align || 'left'; c.textBaseline = 'middle';
    if (o.halo) { c.lineWidth = Math.max(3, size * 0.2); c.lineJoin = 'round'; c.strokeStyle = this.skin.bg; c.strokeText(str, x, y); }
    c.fillStyle = o.color || this.skin.fg; c.fillText(str, x, y);
    return c.measureText(str).width;
  }
  button(c, b, o = {}) {                   // {x,y,w,h,label,color}, top-left corner
    const S = this.skin;
    c.fillStyle = o.off ? S.bg3 : b.color || S.fg; c.beginPath(); c.roundRect(b.x, b.y, b.w, b.h, 8); c.fill();
    if (o.sel) { c.lineWidth = 4; c.strokeStyle = this.color('goal'); c.stroke(); }
    this.text(c, b.label, b.x + b.w / 2, b.y + b.h / 2 + 1, Math.min(24, b.h * 0.46), { align: 'center', max: b.w - 12, color: o.off ? S.dim : b.color ? S.bg : S.inv });
  }
  describe(role, many = true, noun) {      // "yellow diamonds", for briefs
    const R = this.skin.roles[role], st = this.skin.style;
    if (st === 'glyph') return `${R.name} '${GLYPH[role]}' ${many ? 'symbols' : 'symbol'}`;
    const n = noun || (st === 'pixel' ? 'sprite' : R.shape);
    return `${R.name} ${many ? plural(n) : n}`;
  }
  moveText(axis) {
    const s = this.schemeName, lr = axis === 'x', ud = axis === 'y';
    if (s === 'arrows') return lr ? 'the Left and Right arrow keys' : ud ? 'the Up and Down arrow keys' : 'the arrow keys';
    if (s === 'wasd') return lr ? 'A and D' : ud ? 'W and S' : 'WASD';
    return lr ? 'the Left/Right arrow keys or A/D' : ud ? 'the Up/Down arrow keys or W/S' : 'WASD or the arrow keys';
  }

  // -- frame
  scoreText() {
    const h = this.hudCfg, v = Math.round(this.score);
    return h.fmt === 'colon' ? `${h.label}: ${v}` : h.fmt === 'plain' ? `${h.label} ${v}` : h.fmt === 'pad' ? `${h.label} ${String(v).padStart(5, '0')}` : `${v} ${h.label.toLowerCase()}`;
  }
  render(c, k = 1) {
    const S = this.skin, s = this.s;
    c.setTransform(k, 0, 0, k, 0, 0);
    c.globalAlpha = 1;
    c.fillStyle = S.page; c.fillRect(0, 0, this.vw, this.vh);
    c.save();
    c.translate(this.bx, this.by); c.scale(s, s);
    c.beginPath(); c.rect(0, 0, this.W, this.FH); c.clip();
    c.fillStyle = S.bg3; c.fillRect(0, 0, this.W, this.FH);
    c.save(); c.translate(0, (this.py - this.by) / s);
    c.beginPath(); c.rect(0, 0, this.W, this.H); c.clip();
    this.backdrop(c);
    if (this.state !== 'menu') {
      c.save(); c.translate(-this.cam.x, -this.cam.y);
      this.fam.draw(this, c);
      for (const p of this.parts) { c.globalAlpha = Math.min(1, p.t * 3); c.fillStyle = p.color; c.fillRect(p.x - p.r, p.y - p.r, p.r * 2, p.r * 2); }
      c.globalAlpha = 1;
      for (const p of this.pops) this.text(c, p.text, p.x, p.y - 18, 16, { align: 'center', halo: true });
      c.restore();
      if (this.fam.drawUI) this.fam.drawUI(this, c);
    }
    c.restore();
    this.hudBoxes = [];
    if (this.state !== 'menu') this.drawHud(c);
    if (this.state === 'menu') this.drawMenu(c);
    if (this.state === 'terminal') this.drawEnd(c);
    c.restore();
    if (this.border) { c.strokeStyle = S.dim; c.lineWidth = 2; c.strokeRect(this.bx - 1, this.by - 1, this.W * s + 2, this.FH * s + 2); }
  }
  backdrop(c) {
    const S = this.skin, W = this.W, H = this.H, t = this.clock / 60, cx = this.cam.x, cy = this.cam.y, m = (a, n) => ((a % n) + n) % n;
    if (S.backdrop === 'gradient') { const g = c.createLinearGradient(0, 0, 0, H); g.addColorStop(0, S.bg3); g.addColorStop(1, S.bg); c.fillStyle = g; } else c.fillStyle = S.bg;
    c.fillRect(0, 0, W, H);
    c.fillStyle = S.bg2;
    if (S.backdrop === 'grid') { for (let x = -m(cx, 40); x < W; x += 40) c.fillRect(x, 0, 1.5, H); for (let y = -m(cy, 40); y < H; y += 40) c.fillRect(0, y, W, 1.5); }
    if (S.backdrop === 'dots') for (let x = -m(cx, 36); x < W; x += 36) for (let y = -m(cy, 36); y < H; y += 36) c.fillRect(x, y, 4, 4);
    if (S.backdrop === 'stripes') for (let x = -m(cx, 80); x < W; x += 80) c.fillRect(x, 0, 40, H);
    if (S.backdrop === 'checker') { const q = 60, i0 = Math.floor(cx / q), j0 = Math.floor(cy / q); for (let i = i0; i * q - cx < W; i++) for (let j = j0; j * q - cy < H; j++) if ((i + j) & 1) c.fillRect(i * q - cx, j * q - cy, q, q); }
    if (S.distract === 'none') return;
    const d = new Rng(S.dseed); c.fillStyle = S.bg3;
    for (let i = 0; i < 12; i++) {
      const a = d.f(), b = d.f(), v = d.range(8, 30), r = d.range(6, 26);
      if (S.distract === 'bubbles') { c.beginPath(); c.arc(a * W + Math.sin(t + i) * 12 - cx * 0.2, m(b * H - v * t, H + 60) - 30, r, 0, 7); c.fill(); }
      if (S.distract === 'clouds') { const x = m(a * W + v * t - cx * 0.3, W + 160) - 80; c.beginPath(); c.ellipse(x, b * H, r * 2.6, r * 0.8, 0, 0, 7); c.fill(); }
      if (S.distract === 'stars') { c.globalAlpha = 0.4 + 0.6 * Math.abs(Math.sin(t * v * 0.1 + i)); c.fillRect(a * W, b * H, 4, 4); c.fillRect(b * W, a * H, 3, 3); c.globalAlpha = 1; }
      if (S.distract === 'beams' && i < 4) { c.save(); c.globalAlpha = 0.6; c.translate(m(a * W + v * t * 2, W + 200) - 100, 0); c.rotate(0.35); c.fillRect(0, -60, 14 + r, H * 1.6); c.restore(); }
    }
  }
  drawHud(c) {
    const h = this.hudCfg, W = this.W, y = this.strip ? this.stripY + this.strip / 2 : h.side === 'top' ? 22 : this.FH - 22, pad = 14;
    const extra = (this.fam.hud ? this.fam.hud(this) : []).map(([k, v]) => v === '' ? k : `${k}: ${v}`).join('   ');
    const put = (str, align, size, isScore) => {
      const x = align === 'left' ? pad : align === 'right' ? W - pad : W / 2;
      c.font = `${this.skin.bold}${size}px ${this.skin.font}`;
      const w = Math.min(c.measureText(str).width, W * 0.62), x0 = align === 'left' ? x : align === 'right' ? x - w : x - w / 2;
      if (!this.strip) { c.globalAlpha = 0.72; c.fillStyle = this.skin.bg; c.fillRect(x0 - 6, y - size * 0.75, w + 12, size * 1.5); c.globalAlpha = 1; }
      this.text(c, str, x, y, size, { align, max: W * 0.62 });
      this.hudBoxes.push({ cls: 'hud', name: isScore ? 'score' : 'status', text: str, x: x0, y: y - size * 0.6, w, h: size * 1.2 });
    };
    let align = h.align, small = Math.min(h.size, 19);
    if (align === 'center' && extra) {      // no room for a centred score beside a long status line
      c.font = `${this.skin.bold}${small}px ${this.skin.font}`; const w = c.measureText(extra).width;
      c.font = `${this.skin.bold}${h.size}px ${this.skin.font}`; if (c.measureText(this.scoreText()).width / 2 + w + pad + 30 > W / 2) align = 'left';
    }
    put(this.scoreText(), align, h.size, true);
    if (extra) put(extra, align === 'right' ? 'left' : 'right', small, false);
  }
  drawMenu(c) {
    const s = this.flow.steps[this.step], W = this.W, H = this.FH;
    if (s.title) {
      this.text(c, this.title, W / 2, H * 0.24, Math.min(58, W * 0.085), { align: 'center', max: W * 0.92, color: this.color('goal'), halo: true });
      this.spr(c, 'player', W / 2, H * 0.39, 40);
    } else if (s.tutorial) {
      this.text(c, 'HOW TO PLAY', W / 2, H * 0.16, 32, { align: 'center' });
      this.wrap(c, this.fam.brief(this).controls, W * 0.1, H * 0.3, W * 0.8, 20);
    } else this.text(c, 'Choose your colour', W / 2, H * 0.28, 32, { align: 'center' });
    const msg = this.uiText(s, s.tutorial ? 'continue' : 'start');
    if (msg && (Math.floor(this.stateT * 1.6) % 4 !== 3)) this.text(c, msg, W / 2, H * (s.tutorial ? 0.86 : 0.62), 25, { align: 'center', halo: true, max: W * 0.9 });
    for (const b of s.btns || []) this.button(c, b);
  }
  wrap(c, str, x, y, w, size) {
    c.font = `${size}px ${this.skin.font}`;
    let line = '';
    for (const word of str.split(' ')) {
      if (c.measureText(line + word).width > w) { this.text(c, line, x, y, size, { bold: false }); y += size * 1.5; line = ''; c.font = `${size}px ${this.skin.font}`; }
      line += word + ' ';
    }
    this.text(c, line, x, y, size, { bold: false });
  }
  drawEnd(c) {
    const W = this.W, H = this.FH;
    c.globalAlpha = 0.9; c.fillStyle = this.skin.bg; c.fillRect(0, H * 0.24, W, H * 0.56); c.globalAlpha = 1;
    this.text(c, this.won ? this.winText : this.gameOverText, W / 2, H * 0.36, Math.min(50, W * 0.08), { align: 'center', max: W * 0.9 });
    this.text(c, `Final ${this.scoreText()}`, W / 2, H * 0.48, 24, { align: 'center', max: W * 0.9 });
    const msg = this.uiText(this.flow.restart, 'play again');
    if (msg) this.text(c, msg, W / 2, H * 0.62, 23, { align: 'center', max: W * 0.9 });
    for (const b of this.flow.restart.btns || []) this.button(c, b);
  }

  // -- ground truth
  objects() {
    const out = [], s = this.s;
    const put = (cls, x, y, w, h, vx, vy, extra, x0, y0, x1, y1) => {
      const a = Math.max(x, x0), b = Math.max(y, y0), c = Math.min(x + w, x1), d = Math.min(y + h, y1);
      if (c - a < 2 || d - b < 2) return;       // outside the visible play area
      const q = v => Math.round(v * 10) / 10;
      out.push(Object.assign({ cls, x: q(a), y: q(b), w: q(c - a), h: q(d - b), vx: q(vx || 0), vy: q(vy || 0) }, extra));
    };
    const X0 = Math.max(0, this.bx), Y0 = Math.max(0, this.by), X1 = Math.min(this.vw, this.bx + this.W * s), Y1 = Math.min(this.vh, this.by + this.FH * s);
    if (this.state !== 'menu') for (const o of this.fam.objects(this)) {      // x, y is the centre, world coordinates unless ui
      const cx = o.ui ? 0 : this.cam.x, cy = o.ui ? 0 : this.cam.y, e = {};
      if (o.name) e.name = o.name; if (o.text) e.text = o.text;
      put(o.cls, this.bx + (o.x - o.w / 2 - cx) * s, this.py + (o.y - o.h / 2 - cy) * s, o.w * s, o.h * s, (o.vx || 0) * s, (o.vy || 0) * s, e,
        X0, Math.max(0, this.py), X1, Math.min(this.vh, this.py + this.H * s));
    }
    const ui = this.state === 'menu' ? this.flow.steps[this.step].btns : this.state === 'terminal' ? this.flow.restart.btns : null;
    for (const b of ui || []) put('ui_button', this.bx + b.x * s, this.by + b.y * s, b.w * s, b.h * s, 0, 0, { text: b.label }, X0, Y0, X1, Y1);
    for (const b of this.hudBoxes) put('hud', this.bx + b.x * s, this.by + b.y * s, b.w * s, b.h * s, 0, 0, { name: b.name, text: b.text }, X0, Y0, X1, Y1);
    return out;
  }
  /** Families answer {hold:[actions], tap:[actions], keys:[], at:[x,y] play coords, click:bool, down:bool}. */
  oracle() {
    if (this.state === 'menu') return this.uiAct(this.flow.steps[this.step]);
    if (this.state === 'terminal') return this.termT < 0.5 ? { keys: [], pointer: null, buttons: [] } : this.uiAct(this.flow.restart);
    const a = (this.fam.oracle ? this.fam.oracle(this) : null) || {}, keys = new Set(a.keys || []);
    for (const n of a.hold || []) keys.add(this.map[n][0]);
    for (const n of a.tap || []) if (!this.held(n)) keys.add(this.map[n][0]);
    const buttons = a.down || (a.click && !this.mdown()) ? ['left'] : [];
    let pointer = null;
    if (a.at) pointer = [clamp(Math.round(this.bx + a.at[0] * this.s), 0, this.vw - 1), clamp(Math.round(this.py + a.at[1] * this.s), 0, this.vh - 1)];
    return { keys: [...keys], pointer, buttons };
  }
  brief() {
    const b = this.fam.brief(this), st = this.flow.steps, rs = this.flow.restart;
    const cap = x => x[0].toUpperCase() + x.slice(1);
    let start = cap(this.uiBrief(st[0], 'to start'));
    if (st[1]) start += `, then ${this.uiBrief(st[1])}` + (st[1].tutorial ? ' to leave the instructions' : '');
    const again = this.flow.toMenu ? `When a run ends, ${this.uiBrief(rs)} to return to the start screen.` : `When a run ends, ${this.uiBrief(rs)} to play again.`;
    return { title: this.title, genre: this.fam.genre, description: b.description, controls: `${start}. ${b.controls} ${again}`, reference: this.opt.reference === undefined ? null : this.opt.reference };
  }
  info(flags = {}) {
    const o = { score: this.score, state: this.state, t: this.t, runs: this.runs, viewport: [this.vw, this.vh] };
    if (flags.objects !== false) o.objects = this.objects();
    if (flags.oracle !== false) o.oracle = this.oracle();
    return o;
  }
  /** Make the held input exactly {keys, pointer, buttons}, as DOM events would. */
  apply(a) {
    const P = this.in, want = new Set((a.keys || []).map(canonKey)), wb = new Set(a.buttons || []);
    for (const k of [...P.keys]) if (!want.has(k)) P.key(k, false);
    for (const b of [...P.btn]) if (!wb.has(b)) P.button(b, false);
    if (a.pointer) P.move(a.pointer[0], a.pointer[1]);
    for (const k of want) if (!P.keys.has(k)) P.key(k, true);
    for (const b of wb) if (!P.btn.has(b)) P.button(b, true);
  }
}
PA.Game = Game;

function shade(hex, k) {
  const n = parseInt(hex.slice(1), 16), f = v => clamp(Math.round(k <= 1 ? v * k : v + (255 - v) * (k - 1)), 0, 255);
  return `rgb(${f(n >> 16)},${f((n >> 8) & 255)},${f(n & 255)})`;
}
PA.shade = shade;
function shapePath(c, shape, w, h) {
  const a = w / 2, b = h / 2;
  c.beginPath();
  if (shape === 'circle') c.ellipse(0, 0, a, b, 0, 0, 7);
  else if (shape === 'square') c.rect(-a, -b, w, h);
  else if (shape === 'triangle') { c.moveTo(0, -b); c.lineTo(a, b); c.lineTo(-a, b); }
  else if (shape === 'diamond') { c.moveTo(0, -b); c.lineTo(a, 0); c.lineTo(0, b); c.lineTo(-a, 0); }
  else if (shape === 'hexagon') for (let i = 0; i < 6; i++) c.lineTo(a * Math.cos(i * Math.PI / 3), b * Math.sin(i * Math.PI / 3));
  else if (shape === 'star') for (let i = 0; i < 10; i++) { const q = i & 1 ? 0.48 : 1.05; c.lineTo(a * q * Math.sin(i * Math.PI / 5), -b * q * Math.cos(i * Math.PI / 5)); }
  else { const t = 0.36; c.rect(-a, -b * t, w, h * t); c.rect(-a * t, -b, w * t, h); }
  if (shape !== 'cross') c.closePath();
}
PA.shapePath = shapePath; PA.SHAPES = SHAPES;

// ------------------------------------------------------------------ helpers for scripted players
/** Pick one of 9 directions: towards target, keeping clear of moving threats {x,y,vx,vy,r}. */
PA.steer = function (p, speed, r, threats, target, B, o = {}) {
  let best = null, bv = -1e9;
  const T = [0.1, 0.2, 0.3, 0.45, 0.6, 0.8];
  for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) {
    const n = Math.hypot(dx, dy) || 1, vx = dx / n * speed, vy = dy / n * speed;
    let v = 0;
    if (target) {                           // closest approach during the next 0.2 s: passing over it is enough
      let q = 1e9; for (const t of [0.05, 0.1, 0.15, 0.2]) q = Math.min(q, Math.hypot(target[0] - p.x - vx * t, target[1] - p.y - vy * t)); v -= q * (o.pull || 1.6);
    }
    for (const t of T) {
      const x = clamp(p.x + vx * t, B[0] + r, B[2] - r), y = clamp(p.y + vy * t, B[1] + r, B[3] - r);
      for (const e of threats) {
        const gap = Math.hypot(e.x + e.vx * t - x, e.y + e.vy * t - y) - r - e.r;
        const m = o.margin || 26;
        if (gap < 0) v -= 900 * (1.1 - t); else if (gap < m) v -= (m - gap) * 9 * (1.1 - t);
      }
      if (t === 0.8 && o.centre) v -= Math.hypot((B[0] + B[2]) / 2 - x, (B[1] + B[3]) / 2 - y) * o.centre;
    }
    if (v > bv + 1e-6) { bv = v; best = [dx, dy]; }
  }
  const h = [];
  if (best[0] < 0) h.push('left'); if (best[0] > 0) h.push('right'); if (best[1] < 0) h.push('up'); if (best[1] > 0) h.push('down');
  return h;
};
/** Shortest path on a grid. free(x,y) says walkable, goal(x,y) says done. Returns [[x,y],...] without the start, or null. */
PA.bfs = function (sx, sy, w, h, free, goal, o = {}) {
  const prev = new Int32Array(w * h).fill(-2), q = [sy * w + sx]; prev[q[0]] = -1;
  for (let i = 0; i < q.length; i++) {
    const k = q[i], x = k % w, y = (k - x) / w;
    if (goal(x, y) && !(o.move && i === 0)) { const out = []; let j = k; while (prev[j] !== -1) { out.push([j % w, Math.floor(j / w)]); j = prev[j]; } return out.reverse(); }
    for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
      let a = x + dx, b = y + dy;
      if (o.wrap) { a = (a + w) % w; b = (b + h) % h; }
      if (a < 0 || b < 0 || a >= w || b >= h || prev[b * w + a] !== -2 || !free(a, b)) continue;
      prev[b * w + a] = k; q.push(b * w + a);
    }
  }
  return null;
};
PA.dirName = (dx, dy) => dx < 0 ? 'left' : dx > 0 ? 'right' : dy < 0 ? 'up' : 'down';

// ------------------------------------------------------------------ page driver (harness, browser)
PA.boot = function (cfg) {
  cfg = cfg || window.PA_CONFIG;
  const canvas = document.createElement('canvas'), c = canvas.getContext('2d');
  canvas.style.cssText = 'display:block;position:fixed;left:0;top:0';
  document.body.appendChild(canvas);
  const g = window.__paGame = new Game(cfg.family, cfg.seed, { vw: innerWidth, vh: innerHeight, reference: cfg.reference });
  document.title = g.title;
  const size = () => { canvas.width = innerWidth; canvas.height = innerHeight; g.layout(innerWidth, innerHeight); };
  size(); addEventListener('resize', size);
  const P = g.in, B = ['left', 'middle', 'right'];
  addEventListener('keydown', e => { if (/^(Arrow|Tab| $)/.test(e.key)) e.preventDefault(); if (!e.repeat) P.key(e.key, true); });
  addEventListener('keyup', e => P.key(e.key, false));
  addEventListener('mousemove', e => P.move(e.clientX, e.clientY));
  addEventListener('mousedown', e => { P.move(e.clientX, e.clientY); P.button(B[e.button], true); });
  addEventListener('mouseup', e => { P.move(e.clientX, e.clientY); P.button(B[e.button], false); });
  addEventListener('blur', () => { P.keys.clear(); P.btn.clear(); });
  addEventListener('contextmenu', e => e.preventDefault());
  let t0 = null, done = 0;
  const publish = () => { window.__ggaScore = g.score; window.__ggaState = g.state; };
  const frame = now => {
    if (t0 === null) t0 = now;
    const due = Math.floor((now - t0) * 60 / 1000 + 1e-3);
    if (due - done > 30) done = due - 30;          // a stall is not caught up beyond half a second
    if (due > done) { g.advance(due - done); done = due; }
    g.render(c); publish();
    requestAnimationFrame(frame);
  };
  window.__ggaObjects = () => g.objects();
  window.__ggaOracle = () => g.oracle();
  window.__ggaBrief = g.brief();
  publish(); g.render(c); requestAnimationFrame(frame);
  return g;
};

// ------------------------------------------------------------------ stepped driver (src/procarcade/env.py)
const V = [];
function shot(e) {
  e.g.render(e.c, e.k);
  return runs(new Uint32Array(e.c.getImageData(0, 0, e.w, e.h).data.buffer));
}
/** Run-length code of the pixels as one array: all values, then all lengths. Flat art shrinks 10 to 100 times. */
function runs(d) {
  const n = d.length, v = new Uint32Array(n), l = new Uint32Array(n); let k = 0;
  for (let i = 0; i < n;) { const c = d[i], s = i++; while (i < n && d[i] === c) i++; v[k] = c; l[k++] = i - s; }
  const out = new Uint32Array(2 * k); out.set(v.subarray(0, k)); out.set(l.subarray(0, k), k); return out;
}
/** Pictures go to Python in one POST: the automation protocol would carry them as text. */
async function send(px, url) {
  if (px.length) await fetch(url, { method: 'POST', mode: 'no-cors', body: new Blob(px) });
}
/** jobs: [{i, family, seed, w, h}] (w, h: image size; 0 = the variant's own viewport) */
PA.vecReset = async function (jobs, flags = {}) {
  const px = [], infos = jobs.map(j => {
    const g = new Game(j.family, j.seed, { reference: j.reference }), [vw, vh] = g.viewport;
    const w = j.w || vw, h = j.h || vh;
    let e = V[j.i];
    if (!e || e.w !== w || e.h !== h) {
      const cv = typeof OffscreenCanvas !== 'undefined' ? new OffscreenCanvas(w, h) : Object.assign(document.createElement('canvas'), { width: w, height: h });
      e = { c: cv.getContext('2d', { willReadFrequently: true, alpha: false }), w, h };
    }
    e = V[j.i] = { c: e.c, w, h, g, k: 1 };
    e.k = Math.min(w / vw, h / vh);
    if (w / vw !== h / vh) { g.layout(w / e.k, h / e.k); }     // another aspect ratio: laid out again, as a resized window
    if (flags.pixels !== false) px.push(shot(e)); else g.render(e.c, e.k);
    return Object.assign(g.info(flags), { image: [w, h], brief: g.brief(), cfg: flags.cfg ? g.cfg : undefined });
  });
  await send(px, flags.url);
  return { infos, runs: px.map(d => d.length / 2) };
};
/** acts: [{i, keys, pointer, buttons}] or {i, oracle: true}; frames are 20 fps frames */
PA.vecStep = async function (acts, frames, flags = {}) {
  const px = [], infos = acts.map(a => {
    const e = V[a.i], g = e.g;
    g.apply(a.oracle ? g.oracle() : a);
    g.advance(frames * PA.SUB);
    if (flags.pixels !== false) px.push(shot(e));
    return g.info(flags);
  });
  await send(px, flags.url);
  return { infos, runs: px.map(d => d.length / 2) };
};
PA.vecState = (i, flags) => V[i].g.info(flags);
/** A whole episode without pictures: policy 'oracle' | 'idle' | 'random'. Best current-run score, as the harness counts it. */
PA.rollout = function (family, seed, policy, seconds, every = 4, rseed = 0) {
  const g = new Game(family, seed), R = new Rng(hash(`policy:${family}:${seed}:${rseed}`));
  const KEYS = [...new Set(['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Space', 'w', 'a', 's', 'd'].concat(...Object.values(g.map)))];
  let best = 0, first = null, bestRuns = [];
  for (let f = 0; f < seconds * 20; f += every) {
    let a;
    if (policy === 'oracle' || g.state !== 'playing') a = g.oracle();
    else if (policy === 'idle') a = {};
    else {
      const q = R.f();
      a = { keys: q < 0.7 ? [R.pick(KEYS)] : [], pointer: R.chance(0.5) ? [R.int(0, g.vw - 1), R.int(0, g.vh - 1)] : null, buttons: R.chance(0.35) ? ['left'] : [] };
    }
    const was = g.state; g.apply(a);
    for (let k = 0; k < every; k++) { g.advance(PA.SUB); if (g.score > best) best = g.score; }
    if (was === 'playing' && g.state === 'terminal') { if (first === null) first = g.score; bestRuns.push(Math.round(g.score)); }
  }
  return { best, first: first === null ? g.score : first, runs: g.runs, ends: bestRuns.slice(0, 20), state: g.state };
};
})();
