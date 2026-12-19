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


def two_by_two_rig(**kw) -> SimRig:
    ps = (256, 160)
    # outer edges straight (a real screen is fully covered), inner corners jittered for keystone
    q = [[[30, 20], [330, 20], [326, 196], [30, 192]],
         [[300, 20], [612, 20], [612, 194], [298, 198]],
         [[30, 170], [328, 172], [332, 342], [30, 342]],
         [[296, 168], [612, 166], [612, 342], [300, 342]]]
    return SimRig(ps, (640, 360), [_h(ps, x) for x in q], **kw)


def write_session(rig: SimRig, out, canvas=(600, 300), corners=None, masks=None) -> None:
    """Render every pattern of every projector through the rig into the session folder layout."""
    import json
    from pathlib import Path
    from lazywarp.patterns import pattern_names, render_pattern
    out = Path(out)
    w, h = rig.proj_size
    projs = []
    for i in range(len(rig.homographies)):
        pid = f"P{i + 1}"
        (out / pid).mkdir(parents=True, exist_ok=True)
        for n in pattern_names(w, h):
            cv2.imwrite(str(out / pid / f"{n}.png"), rig.camera_view({i: render_pattern(n, w, h)}))
        projs.append({"id": pid, "width": w, "height": h})
    c = {"width": canvas[0], "height": canvas[1]}
    if corners is not None:
        c["corners"] = [list(map(float, p)) for p in corners]
    if masks:
        c["masks"] = masks
    (out / "rig.json").write_text(json.dumps({"projectors": projs, "canvas": c}))


def outer_corners(rig: SimRig) -> np.ndarray:
    """Union bounding corners of all true footprints, TL TR BR BL (a screen that every projector covers)."""
    w, h = rig.proj_size
    pts = np.concatenate([cv2.perspectiveTransform(np.float32([[[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]]]), H)[0]
                          for H in rig.homographies])
    s, d = pts.sum(1), pts[:, 0] - pts[:, 1]
    return np.float32([pts[s.argmin()], pts[d.argmax()], pts[s.argmax()], pts[d.argmin()]])
