"""Reference reader of our own export: what a media server should put on one projector."""
from __future__ import annotations

import cv2
import numpy as np

from .mpcdi import Region


def region_buffer_uv(region: Region) -> np.ndarray:
    """Buffer UV (float32 (h, w, 2)) of every projector pixel, from the region's warp grid."""
    gh, gw, _ = region.warp.shape
    gx, gy = np.meshgrid(np.arange(region.width, dtype=np.float32) * (gw - 1) / (region.width - 1),
                         np.arange(region.height, dtype=np.float32) * (gh - 1) / (region.height - 1))
    u = cv2.remap(region.warp[..., 0], gx, gy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    v = cv2.remap(region.warp[..., 1], gx, gy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return np.dstack([region.x + u * region.xsize, region.y + v * region.ysize])


def render_projector(content: np.ndarray, buffer_size: tuple[int, int], region: Region) -> np.ndarray:
    W, H = buffer_size
    uv = region_buffer_uv(region)
    img = cv2.remap(content.astype(np.float32), uv[..., 0] * W - 0.5, uv[..., 1] * H - 0.5,
                    cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    a = region.alpha if img.ndim == 2 else region.alpha[..., None]
    return img * a
