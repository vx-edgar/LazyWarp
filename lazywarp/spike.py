"""Milestone-1 spike: one projector, phone camera, patterns over NDI, decode, report."""
from __future__ import annotations

import json
import time
from pathlib import Path

import cv2
import numpy as np

from .errors import CalibrationError
from .camera_tune import auto_tune, measure_latency, settle_ms
from .patterns import decode, pattern_names, render_pattern
from .watchout import set_calibration_mode


def cell_coverage(px: np.ndarray, py: np.ndarray, size: tuple[int, int], cell: int = 8) -> float:
    """Share of the projector's cell x cell blocks hit by at least one valid decode."""
    w, h = size
    gw, gh = -(-w // cell), -(-h // cell)
    ok = px >= 0
    hit = np.zeros((gh, gw), bool)
    hit[py[ok] // cell, px[ok] // cell] = True
    return float(hit.mean())


def finest_bit_ok(px: np.ndarray) -> bool:
    ok = px >= 0
    med = cv2.medianBlur(np.where(ok, px, 0).astype(np.uint16), 5).astype(np.int32)
    inner = cv2.erode(ok.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    return bool(inner.any() and (np.abs(px - med)[inner] <= 1).mean() >= 0.95)


def coverage_image(px: np.ndarray, width: int) -> np.ndarray:
    img = cv2.applyColorMap(np.clip(px * 255 // max(width - 1, 1), 0, 255).astype(np.uint8), cv2.COLORMAP_TURBO)
    img[px < 0] = 0
    return img


def check_lock(phone) -> None:
    if phone.lock_broken:
        raise CalibrationError("phone camera settings changed; keep LazyWarp open on the phone")


def run_spike(display, phone, caps: dict, size: tuple[int, int], out_dir: Path,
              watchout: tuple[str, int] | None, sleep=time.sleep, latency_settle: float = 1.0) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    w, h = size
    locked = auto_tune(display, phone, caps, len(display.sizes), sleep=sleep)
    for i in range(1, len(display.sizes)):
        display.show(f"P{i + 1}", np.zeros(display.sizes[i][::-1], np.uint8))
    if watchout:
        set_calibration_mode(*watchout, True)
    try:
        latency = measure_latency(display, phone, 0, settle=latency_settle)
        settle = settle_ms(latency)
        caps_img = {}
        for name in pattern_names(w, h):
            display.show("P1", render_pattern(name, w, h))
            sleep(settle / 1000)
            caps_img[name] = phone.capture(f"P1_{name}")
            check_lock(phone)
    finally:
        display.show("P1", np.zeros((h, w), np.uint8))
        if watchout:
            set_calibration_mode(*watchout, False)
    px, py = decode(caps_img, w, h)
    cv2.imwrite(str(out_dir / "coverage.png"), coverage_image(px, w))
    report = {"latency_s": round(latency, 4), "settle_ms": settle,
              "valid_pct": round(100 * cell_coverage(px, py, size), 1), "finest_bit_ok": finest_bit_ok(px),
              "locked": {k: v for k, v in locked.items() if k != "t"}}
    (out_dir / "report.json").write_text(json.dumps(report, indent=2))
    return report
