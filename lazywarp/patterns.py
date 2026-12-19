"""Gray-code structured-light patterns and decoder."""
from __future__ import annotations

import math

import numpy as np


def _bits(size: int) -> int:
    return max(1, math.ceil(math.log2(size)))


def pattern_names(width: int, height: int) -> list[str]:
    names = ["white", "black"]
    for axis, size in (("x", width), ("y", height)):
        for bit in range(_bits(size) - 1, -1, -1):  # MSB first
            names += [f"{axis}{bit:02d}p", f"{axis}{bit:02d}n"]
    return names + ["white_end"]


def render_pattern(name: str, width: int, height: int) -> np.ndarray:
    if name in ("white", "white_end"):
        return np.full((height, width), 255, np.uint8)
    if name == "black":
        return np.zeros((height, width), np.uint8)
    axis, bit, pol = name[0], int(name[1:3]), name[3]
    v = np.arange(width if axis == "x" else height)
    on = ((v ^ (v >> 1)) >> bit) & 1
    if pol == "n":
        on = 1 - on
    line = (on * 255).astype(np.uint8)
    return np.tile(line, (height, 1)) if axis == "x" else np.tile(line[:, None], (1, width))


def decode(captures: dict[str, np.ndarray], width: int, height: int,
           min_contrast: int = 30) -> tuple[np.ndarray, np.ndarray]:
    white = captures["white"].astype(np.int16)
    valid = white - captures["black"].astype(np.int16) >= min_contrast
    out = []
    for axis, size in (("x", width), ("y", height)):
        acc = np.zeros(white.shape, np.int32)
        g = np.zeros(white.shape, np.int32)
        for bit in range(_bits(size) - 1, -1, -1):
            b = (captures[f"{axis}{bit:02d}p"].astype(np.int16) > captures[f"{axis}{bit:02d}n"].astype(np.int16))
            g ^= b.astype(np.int32)          # running XOR turns Gray into binary, MSB first
            acc |= g << bit
        valid &= acc < size
        out.append(acc)
    px, py = out
    px[~valid] = -1
    py[~valid] = -1
    return px, py
