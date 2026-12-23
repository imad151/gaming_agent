"""SemSim: thousands of randomised abstract arcade games in parallel on the GPU.

A "game" is a player box plus up to 24 role-labelled boxes on the 0-999 grid: exactly what the play-time
agent knows after the coach has labelled colours. Player dynamics, object motion, density, action delay
and perception errors are drawn per game, so a policy has to cope with games it has not seen.
"""
from __future__ import annotations

import math

import torch

from apex.nets import ACTIONS, K, featurize

GOOD, BAD, SHOOT, SOLID, GOAL = range(5)
STATIC, LINEAR, BOUNCE, HOMING, FALL, WAVE = range(6)


class SemSim:
    def __init__(self, n: int, device="cuda", seed: int = 0, run_ticks: int = 150, noise: bool = True):
        self.n, self.dev, self.run_ticks, self.noise = n, device, run_ticks, noise
        self.gen = torch.Generator(device=device).manual_seed(seed)
        self.dirs = torch.tensor(ACTIONS, dtype=torch.float32, device=device)
        z = lambda *s, dt=torch.float32: torch.zeros(n, *s, device=device, dtype=dt)
        self.me, self.obj = z(6), z(K, 6)
        self.role, self.motion, self.valid = z(K, dt=torch.long), z(K, dt=torch.long), z(K, dt=torch.bool)
        self.phase, self.pace = z(K), z(K)
        self.speed, self.inertia, self.mode, self.fires = z(2), z(), z(dt=torch.long), z()
        self.delay, self.edge = z(), z(dt=torch.long)
        self.queue, self.last, self.hist, self.prev_seen = z(2), z(2), z(8), z(2)
        self.tick, self.points = z(dt=torch.long), z()
        self.est_v, self.est_p = z(K, 2), z(K, 2)
        self.reset(torch.ones(n, dtype=torch.bool, device=device))

    def u(self, *s, lo=0.0, hi=1.0):
        return lo + (hi - lo) * torch.rand(*s, generator=self.gen, device=self.dev)

    def reset(self, m: torch.Tensor):
        """New random games where m is true."""
        k = int(m.sum())
        if not k:
            return
        size = self.u(k, 2, lo=18, hi=70)
        self.mode[m] = torch.randint(0, 4, (k,), generator=self.gen, device=self.dev)
        pos = self.u(k, 2, lo=150, hi=850)
        pos[:, 1] = torch.where(self.mode[m] == 0, self.u(k, lo=800, hi=930), pos[:, 1])       # left-right: near the bottom
        pos[:, 0] = torch.where(self.mode[m] == 1, self.u(k, lo=70, hi=250), pos[:, 0])
        self.me[m] = torch.cat([pos, torch.zeros(k, 2, device=self.dev), size], 1)
        s = self.u(k, lo=math.log(150), hi=math.log(900)).exp()
        self.speed[m] = s[:, None].repeat(1, 2)
        self.inertia[m] = torch.where(self.u(k) < 0.6, torch.zeros(k, device=self.dev), self.u(k, lo=0.3, hi=0.92))
        self.fires[m] = (self.u(k) < 0.35).float()
        self.delay[m] = torch.where(self.u(k) < 0.7, 0.0, self.u(k, lo=0.0, hi=0.4))
        count = self.u(k, lo=2, hi=K + 1)
        self.valid[m] = torch.arange(K, device=self.dev)[None] < count[:, None]
        mix = torch.stack([self.u(k, lo=.1, hi=1), self.u(k, lo=.1, hi=1.4), self.u(k) * self.fires[m] * 1.5,
                           (self.u(k) < 0.3) * self.u(k) * 0.5, (self.u(k) < 0.2) * 0.1], 1)
        self.role[m] = torch.multinomial(mix, K, replacement=True, generator=self.gen)
        style = self.u(k, 5, 6, lo=0.0, hi=1.0) ** 4 + 0.01                                    # motion mix per role
        mo = torch.multinomial(style.reshape(-1, 6), K, replacement=True, generator=self.gen).reshape(k, 5, K)
        mo = mo.gather(1, self.role[m][:, None]).squeeze(1)
        mo = torch.where((self.role[m] == SOLID) | (self.role[m] == GOAL), STATIC, mo)
        mo = torch.where((self.role[m] == GOOD) & (mo == HOMING), FALL, mo)
        self.motion[m] = mo
        self.pace[m] = self.u(k, 1, lo=60, hi=520) * self.u(k, K, lo=0.6, hi=1.4)
        self.phase[m] = self.u(k, K, lo=0, hi=6.28)
        self.edge[m] = torch.randint(0, 4, (k,), generator=self.gen, device=self.dev)
        self.obj[m, :, 4:6] = (self.u(k, 5, 2, lo=14, hi=90).gather(1, self.role[m][..., None].expand(-1, -1, 2))
                               * self.u(k, K, 2, lo=0.8, hi=1.25))
        full = torch.zeros(self.n, K, dtype=torch.bool, device=self.dev)
        full[m] = True
        self.spawn(full, anywhere=True)
        for t in (self.queue, self.last, self.hist, self.est_v):
            t[m] = 0
        self.prev_seen[m] = self.me[m, :2]
        self.est_p[m] = self.obj[m, :, :2]
        self.tick[m], self.points[m] = 0, 0

    def spawn(self, m: torch.Tensor, anywhere=False):
        """Places objects where m (n, K) is true; never on top of the player."""
        p = self.u(self.n, K, 2, lo=40, hi=960)
        mo, e = self.motion, self.edge[:, None].expand(-1, K)
        mover = (mo == LINEAR) | (mo == HOMING) | (mo == WAVE)
        if not anywhere:
            x, y = p[..., 0], p[..., 1]
            x = torch.where(mover & (e == 0), 1030.0, torch.where(mover & (e == 1), -30.0, x))
            y = torch.where(mover & (e == 2), -30.0, torch.where(mover & (e == 3), 1030.0, y))
            y = torch.where(mo == FALL, -30.0, y)
            p = torch.stack([x, y], -1)
        near = (p - self.me[:, None, :2]).abs().amax(-1) < 190
        q = p.clone()
        q[..., 0] = (p[..., 0] + 500) % 1000
        p = torch.where((near & (anywhere | (mo == STATIC) | (mo == BOUNCE)))[..., None], q, p)
        a = self.phase + self.tick[:, None] * 0.7
        vx = torch.where(mover, torch.where(e == 0, -1.0, torch.where(e == 1, 1.0, 0.25 * a.cos())), a.cos())
        vy = torch.where(mover, torch.where(e == 2, 1.0, torch.where(e == 3, -1.0, 0.25 * a.sin())), a.sin())
        vx, vy = torch.where(mo == FALL, 0.12 * a.cos(), vx), torch.where(mo == FALL, 1.0, vy)
        v = torch.stack([vx, vy], -1) * self.pace[..., None] * (mo != STATIC)[..., None]
        self.obj[..., :2] = torch.where(m[..., None], p, self.obj[..., :2])
        self.obj[..., 2:4] = torch.where(m[..., None], v, self.obj[..., 2:4])

    def observe(self):
        """What a 5 Hz tracker would report: jitter, dropped objects, estimated velocities, rare wrong roles."""
        o = self.obj.clone()
        valid = self.valid & (o[..., 0] > -20) & (o[..., 0] < 1020) & (o[..., 1] > -20) & (o[..., 1] < 1020)
        role = self.role
        me = self.me.clone()
        if self.noise:
            seen = o[..., :2] + 3.0 * torch.randn(self.n, K, 2, generator=self.gen, device=self.dev)
            jump = (seen - self.est_p).abs().amax(-1) > 260
            v = (seen - self.est_p) / 0.2
            self.est_v = torch.where(jump[..., None], torch.zeros_like(v), 0.65 * v + 0.35 * self.est_v)
            self.est_p = seen
            o = torch.cat([seen, self.est_v, o[..., 4:6]], -1)
            valid = valid & (self.u(self.n, K) > 0.05)
            role = torch.where(self.u(self.n, K) < 0.01, torch.randint(0, 4, role.shape, generator=self.gen, device=self.dev), role)
            me[:, :2] += 2.0 * torch.randn(self.n, 2, generator=self.gen, device=self.dev)
        self.raw = (me, o, role, valid)
        return (*featurize(me, o, role, valid, self.speed, self.mode, self.fires, self.last, self.hist), valid, self.mode)

    def step(self, action: torch.Tensor):
        """One 0.2 s grid point. Returns reward, done (run over: hit something bad, or time is up)."""
        want = self.dirs[action]
        late = self.u(self.n) < self.delay                      # this reply missed its grid point
        applied = torch.where(late[:, None], self.queue, want)  # (the sim's own one-tick delay follows)
        cmd, self.queue = self.queue, applied
        reward = torch.zeros(self.n, device=self.dev)
        hit_bad = torch.zeros(self.n, dtype=torch.bool, device=self.dev)
        diag = torch.where(cmd.abs().sum(1) > 1, math.sqrt(0.5), 1.0)
        target = cmd * self.speed * diag[:, None]
        a = self.inertia[:, None]
        half = self.me[:, 4:6] / 2
        taken = torch.zeros(self.n, K, dtype=torch.bool, device=self.dev)       # respawned once, after the substeps
        for sub in range(3):
            dt = 0.2 / 3
            old = self.me[:, :2].clone()
            self.me[:, 2:4] = a * self.me[:, 2:4] + (1 - a) * target
            new = (old + self.me[:, 2:4] * dt)
            new = torch.minimum(torch.maximum(new, half), 1000 - half)
            o = self.obj
            mo = self.motion
            to_me = self.me[:, None, :2] - o[..., :2]
            home = to_me / to_me.norm(dim=-1, keepdim=True).clamp(min=1) * self.pace[..., None] * 0.7
            v = torch.where((mo == HOMING)[..., None], 0.93 * o[..., 2:4] + 0.07 * home, o[..., 2:4])
            wob = torch.zeros_like(v)
            wob[..., 1] = 150 * torch.sin(self.phase + (self.tick[:, None] * 3 + sub) * 0.33)
            p = o[..., :2] + (v + wob * (mo == WAVE)[..., None]) * dt
            flip = (mo == BOUNCE)[..., None] & ((p < 20) & (v < 0) | (p > 980) & (v > 0))
            v = torch.where(flip, -v, v)
            self.obj = o = torch.cat([p, v, o[..., 4:6]], -1)
            touch = lambda c: (((c[:, None] - o[..., :2]).abs() - half[:, None] - o[..., 4:6] / 2).amax(-1) < 0) & self.valid & ~taken
            block = (touch(new) & (self.role == SOLID)).any(1) & ~(touch(old) & (self.role == SOLID)).any(1)
            new = torch.where(block[:, None], old, new)
            self.me[:, :2] = new
            t = touch(new)
            got = t & ((self.role == GOOD) | (self.role == GOAL))
            reward += got.sum(1).float() * 1.0 + (t & (self.role == GOAL)).sum(1) * 1.0
            hit_bad |= (t & ((self.role == BAD) | (self.role == SHOOT))).any(1)
            taken = taken | got
        # straight shots: up for left-right / free movement, right for up-down
        side = self.mode == 1
        ax = torch.where(side, 1, 0)
        o = self.obj
        off = (o[..., :2] - self.me[:, None, :2])
        across = off.gather(2, ax[:, None, None].expand(-1, K, 1)).squeeze(2)
        along = off.gather(2, (1 - ax)[:, None, None].expand(-1, K, 1)).squeeze(2) * torch.where(side, 1.0, -1.0)[:, None]
        lined = (across.abs() < o[..., 4] / 2 + 8) & (along > 0) & (self.role == SHOOT) & self.valid & (self.fires > 0)[:, None]
        lined &= (o[..., :2] > 0).all(-1) & (o[..., :2] < 1000).all(-1)
        first = torch.where(lined, along, 1e9).argmin(1)
        shot = torch.zeros_like(lined).scatter(1, first[:, None], True) & lined & (self.tick % 2 == 0)[:, None]
        reward += shot.sum(1).float()
        out = ((o[..., :2] < -80) | (o[..., :2] > 1080)).any(-1)
        self.spawn(out | shot | taken)
        self.points += reward
        self.tick += 1
        disp = (self.me[:, :2] - self.prev_seen) / 100.0
        self.prev_seen = self.me[:, :2].clone()
        self.hist = torch.cat([self.hist[:, 4:], want, disp], 1)
        self.last = want
        reward = reward - 4.0 * hit_bad.float() + 0.005
        done = hit_bad | (self.tick >= self.run_ticks)
        info = {"points": self.points.clone(), "died": hit_bad, "ticks": self.tick.clone()}
        self.reset(done)
        return reward, done, info


@torch.no_grad()
def teacher(env: SemSim, chunk: int = 1024) -> torch.Tensor:
    """apex.mpc.plan_move batched on the GPU, using the simulator's TRUE state (no noise): the expert
    whose actions warm-start the policy."""
    from apex.nets import mode_mask
    D = env.dirs
    n9 = len(ACTIONS)
    first, second = torch.arange(n9, device=env.dev).repeat_interleave(n9), torch.arange(n9, device=env.dev).repeat(n9)
    ts = torch.arange(1, 14, device=env.dev) * 0.1
    allowed = mode_mask(env.dev)
    out = []
    for i in range(0, env.n, chunk):
        s = slice(i, i + chunk)
        me, o, role, valid, sp, q = env.me[s], env.obj[s], env.role[s], env.valid[s], env.speed[s], env.queue[s]
        ok = allowed[env.mode[s]]
        V = D[None] * torch.where(D.abs().sum(1) > 1, math.sqrt(.5), 1.0)[None, :, None] * sp[:, None]      # B 9 2
        p0 = me[:, :2] + q * sp * 0.2
        P = (p0[:, None, None] + V[:, first][:, :, None] * ts.clamp(max=0.3)[None, None, :, None]
             + V[:, second][:, :, None] * (ts - 0.3).clamp(min=0)[None, None, :, None])                      # B 81 T 2
        wall = ((8 - P).clamp(min=0) + (P - 992).clamp(min=0)).sum(-1).amax(-1)
        P = P.clamp(5, 995)
        t = ts + 0.2
        op = o[:, None, None, :, :2] + o[:, None, None, :, 2:4] * t[None, None, :, None, None]               # B 1 T K 2
        d = P[:, :, :, None] - op
        gap = (d.abs() - o[:, None, None, :, 4:6] / 2 - me[:, None, None, None, 4:6] / 2).amax(-1)           # B 81 T K
        w = (-0.9 * ts).exp()[None, None, :, None]
        bad = (valid & ((role == BAD) | (role == SHOOT)))[:, None].float()
        seek = valid & ((role == GOOD) | (role == GOAL))
        val = -0.02 * wall - 0.001 * (D[first][None] - q[:, None]).abs().sum(-1)
        val = val - (12.0 * ((14 - gap) / 14).clamp(0, 1).square().mul(w).amax(2) * bad).sum(-1)
        val = val - (0.5 * ((-gap.clamp(min=0) / 60).exp() * w).mean(2) * bad).sum(-1)
        solid = (valid & (role == SOLID))[:, None].float()
        val = val - 1.5 * ((gap < -2).float().mean(2) * solid).amax(-1)
        hit = gap < 0
        when = torch.where(hit.any(2), hit.float().argmax(2) * 0.1, 1e3)
        g = seek[:, None].float()
        val = val + 3.0 * ((-0.5 * when).exp() * g).amax(-1) + 1.2 * ((-d[:, :, -1].norm(dim=-1) / 350).exp() * g).amax(-1)
        aim = valid & (role == SHOOT) & (env.fires[s] > 0)[:, None]                       # line up with a target
        ax = torch.where(env.mode[s] == 1, 1, 0)[:, None, None, None].expand(-1, 81, K, 1)
        off = d[:, :, 4].gather(3, ax)[..., 0].abs()
        val = val + 1.0 * ((-off / 120).exp() * aim[:, None].float()).amax(-1)
        val = val.masked_fill(~(ok[:, first] & ok[:, second]), -1e9)
        out.append(first[val.argmax(1)])
    return torch.cat(out)
