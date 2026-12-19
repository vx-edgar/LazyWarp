"""Projector -> camera maps (homography + smooth residual) and the canvas quad."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .errors import CalibrationError


@dataclass
class ProjectorMap:
    id: str
    size: tuple[int, int]
    H: np.ndarray          # 3x3 projector -> camera
    residual: np.ndarray   # float32 (ch, cw, 2) camera-px offsets per cell
    cell: int = 8
    coverage: float = 1.0  # share of cells with valid decodes

    def to_camera(self, px: np.ndarray, py: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        px, py = np.asarray(px, np.float64), np.asarray(py, np.float64)
        pts = cv2.perspectiveTransform(np.stack([px, py], -1).reshape(1, -1, 2), self.H)[0]
        ch, cw, _ = self.residual.shape
        gx = np.clip((px + 0.5) / self.cell - 0.5, 0, cw - 1)  # cell centres
        gy = np.clip((py + 0.5) / self.cell - 0.5, 0, ch - 1)
        x0, y0 = np.floor(gx).astype(int), np.floor(gy).astype(int)
        x1, y1 = np.minimum(x0 + 1, cw - 1), np.minimum(y0 + 1, ch - 1)
        fx, fy = (gx - x0)[:, None], (gy - y0)[:, None]
        r = self.residual
        res = (r[y0, x0] * (1 - fx) * (1 - fy) + r[y0, x1] * fx * (1 - fy)
               + r[y1, x0] * (1 - fx) * fy + r[y1, x1] * fx * fy)
        out = pts + res
        return out[:, 0], out[:, 1]


def fit_projector_map(proj_id: str, proj_x: np.ndarray, proj_y: np.ndarray, size: tuple[int, int],
                      cell: int = 8, min_coverage: float = 0.95) -> ProjectorMap:
    w, h = size
    cw, ch = -(-w // cell), -(-h // cell)
    cy, cx = np.nonzero(proj_x >= 0)
    px, py = proj_x[cy, cx], proj_y[cy, cx]
    idx = (py // cell) * cw + px // cell
    n = np.bincount(idx, minlength=cw * ch).astype(np.float64)
    sums = [np.bincount(idx, weights=v, minlength=cw * ch) for v in (cx, cy, px, py)]
    filled = n > 0
    pct = int(100 * filled.mean())
    if filled.mean() < min_coverage:
        raise CalibrationError(f"{proj_id}: only {pct}% of the projector is visible to the camera")
    cam = np.stack([sums[0][filled], sums[1][filled]], -1) / n[filled, None]
    prj = np.stack([sums[2][filled], sums[3][filled]], -1) / n[filled, None]
    H, _ = cv2.findHomography(prj, cam, cv2.RANSAC, 2.0)
    if H is None:
        raise CalibrationError(f"{proj_id}: could not fit the projector geometry")
    res = np.zeros((ch * cw, 2), np.float32)
    res[filled] = cam - cv2.perspectiveTransform(prj[None], H)[0]
    res = res.reshape(ch, cw, 2)
    m = filled.reshape(ch, cw).astype(np.float32)
    k = cv2.getGaussianKernel(3, 0.8) @ cv2.getGaussianKernel(3, 0.8).T
    wsum = cv2.filter2D(m, -1, k, borderType=cv2.BORDER_CONSTANT)
    smooth = np.dstack([cv2.filter2D(res[..., j] * m, -1, k, borderType=cv2.BORDER_CONSTANT) for j in range(2)])
    smooth = np.where((m > 0)[..., None], smooth / np.maximum(wsum, 1e-6)[..., None], 0).astype(np.float32)
    return ProjectorMap(proj_id, size, H, smooth, cell, float(filled.mean()))


def _order(pts: np.ndarray) -> np.ndarray:
    s, d = pts.sum(1), pts[:, 0] - pts[:, 1]
    return np.float32([pts[s.argmin()], pts[d.argmax()], pts[s.argmax()], pts[d.argmin()]])


def _border(m: ProjectorMap, n: int = 50) -> np.ndarray:
    w, h = m.size
    t = np.linspace(0, 1, n)
    xs = np.concatenate([t * (w - 1), np.full(n, w - 1), (1 - t) * (w - 1), np.zeros(n)])
    ys = np.concatenate([np.zeros(n), t * (h - 1), np.full(n, h - 1), (1 - t) * (h - 1)])
    return np.stack(m.to_camera(xs, ys), -1)


def canvas_quad(maps: list[ProjectorMap], corners: list[tuple[float, float]] | None) -> np.ndarray:
    if corners is not None:
        return _order(np.float32(corners))
    hull = cv2.convexHull(np.concatenate([_border(m) for m in maps]).astype(np.float32))
    peri = cv2.arcLength(hull, True)
    for f in np.arange(0.005, 0.2, 0.005):
        approx = cv2.approxPolyDP(hull, f * peri, True)
        if len(approx) == 4:
            return _order(approx[:, 0])
        if len(approx) < 4:
            break
    raise CalibrationError("could not find 4 screen corners; set the canvas corners by hand")


def canvas_homography(quad: np.ndarray) -> np.ndarray:
    return cv2.getPerspectiveTransform(np.float32(quad), np.float32([[0, 0], [1, 0], [1, 1], [0, 1]]))
