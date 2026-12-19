"""Session folder -> MPCDI regions: decode, fit, canvas, UV, blend."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from .blend import blend_weights, projector_uv
from .config import load_rig
from .errors import CalibrationError
from .geometry import canvas_homography, canvas_quad, fit_projector_map
from .mpcdi import Region
from .patterns import decode, pattern_names


def load_captures(folder: Path, width: int, height: int) -> dict[str, np.ndarray]:
    caps = {}
    for n in pattern_names(width, height):
        img = cv2.imread(str(Path(folder) / f"{n}.png"), cv2.IMREAD_GRAYSCALE)
        if img is None:
            raise CalibrationError(f"{Path(folder).name}: capture {n}.png is missing; capture this projector again")
        caps[n] = img
    return caps


def make_region(pid: str, uv: np.ndarray, alpha: np.ndarray, grid: int) -> Region:
    h, w, _ = uv.shape
    lit = uv[alpha > 0]
    if lit.size == 0:
        raise CalibrationError(f"{pid}: lights no part of the canvas")
    x0, y0 = np.clip(lit.min(0), 0, 1)
    x1, y1 = np.clip(lit.max(0), 0, 1)
    gx, gy = np.meshgrid(np.linspace(0, w - 1, grid, dtype=np.float32), np.linspace(0, h - 1, grid, dtype=np.float32))
    nodes = np.dstack([cv2.remap(uv[..., k], gx, gy, cv2.INTER_LINEAR) for k in range(2)])
    warp = (nodes - [x0, y0]) / [x1 - x0, y1 - y0]
    return Region(pid, w, h, float(x0), float(y0), float(x1 - x0), float(y1 - y0), warp.astype(np.float32), alpha)


def solve(session_dir: Path, finetune=None):
    """Returns (buffer_size, regions, coverage by projector id)."""
    session_dir = Path(session_dir)
    rig = load_rig(session_dir / "rig.json")
    maps, coverage = [], {}
    for p in rig.projectors:
        px, py = decode(load_captures(session_dir / p.id, p.width, p.height), p.width, p.height, rig.min_contrast)
        m = fit_projector_map(p.id, px, py, (p.width, p.height))
        maps.append(m)
        coverage[p.id] = m.coverage
    Hc = canvas_homography(canvas_quad(maps, rig.corners))
    uvs = [projector_uv(m, Hc) for m in maps]
    blend = {} if finetune is None else finetune.blend_args([p.id for p in rig.projectors])
    weights = blend_weights(uvs, rig.canvas_size, rig.masks, **blend)
    regions = [make_region(p.id, uv, w, rig.grid) for p, uv, w in zip(rig.projectors, uvs, weights)]
    if finetune is not None:
        regions = [finetune.apply(r) for r in regions]
    return rig.canvas_size, regions, coverage
