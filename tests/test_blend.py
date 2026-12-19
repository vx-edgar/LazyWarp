import numpy as np

from lazywarp.blend import blend_weights, projector_uv
from lazywarp.geometry import canvas_homography, canvas_quad, fit_projector_map
from tests.sim import two_by_one_rig
from tests.test_geometry import decode_proj

BUF = (640, 360)


def sim_uvs():
    rig = two_by_one_rig()
    maps = [fit_projector_map(f"P{i + 1}", *decode_proj(rig, i), rig.proj_size) for i in range(2)]
    Hc = canvas_homography(canvas_quad(maps, None))
    return [projector_uv(m, Hc) for m in maps]


def rect_uv(u0, u1, v0=0.0, v1=1.0, size=(100, 80)):
    w, h = size
    u, v = np.meshgrid(np.linspace(u0, u1, w), np.linspace(v0, v1, h))
    return np.dstack([u, v]).astype(np.float32)


def splat(uvs, ws, size=(300, 140)):  # coarser than the projectors so every cell is hit
    W, H = size
    acc, cnt = np.zeros((H, W)), np.zeros((H, W))
    for uv, w in zip(uvs, ws):
        ok = (uv[..., 0] >= 0) & (uv[..., 0] < 1) & (uv[..., 1] >= 0) & (uv[..., 1] < 1)
        x, y = (uv[..., 0][ok] * W).astype(int), (uv[..., 1][ok] * H).astype(int)
        np.add.at(acc, (y, x), w[ok])
        np.add.at(cnt, (y, x), 1)
    return acc, cnt


def test_weights_sum_to_one():
    uvs = sim_uvs()
    ws = blend_weights(uvs, BUF)
    # per-buffer-pixel sum: average each projector's weight landing there, then add projectors
    total = np.zeros((140, 300))
    seen = []
    for uv, w in zip(uvs, ws):
        a, c = splat([uv], [w])
        total += np.where(c > 0, a / np.maximum(c, 1), 0)
        seen.append(c > 0)
    import cv2
    union = np.logical_or(*seen).astype(np.uint8)
    inner = cv2.erode(union, np.ones((5, 5), np.uint8)).astype(bool)
    both_or_one = inner & (seen[0] | seen[1])
    # nearest-pixel splatting is coarse, so allow 1 % stragglers
    assert np.mean(np.abs(total[both_or_one] - 1) <= 0.02) >= 0.99


def test_single_projector_is_one():
    uv = rect_uv(-0.1, 1.1)
    (w,) = blend_weights([uv], BUF)
    inside = (uv[..., 0] > 0.02) & (uv[..., 0] < 0.98) & (uv[..., 1] > 0.02) & (uv[..., 1] < 0.98)
    outside = (uv[..., 0] < 0) | (uv[..., 0] > 1)
    assert np.allclose(w[inside], 1.0) and (w[outside] == 0).all()


def test_gap_is_black():
    a, b = rect_uv(0.0, 0.45), rect_uv(0.55, 1.0)
    wa, wb = blend_weights([a, b], BUF)
    assert np.isfinite(wa).all() and np.isfinite(wb).all()
    assert np.allclose(wa[5:-5, 5:-5], 1.0) and np.allclose(wb[5:-5, 5:-5], 1.0)


def test_outside_canvas_is_zero():
    uv = rect_uv(0.5, 1.5)
    (w,) = blend_weights([uv], BUF)
    assert (w[uv[..., 0] > 1.0] == 0).all()


def test_mask_polygon_zeroes():
    uv = rect_uv(0.0, 1.0, size=(200, 150))
    (w,) = blend_weights([uv], BUF, masks=[[(0.4, 0.4), (0.6, 0.4), (0.6, 0.6), (0.4, 0.6)]])
    tol = 2 / BUF[0]
    inside = (np.abs(uv[..., 0] - 0.5) < 0.1 - tol) & (np.abs(uv[..., 1] - 0.5) < 0.1 - tol)
    assert (w[inside] == 0).all()
