"""Manual fine-tune layered on the automatic result: warp control points, blend shape, mask feather."""
from __future__ import annotations

import json
from dataclasses import dataclass, field, replace

import cv2
import numpy as np

from .mpcdi import Region

COVERAGE_GATE = 0.95


def apply_warp_offsets(region: Region, offsets: np.ndarray) -> Region:
    """offsets: (g, g, 2) projector-px moves of the image at each control point (corner-aligned grid)."""
    if not offsets.any():
        return region
    gh, gw, _ = region.warp.shape
    g = offsets.shape[0]
    # offset field at each warp node (corner-aligned bilinear upsampling)
    ox, oy = np.meshgrid(np.linspace(0, g - 1, gw, dtype=np.float32), np.linspace(0, g - 1, gh, dtype=np.float32))
    d = np.dstack([cv2.remap(offsets[..., k], ox, oy, cv2.INTER_LINEAR) for k in range(2)])
    # each node now shows what the auto warp had `d` projector px earlier
    nx, ny = np.meshgrid(np.arange(gw, dtype=np.float32), np.arange(gh, dtype=np.float32))
    sx = nx - d[..., 0] * (gw - 1) / (region.width - 1)
    sy = ny - d[..., 1] * (gh - 1) / (region.height - 1)
    warp = np.dstack([cv2.remap(region.warp[..., k], sx, sy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
                      for k in range(2)])
    return replace(region, warp=warp.astype(np.float32))


@dataclass
class FineTune:
    grid: int = 9
    offsets: dict[str, np.ndarray] = field(default_factory=dict)
    blend: dict[str, tuple[float | None, float]] = field(default_factory=dict)  # id -> (width_px, power)
    mask_feather_px: float = 0.0

    def blend_args(self, ids: list[str]) -> dict:
        return {"width_px": [self.blend.get(i, (None, 1.0))[0] for i in ids],
                "power": [self.blend.get(i, (None, 1.0))[1] for i in ids],
                "feather_px": self.mask_feather_px}

    def apply(self, region: Region) -> Region:
        off = self.offsets.get(region.id)
        return region if off is None else apply_warp_offsets(region, off)

    def reset(self, pid: str | None = None) -> None:
        if pid is None:
            self.offsets.clear()
        else:
            self.offsets.pop(pid, None)

    def to_json(self) -> str:
        return json.dumps({"grid": self.grid, "offsets": {k: v.tolist() for k, v in self.offsets.items()},
                           "blend": {k: list(v) for k, v in self.blend.items()},
                           "mask_feather_px": self.mask_feather_px})

    @classmethod
    def from_json(cls, s: str) -> "FineTune":
        d = json.loads(s)
        return cls(d["grid"], {k: np.array(v, np.float32) for k, v in d["offsets"].items()},
                   {k: (v[0], v[1]) for k, v in d["blend"].items()}, d["mask_feather_px"])


def export_allowed(coverage: dict[str, float]) -> tuple[bool, str]:
    for pid, c in coverage.items():
        if c < COVERAGE_GATE:
            return False, f"{pid}: {int(c * 100)}% coverage (needs {int(COVERAGE_GATE * 100)}%)"
    return True, ""
