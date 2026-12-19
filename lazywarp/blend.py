"""Projector UVs on the canvas, distance-based blend weights and masks."""
from __future__ import annotations

import cv2
import numpy as np

from .geometry import ProjectorMap


def projector_uv(pmap: ProjectorMap, Hc: np.ndarray) -> np.ndarray:
    w, h = pmap.size
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float64), np.arange(h, dtype=np.float64))
    cx, cy = pmap.to_camera(gx.ravel(), gy.ravel())
    uv = cv2.perspectiveTransform(np.stack([cx, cy], -1).reshape(1, -1, 2), Hc)[0]
    return uv.reshape(h, w, 2).astype(np.float32)


def _outline(uv: np.ndarray) -> np.ndarray:
    return np.concatenate([uv[0], uv[:, -1], uv[-1, ::-1], uv[::-1, 0]])


def blend_weights(uvs: list[np.ndarray], buffer_size: tuple[int, int],
                  masks: list[list[tuple[float, float]]] | None = None,
                  width_px: list[float | None] | float | None = None,
                  power: list[float] | float = 1.0, feather_px: float = 0.0) -> list[np.ndarray]:
    """Linear-light weight per projector pixel; weights of overlapping projectors sum to 1.

    width_px narrows the ramp to a band that wide around the overlap's middle; power shapes the curve;
    feather_px softens mask edges. Each may be one value or one per projector.
    """
    W, H = buffer_size
    n = len(uvs)
    widths = width_px if isinstance(width_px, list) else [width_px] * n
    powers = power if isinstance(power, list) else [power] * n
    scale = np.float32([W, H])
    allowed = np.ones((H, W), np.uint8)
    for poly in masks or []:
        cv2.fillPoly(allowed, [np.round(np.float32(poly) * scale).astype(np.int32)], 0)
    soft = np.ones((H, W), np.float32)
    if feather_px > 0 and masks:
        soft = cv2.GaussianBlur(allowed.astype(np.float32), (0, 0), feather_px / 2) * allowed
    dists = []
    for uv in uvs:
        foot = np.zeros((H, W), np.uint8)
        cv2.fillPoly(foot, [np.round(_outline(uv) * scale).astype(np.int32)], 1)
        dists.append(cv2.distanceTransform(foot & allowed, cv2.DIST_L2, 5))
    out = []
    for i, uv in enumerate(uvs):
        mx, my = uv[..., 0] * W - 0.5, uv[..., 1] * H - 0.5
        samp = [cv2.remap(d, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0) for d in dists]
        terms = []
        for j, d in enumerate(samp):
            if widths[j] is None:
                t = d
            else:  # ramp only within a band of width_px around the middle of the overlap
                others = np.max([o for k, o in enumerate(samp) if k != j], axis=0) if n > 1 else 0 * d
                t = np.where(d > 0, np.maximum(d - others + widths[j], 0), 0)
            terms.append(t ** powers[j])
        total = np.sum(terms, axis=0)
        w = np.where(total > 0, terms[i] / np.where(total > 0, total, 1), 0)
        w *= cv2.remap(soft, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        inside = (uv[..., 0] >= 0) & (uv[..., 0] <= 1) & (uv[..., 1] >= 0) & (uv[..., 1] <= 1)
        out.append(np.where(inside, w, 0).astype(np.float32))
    return out
