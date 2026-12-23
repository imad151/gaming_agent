"""Reflex policy in SemSim: imitate the batched planner first (DAgger), then improve on it with PPO.
The planner used at play time (apex.mpc) is the baseline this network has to beat.

  python train/train_reflex_ppo.py --steps 600e6 --envs 8192 --out models/reflex.pt      # about an hour on a 5090 (estimate)
  python train/train_reflex_ppo.py --smoke
  python train/train_reflex_ppo.py --eval models/reflex.pt --mpc
"""
import argparse
import json
import time
from pathlib import Path

import torch

from semsim import SemSim, teacher
from apex.nets import OBJ_ROLES, ReflexNet


@torch.no_grad()
def evaluate(policy, n=256, ticks=150, seed=12345, device="cuda"):
    """Mean points per 60 s of play over random unseen games (runs restart after a death)."""
    env = SemSim(n, device, seed)
    env.run_ticks = 10 ** 9
    pts, deaths = torch.zeros(n, device=device), 0
    for _ in range(ticks):
        r, done, info = env.step(policy(env, env.observe()))
        pts += r + 4.0 * info["died"].float() - 0.005
        deaths += int(info["died"].sum())
    minutes = ticks * 0.2 / 60
    return {"points_per_min": float(pts.mean()) / minutes, "deaths_per_min": deaths / n / minutes, "games": n}


def net_policy(net):
    return lambda env, ob: net(*ob)[0].argmax(-1)


def random_policy(env, ob):
    from apex.nets import mode_mask
    m = mode_mask(env.dev)[env.mode].float()
    return torch.multinomial(m, 1)[:, 0]


def mpc_policy(env, ob):
    """The numpy planner, one game at a time, from the same noisy observations."""
    from apex.mpc import DIRS, plan_move
    from apex.nets import ACTIONS, MOVE_MODES
    from apex.vision import Obj
    me, o, role, valid = (t.cpu().numpy() for t in env.raw)
    last, mode, speed = env.last.cpu().numpy(), env.mode.cpu().numpy(), env.speed.cpu().numpy()
    fires = env.fires.cpu().numpy()
    out = []
    for i in range(env.n):
        g = {r: [] for r in OBJ_ROLES}
        for j in range(o.shape[1]):
            if valid[i, j]:
                x, y, vx, vy, w, h = (float(v) for v in o[i, j])
                g[OBJ_ROLES[role[i, j]]].append(Obj(x, y, w, h, 9, (0, 0, 0), vx, vy))
        m = Obj(*(float(me[i, c]) for c in (0, 1, 4, 5)), 9, (0, 0, 0), float(me[i, 2]), float(me[i, 3]))
        name = MOVE_MODES[mode[i]]
        seek = g["good"] + g["goal"]
        if fires[i]:
            seek = seek + [Obj(t.x if name != "ud" else m.x, m.y if name != "ud" else t.y, 20, 20, 9, (0, 0, 0)) for t in g["shoot"]]
        d, _ = plan_move(m, seek, g["bad"] + g["shoot"], g["solid"], DIRS[name], tuple(speed[i]), 0.2, tuple(last[i]))
        out.append(ACTIONS.index(d))
    return torch.tensor(out, device=env.dev)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--steps", type=float, default=600e6)
    ap.add_argument("--envs", type=int, default=8192)
    ap.add_argument("--horizon", type=int, default=32)
    ap.add_argument("--warm", type=int, default=3000, help="imitation updates before PPO")
    ap.add_argument("--lr", type=float, default=4e-4)
    ap.add_argument("--width", type=int, default=128)
    ap.add_argument("--gamma", type=float, default=0.97)
    ap.add_argument("--ent", type=float, default=0.006)
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default="models/reflex.pt")
    ap.add_argument("--resume")
    ap.add_argument("--smoke", action="store_true", help="about a minute: checks that everything runs and learns")
    ap.add_argument("--eval", help="only evaluate these weights")
    ap.add_argument("--mpc", action="store_true", help="also evaluate the MPC planner (slow: CPU)")
    a = ap.parse_args()
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    if a.eval:
        ck = torch.load(a.eval, map_location=dev, weights_only=True)
        net = ReflexNet(ck.get("d", 128)).to(dev).eval()
        net.load_state_dict(ck["model"])
        print("net   ", evaluate(net_policy(net), 1024, device=dev))
        print("random", evaluate(random_policy, 1024, device=dev))
        if a.mpc:
            print("mpc   ", evaluate(mpc_policy, 48, 150, device=dev))
            print("net on the same games", evaluate(net_policy(net), 48, 150, device=dev))
        return
    if a.smoke:
        a.steps, a.envs, a.warm = min(a.steps, 1e6), min(a.envs, 2048), 150
    torch.manual_seed(a.seed)
    net = ReflexNet(a.width).to(dev)
    if a.resume:
        net.load_state_dict(torch.load(a.resume, map_location=dev, weights_only=True)["model"])
    opt = torch.optim.Adam(net.parameters(), a.lr, eps=1e-5)
    env = SemSim(a.envs, dev, a.seed)
    iters = max(1, int(a.steps / (a.envs * a.horizon)))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    save = lambda extra: torch.save({"model": net.state_dict(), "d": a.width, **extra}, a.out)
    t0, best = time.time(), -1e9
    print("start", evaluate(net_policy(net), device=dev), "| random", evaluate(random_policy, device=dev), flush=True)
    warm_start(net, env, a.warm, dev)
    print("after imitation", evaluate(net_policy(net), device=dev), "| teacher (sees the true state)",
          evaluate(lambda e, o: teacher(e), device=dev), flush=True)
    save({"eval": 0.0})
    ob = env.observe()
    log = open(Path(a.out).with_suffix(".jsonl"), "a")
    warm_v = max(2, iters // 20) if a.warm else 0              # first iterations: only the value head learns
    for it in range(1, iters + 1):
        frac = 1 - (it - 1) / iters
        for g in opt.param_groups:
            g["lr"] = a.lr * max(0.05, frac)
        buf = []
        with torch.no_grad():
            for _ in range(a.horizon):
                logits, v = net(*ob)
                dist = torch.distributions.Categorical(logits=logits)
                act = dist.sample()
                r, d, info = env.step(act)
                buf.append((*ob, act, dist.log_prob(act), v, r, d))
                ob = env.observe()
            nv = net(*ob)[1]
        cols = [torch.stack(c) for c in zip(*buf)]
        of, sf, valid, mode, act, logp, val, rew, done = cols
        adv, last = torch.zeros_like(rew), 0
        for s in reversed(range(a.horizon)):
            nxt = nv if s == a.horizon - 1 else val[s + 1]
            live = 1 - done[s].float()
            delta = rew[s] + a.gamma * nxt * live - val[s]
            last = delta + a.gamma * 0.95 * live * last
            adv[s] = last
        ret = adv + val
        flat = [c.flatten(0, 1) for c in (of, sf, valid, mode, act, logp, adv, ret)]
        n = flat[0].shape[0]
        for _ in range(a.epochs):
            for idx in torch.randperm(n, device=dev).split(max(4096, n // 8)):
                f_of, f_sf, f_va, f_mo, f_a, f_lp, f_adv, f_ret = (c[idx] for c in flat)
                logits, v = net(f_of, f_sf, f_va, f_mo)
                dist = torch.distributions.Categorical(logits=logits)
                ratio = (dist.log_prob(f_a) - f_lp).exp()
                f_adv = (f_adv - f_adv.mean()) / (f_adv.std() + 1e-6)
                pi_on = 0.0 if it <= warm_v else 1.0
                loss = (-pi_on * torch.min(ratio * f_adv, ratio.clamp(0.8, 1.2) * f_adv).mean()
                        + 0.5 * F_smooth(v, f_ret) - pi_on * a.ent * dist.entropy().mean())
                opt.zero_grad(set_to_none=True)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(net.parameters(), 0.7)
                opt.step()
        if it % max(1, iters // (5 if a.smoke else 60)) == 0 or it == iters:
            e = evaluate(net_policy(net), device=dev)
            row = {"iter": it, "steps": it * a.envs * a.horizon, "sps": round(it * a.envs * a.horizon / (time.time() - t0)), **e}
            print(json.dumps(row), flush=True)
            log.write(json.dumps(row) + "\n")
            log.flush()
            if e["points_per_min"] > best:
                best = e["points_per_min"]
                save({"eval": best})
    print(f"best {best:.2f} points/min -> {a.out}")


def warm_start(net, env, updates, dev):
    """DAgger: the student drives (more and more), the teacher labels every state it reaches."""
    opt = torch.optim.Adam(net.parameters(), 1e-3)
    ob = env.observe()
    mem = []
    for i in range(updates):
        with torch.no_grad():
            label = teacher(env)
            mem.append((*(t.clone() for t in ob), label))
            mem = mem[-64:]
            student = net(*ob)[0].argmax(-1)
            drive = torch.where(torch.rand(env.n, device=dev) < i / (0.5 * updates), student, label)
            noise = random_policy(env, ob)
            env.step(torch.where(torch.rand(env.n, device=dev) < 0.05, noise, drive))
            ob = env.observe()
        for b in torch.randint(0, len(mem), (2,)).tolist():
            *x, y = mem[b]
            loss = torch.nn.functional.cross_entropy(net(*x)[0], y)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
        if (i + 1) % max(1, updates // 6) == 0:
            print(f"  imitation {i + 1}/{updates} loss {loss.item():.3f}", flush=True)


def F_smooth(v, r):
    return torch.nn.functional.smooth_l1_loss(v, r)


if __name__ == "__main__":
    main()
