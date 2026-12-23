"""Baseline trainer: A2C on the CNN policy over a mix of games (sync stepping, reward = change
in raw score). It is a template that proves the train -> checkpoint -> evaluate loop works;
swap in PPO, behaviour cloning or a VLM-based agent as the project matures.

  python scripts/train.py --games "toy/*" --steps 200000 --name a2c_toy
  python scripts/evaluate.py --agent cnn:models/a2c_toy.pt --games "toy/*"
TensorBoard: tensorboard --logdir experiments/tb
"""
import argparse
import random
import time

import numpy as np
import torch
import torch.nn.functional as F
from torch.utils.tensorboard import SummaryWriter

from ggalab import envs
from ggalab.agents.cnn import PolicyNet, preprocess
from ggalab.core import ActionSpace


class Worker:
    """One game instance; a new random game from the pool after every episode."""

    def __init__(self, pool, seconds, seed):
        self.pool, self.seconds, self.rng = pool, seconds, random.Random(seed)
        self.seed = seed
        self.new_episode()

    def new_episode(self):
        self.name = self.rng.choice(self.pool)
        self.game = envs.make(self.name)
        self.seed += 1
        self.frame = self.game.reset(self.seed)
        self.prev = None
        self.ticks, self.limit = 0, int(self.seconds * self.game.fps)
        self.score = 0.0

    def obs(self):
        return preprocess(self.frame, self.prev)

    def step(self, action):
        self.prev = self.frame
        self.frame = self.game.tick(action)
        self.ticks += 1
        r = self.game.raw_score - self.score
        self.score = self.game.raw_score
        done = self.ticks >= self.limit
        info = (self.name, self.score) if done else None
        if done:
            self.new_episode()
        return r, done, info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", nargs="+", default=["toy/*"])
    ap.add_argument("--steps", type=int, default=200_000, help="total env steps")
    ap.add_argument("--envs", type=int, default=16)
    ap.add_argument("--rollout", type=int, default=32)
    ap.add_argument("--seconds", type=float, default=30, help="episode length")
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--gamma", type=float, default=0.99)
    ap.add_argument("--ent", type=float, default=0.01)
    ap.add_argument("--grid", type=int, default=8)
    ap.add_argument("--name", default="a2c_toy")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()

    torch.manual_seed(a.seed)
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    pool = envs.resolve(a.games)
    space = ActionSpace(grid=a.grid)
    net = PolicyNet(len(space)).to(dev)
    opt = torch.optim.Adam(net.parameters(), lr=a.lr)
    workers = [Worker(pool, a.seconds, a.seed * 1000 + i * 100) for i in range(a.envs)]
    tb = SummaryWriter(envs.ROOT / "experiments" / "tb" / a.name)
    out = envs.ROOT / "models" / f"{a.name}.pt"
    print(f"training on {pool} with {len(space)} actions, device={dev}")

    steps, t0, updates = 0, time.time(), 0
    while steps < a.steps:
        obs_b, act_b, rew_b, done_b = [], [], [], []
        for _ in range(a.rollout):
            x = torch.from_numpy(np.stack([w.obs() for w in workers])).to(dev)
            with torch.no_grad():
                logits, _ = net(x)
            acts = torch.distributions.Categorical(logits=logits).sample().cpu().numpy()
            rs, ds = [], []
            for w, ai in zip(workers, acts):
                r, d, info = w.step(space[int(ai)])
                rs.append(r); ds.append(d)
                if info:
                    tb.add_scalar(f"episode_score/{info[0]}", info[1], steps)
            obs_b.append(x); act_b.append(torch.from_numpy(acts)); rew_b.append(rs); done_b.append(ds)
            steps += a.envs

        with torch.no_grad():
            _, last_v = net(torch.from_numpy(np.stack([w.obs() for w in workers])).to(dev))
        R = last_v
        rets = []
        rew = torch.tensor(rew_b, dtype=torch.float32, device=dev)
        done = torch.tensor(done_b, dtype=torch.float32, device=dev)
        for t in reversed(range(a.rollout)):
            R = rew[t] + a.gamma * R * (1 - done[t])
            rets.append(R)
        rets = torch.stack(rets[::-1]).flatten()

        logits, v = net(torch.cat(obs_b))
        acts = torch.cat(act_b).to(dev)
        logp = F.log_softmax(logits, -1)
        adv = rets - v.detach()
        pg = -(logp.gather(1, acts[:, None]).squeeze(1) * adv).mean()
        vl = F.mse_loss(v, rets)
        ent = -(logp.exp() * logp).sum(-1).mean()
        loss = pg + 0.5 * vl - a.ent * ent
        opt.zero_grad(); loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 0.5)
        opt.step()
        updates += 1

        if updates % 20 == 0:
            sps = steps / (time.time() - t0)
            tb.add_scalar("loss/policy", pg.item(), steps); tb.add_scalar("loss/value", vl.item(), steps)
            tb.add_scalar("loss/entropy", ent.item(), steps); tb.add_scalar("perf/sps", sps, steps)
            print(f"steps={steps:>8}  pg={pg.item():+.3f}  v={vl.item():.3f}  ent={ent.item():.2f}  sps={sps:.0f}")
        if updates % 200 == 0:
            torch.save({"model": net.state_dict(), "n_actions": len(space), "grid": a.grid, "args": vars(a)}, out)

    torch.save({"model": net.state_dict(), "n_actions": len(space), "grid": a.grid, "args": vars(a)}, out)
    print(f"saved {out}")


if __name__ == "__main__":
    main()
