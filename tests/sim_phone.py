"""Fakes for hardware: a display that records what it shows and a phone that films it through SimRig."""
from __future__ import annotations

import time

import numpy as np

from tests.fake_phone import CAPS


class FakeDisplay:
    def __init__(self, sizes):
        self.sizes = sizes
        self.history = {f"P{i + 1}": [(0.0, np.zeros((h, w), np.uint8))] for i, (w, h) in enumerate(sizes)}

    def show(self, pid, image):
        t = time.monotonic()
        self.history[pid].append((t, image.copy()))
        return t

    def current(self, pid, at=None):
        at = time.monotonic() if at is None else at
        return [img for t, img in self.history[pid] if t <= at][-1]

    def close(self):
        pass


class SimPhone:
    """Preview = rig camera view of what the display showed `latency` s ago; exposure scales brightness."""

    def __init__(self, rig, display, latency=0.0, ref_ns=16_666_667 / 4, caps=None, connected=True):
        self.rig, self.display, self.latency, self.ref_ns = rig, display, latency, ref_ns
        self.caps = dict(caps or CAPS)
        self.exposure = (16_666_667, self.caps["iso_min"])
        self.lock_calls, self.lock_broken, self.connected = 0, False, connected
        self.captures = 0
        self.hello = {"t": "hello", "model": "Simulator", "caps": self.caps}

    def _view(self, at):
        gain = self.exposure[0] / self.ref_ns
        lit = {} if not self.connected else {
            i: self.display.current(f"P{i + 1}", at) for i in range(len(self.rig.homographies))}
        return self.rig.camera_view(lit, gain)

    def latest_preview(self):
        now = time.monotonic()
        return now, self._view(now - self.latency)

    def set_exposure(self, ns, iso):
        self.exposure = (ns, iso)

    def lock(self):
        self.lock_calls += 1
        return {"t": "locked", "exposure_ns": self.exposure[0], "iso": self.exposure[1]}

    def capture(self, id, timeout=10.0):
        self.captures += 1
        return self._view(time.monotonic())
