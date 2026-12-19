"""Phone camera auto-exposure (before the lock) and NDI latency measurement."""
from __future__ import annotations

import time

import numpy as np

from .errors import CalibrationError


def _stats(img: np.ndarray) -> tuple[float, float]:
    return float((img >= 250).mean()), float(np.percentile(img, 99))


def auto_tune(display, phone, caps: dict, n_proj: int, sleep=time.sleep) -> dict:
    """White on all projectors, lowest ISO, search shutter until no clipping and p99 >= 180, then lock."""
    for i in range(n_proj):
        w, h = display.sizes[i]
        display.show(f"P{i + 1}", np.full((h, w), 255, np.uint8))
    iso = caps["iso_min"]
    lo, hi = float(caps["exp_min_ns"]), float(caps["exp_max_ns"])
    exp = min(max(16_666_667.0, lo), hi)
    dark, bright = None, None  # largest too-dark and smallest clipped exposure seen
    clip = p99 = 0.0
    for _ in range(12):
        phone.set_exposure(int(exp), iso)
        sleep(0.5)  # let a preview with the new exposure arrive
        _, img = phone.latest_preview()
        clip, p99 = _stats(img)
        if clip > 0.005:
            bright = exp
        elif p99 < 180:
            dark = exp
        else:
            break
        if dark is not None and bright is not None:
            nxt = (dark * bright) ** 0.5
        else:
            nxt = exp / 2 if bright == exp else exp * 2
        nxt = min(max(nxt, lo), hi)
        if nxt == exp:
            break  # hit a limit
        exp = nxt
    if p99 < 120:
        raise CalibrationError("camera too dark at lowest ISO — darken the room less or raise ISO in Advanced")
    out = dict(phone.lock())
    out.update(clip=clip, p99=p99)
    return out


def measure_latency(display, phone, index: int, timeout: float = 5.0, settle: float = 1.0) -> float:
    """Seconds from showing white on one projector until the phone preview sees it."""
    w, h = display.sizes[index]
    pid = f"P{index + 1}"
    display.show(pid, np.zeros((h, w), np.uint8))
    time.sleep(settle)
    base = float(phone.latest_preview()[1].mean())
    t0 = display.show(pid, np.full((h, w), 255, np.uint8))
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline:
            t, img = phone.latest_preview()
            if t > t0 and img.mean() > base + 20:
                return t - t0
            time.sleep(0.005)
    finally:
        display.show(pid, np.zeros((h, w), np.uint8))
    raise CalibrationError(f"no change seen on {pid} — check its NDI Calibration Stream name in WATCHOUT")


def settle_ms(latency_s: float) -> int:
    return max(round(3000 * latency_s), 300)
