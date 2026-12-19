"""Synthetic camera rig with known ground truth."""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np


@dataclass
class SimRig:
    proj_size: tuple[int, int]
    cam_size: tuple[int, int]
    homographies: list[np.ndarray]
    gamma: float = 2.2
    ambient: float = 0.03
    noise: float = 0.01
    seed: int = 0
    _rng: np.random.Generator = field(init=False, repr=False)

    def __post_init__(self):
        self._rng = np.random.default_rng(self.seed)

    def camera_view(self, lit: dict[int, np.ndarray], gain: float = 1.0) -> np.ndarray:
        acc = np.full(self.cam_size[::-1], self.ambient * gain, np.float32)
        for i, img in lit.items():
            lin = gain * (img.astype(np.float32) / 255) ** self.gamma
            acc += cv2.warpPerspective(lin, self.homographies[i], self.cam_size, flags=cv2.INTER_LINEAR)
        enc = np.clip(acc, 0, 1) ** (1 / self.gamma)
        enc += self._rng.normal(0, self.noise, enc.shape).astype(np.float32)  # sensor noise, encoded domain
        return np.round(255 * np.clip(enc, 0, 1)).astype(np.uint8)


def _h(proj_size, quad):
    w, h = proj_size
    src = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
    return cv2.getPerspectiveTransform(src, np.float32(quad))


def two_by_one_rig(**kw) -> SimRig:
    ps = (320, 200)
    hs = [_h(ps, [[20, 40], [332, 30], [336, 330], [16, 318]]),
          _h(ps, [[292, 32], [622, 44], [626, 322], [296, 332]])]
    return SimRig(ps, (640, 360), hs, **kw)
