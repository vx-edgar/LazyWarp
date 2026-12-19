"""The two hardware seams: something that shows patterns, something that captures them."""
from __future__ import annotations

from typing import Protocol

import numpy as np


class Display(Protocol):
    sizes: list[tuple[int, int]]  # (w, h) per projector

    def show(self, projector_id: str, image: np.ndarray) -> float: ...
    def close(self) -> None: ...


class CaptureSource(Protocol):
    def grab(self) -> np.ndarray: ...  # uint8 grayscale


def stream_name(index: int) -> str:
    return f"LazyWarp P{index + 1}"
