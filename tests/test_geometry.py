import cv2
import numpy as np
import pytest

from lazywarp.errors import CalibrationError
from lazywarp.geometry import canvas_homography, canvas_quad, fit_projector_map
from lazywarp.patterns import decode, pattern_names, render_pattern
from tests.sim import two_by_one_rig


def decode_proj(rig, i):
    w, h = rig.proj_size
    caps = {n: rig.camera_view({i: render_pattern(n, w, h)}) for n in pattern_names(w, h)}
    return decode(caps, w, h)


def true_footprint(rig, i):
    w, h = rig.proj_size
    return cv2.perspectiveTransform(np.float32([[[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]]]), rig.homographies[i])[0]


def test_fit_recovers_homography():
    rig = two_by_one_rig()
    m = fit_projector_map("P1", *decode_proj(rig, 0), rig.proj_size)
    gx, gy = np.meshgrid(np.linspace(5, 314, 20), np.linspace(5, 194, 20))
    cx, cy = m.to_camera(gx.ravel(), gy.ravel())
    truth = cv2.perspectiveTransform(np.float32(np.stack([gx.ravel(), gy.ravel()], -1))[None], rig.homographies[0])[0]
    assert np.hypot(cx - truth[:, 0], cy - truth[:, 1]).max() < 0.5


def test_partial_view_raises():
    rig = two_by_one_rig()
    rig.homographies[1] = np.array([[1, 0, 260], [0, 1, 0], [0, 0, 1]], np.float64) @ rig.homographies[1]
    with pytest.raises(CalibrationError, match="P2: only"):
        fit_projector_map("P2", *decode_proj(rig, 1), rig.proj_size, min_coverage=0.95)


def test_no_valid_pixels_raises():
    bad = -np.ones((360, 640), np.int32)
    with pytest.raises(CalibrationError, match="P1"):
        fit_projector_map("P1", bad, bad, (320, 200))


def test_quad_orders_corners():
    c = [(600, 330), (20, 30), (610, 25), (15, 340)]
    q = canvas_quad([], c)
    assert q.tolist() == [[20, 30], [610, 25], [600, 330], [15, 340]]


def test_auto_quad_two_by_one():
    rig = two_by_one_rig()
    maps = [fit_projector_map(f"P{i + 1}", *decode_proj(rig, i), rig.proj_size) for i in range(2)]
    q = canvas_quad(maps, None)
    f0, f1 = true_footprint(rig, 0), true_footprint(rig, 1)
    expect = np.float32([f0[0], f1[1], f1[2], f0[3]])
    assert np.abs(q - expect).max() <= 2.0


def test_canvas_homography_corners():
    q = np.float32([[20, 30], [610, 25], [600, 330], [15, 340]])
    H = canvas_homography(q)
    out = cv2.perspectiveTransform(q[None], H)[0]
    assert np.allclose(out, [[0, 0], [1, 0], [1, 1], [0, 1]], atol=1e-6)
