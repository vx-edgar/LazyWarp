import numpy as np

from lazywarp.patterns import decode, pattern_names, render_pattern
from tests.sim import SimRig, two_by_one_rig


def test_pattern_names_count():
    assert len(pattern_names(300, 170)) == 3 + 2 * (9 + 8)


def test_gray_adjacent_columns_differ_by_one_bit():
    names = [n for n in pattern_names(300, 170) if n.startswith("x") and n.endswith("p")]
    bits = np.stack([render_pattern(n, 300, 170)[0] > 0 for n in names])  # (nbits, 300)
    diff = (bits[:, 1:] != bits[:, :-1]).sum(axis=0)
    assert (diff == 1).all()


def test_decode_identity():
    caps = {n: render_pattern(n, 300, 170) for n in pattern_names(300, 170)}
    px, py = decode(caps, 300, 170)
    r, c = np.mgrid[0:170, 0:300]
    assert (px == c).all() and (py == r).all()


def _sim_captures(rig: SimRig, proj: int):
    w, h = rig.proj_size
    return {n: rig.camera_view({proj: render_pattern(n, w, h)}) for n in pattern_names(w, h)}


def test_decode_through_sim():
    import cv2
    rig = two_by_one_rig()
    w, h = rig.proj_size
    px, py = decode(_sim_captures(rig, 0), w, h)
    H = rig.homographies[0]
    foot = np.zeros(rig.cam_size[::-1], np.uint8)
    corners = cv2.perspectiveTransform(np.float32([[[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]]]), H)
    cv2.fillPoly(foot, [np.round(corners[0]).astype(np.int32)], 1)
    inner = cv2.erode(foot, np.ones((7, 7), np.uint8)).astype(bool)
    outer = ~cv2.dilate(foot, np.ones((7, 7), np.uint8)).astype(bool)
    cy, cx = np.nonzero(inner)
    truth = cv2.perspectiveTransform(np.float32(np.stack([cx, cy], -1))[None], np.linalg.inv(H))[0]
    err = np.hypot(px[cy, cx] - truth[:, 0], py[cy, cx] - truth[:, 1])
    assert (err <= 1.5).mean() >= 0.98
    assert (px[outer] == -1).all()


def test_low_contrast_is_invalid():
    rig = two_by_one_rig()
    rig.ambient = 0.9
    w, h = rig.proj_size
    px, py = decode(_sim_captures(rig, 0), w, h)
    assert (px == -1).all() and (py == -1).all()
