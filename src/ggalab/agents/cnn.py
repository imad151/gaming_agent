"""A small convolutional policy over (previous frame, current frame). A starting point for
learned agents: it outputs a probability for every action in the fixed action space, like
the organisers' decision-model baselines."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from ggalab.agents.base import Agent

IMG = 84


def preprocess(frame: np.ndarray, prev: np.ndarray | None) -> np.ndarray:
    """-> (6, IMG, IMG) float32 in [0, 1]."""
    import cv2
    cur = cv2.resize(frame, (IMG, IMG), interpolation=cv2.INTER_AREA)
    prv = cur if prev is None else cv2.resize(prev, (IMG, IMG), interpolation=cv2.INTER_AREA)
    x = np.concatenate([prv, cur], axis=2).transpose(2, 0, 1)
    return x.astype(np.float32) / 255.0


class PolicyNet(nn.Module):
    def __init__(self, n_actions: int):
        super().__init__()
        self.conv = nn.Sequential(
            nn.Conv2d(6, 32, 8, 4), nn.ReLU(),
            nn.Conv2d(32, 64, 4, 2), nn.ReLU(),
            nn.Conv2d(64, 64, 3, 1), nn.ReLU(),
            nn.Flatten(),
        )
        self.fc = nn.Linear(64 * 7 * 7, 512)
        self.pi = nn.Linear(512, n_actions)
        self.v = nn.Linear(512, 1)

    def forward(self, x):
        h = F.relu(self.fc(self.conv(x)))
        return self.pi(h), self.v(h).squeeze(-1)


class CNNAgent(Agent):
    name = "cnn"

    def __init__(self, checkpoint: str | None = None, device: str | None = None, greedy: bool = False):
        self.checkpoint = checkpoint
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.greedy = greedy
        if checkpoint:
            self.name = f"cnn:{Path(checkpoint).stem}"

    def setup(self, action_space, seed=0):
        super().setup(action_space, seed)
        self.net = PolicyNet(len(action_space)).to(self.device).eval()
        if self.checkpoint:
            state = torch.load(self.checkpoint, map_location=self.device)
            self.net.load_state_dict(state["model"])

    @torch.no_grad()
    def act(self, obs):
        x = torch.from_numpy(preprocess(obs.frame, obs.prev_frame)).unsqueeze(0).to(self.device)
        logits, _ = self.net(x)
        if self.greedy:
            return int(logits.argmax(-1))
        return torch.softmax(logits, -1)[0].cpu().numpy()
