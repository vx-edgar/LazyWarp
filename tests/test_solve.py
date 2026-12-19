import json

import cv2
import numpy as np
import pytest

from lazywarp.errors import CalibrationError
from lazywarp.geometry import canvas_homography
from lazywarp.mpcdi import read_mpcdi, write_mpcdi
from lazywarp.render import render_projector
from lazywarp.solve import solve
from tests.sim import outer_corners, two_by_one_rig, two_by_two_rig, write_session


def _region_uv(region, px, py):
    """Buffer UV of projector pixels via the region warp grid (bilinear)."""
    gh, gw, _ = region.warp.shape
    gx = px * (gw - 1) / (region.width - 1)
    gy = py * (gh - 1) / (region.height - 1)
    u = cv2.remap(region.warp[..., 0], gx.astype(np.float32), gy.astype(np.float32), cv2.INTER_LINEAR)
    v = cv2.remap(region.warp[..., 1], gx.astype(np.float32), gy.astype(np.float32), cv2.INTER_LINEAR)
    return region.x + u * region.xsize, region.y + v * region.ysize


def test_solve_geometry_2x1(tmp_path):
    rig = two_by_one_rig()
    corners = outer_corners(rig)
    write_session(rig, tmp_path, corners=corners)
    _, regions, cov = solve(tmp_path)
    Hc = canvas_homography(corners)
    rng = np.random.default_rng(1)
    for i, r in enumerate(regions):
        p = rng.uniform([0, 0], [r.width - 1, r.height - 1], (200, 2)).astype(np.float32)
        truth = cv2.perspectiveTransform(cv2.perspectiveTransform(p[None], rig.homographies[i]), Hc)[0]
        u, v = _region_uv(r, p[:, 0][None], p[:, 1][None])
        inside = (truth >= 0.01).all(1) & (truth <= 0.99).all(1)
        err = np.hypot(u[0] - truth[:, 0], v[0] - truth[:, 1])[inside]
        assert err.max() < 0.002
        assert cov[r.id] >= 0.95


def _seam_check(rig, regions, size, corners):
    W, H = size
    acc = np.zeros(rig.cam_size[::-1], np.float32)
    for i, r in enumerate(regions):
        img = render_projector(np.ones((H, W), np.float32), size, r)
        acc += cv2.warpPerspective(img, rig.homographies[i], rig.cam_size)
    quad = np.zeros_like(acc, np.uint8)
    cv2.fillPoly(quad, [np.round(corners).astype(np.int32)], 1)
    inner = cv2.erode(quad, np.ones((7, 7), np.uint8))       # 3 px inside every edge
    outer = 1 - cv2.dilate(quad, np.ones((7, 7), np.uint8))  # 3 px outside
    vals = acc[inner.astype(bool)]
    assert np.mean(np.abs(vals - 1) <= 0.05) >= 0.995
    assert (acc[outer.astype(bool)] < 0.02).all()


def test_solve_seams_2x1(tmp_path):
    rig = two_by_one_rig(noise=0.0)
    corners = outer_corners(rig)
    write_session(rig, tmp_path, corners=corners)
    size, regions, _ = solve(tmp_path)
    _seam_check(rig, regions, size, corners)


def test_solve_2x2(tmp_path):
    rig = two_by_two_rig(noise=0.0)
    corners = outer_corners(rig)
    write_session(rig, tmp_path, corners=corners)
    size, regions, _ = solve(tmp_path)
    assert len(regions) == 4
    _seam_check(rig, regions, size, corners)


def test_export_reads_back(tmp_path):
    rig = two_by_one_rig()
    write_session(rig, tmp_path / "s", corners=outer_corners(rig))
    size, regions, _ = solve(tmp_path / "s")
    write_mpcdi(tmp_path / "o.mpcdi", size, regions)
    size2, back = read_mpcdi(tmp_path / "o.mpcdi")
    content = np.tile(np.linspace(0, 1, size[0], dtype=np.float32), (size[1], 1))
    for a, b in zip(regions, back):
        assert np.abs(render_projector(content, size, a) - render_projector(content, size2, b)).max() < 1 / 255


def test_rig_missing_canvas(tmp_path):
    rig = two_by_one_rig()
    write_session(rig, tmp_path)
    cfg = json.loads((tmp_path / "rig.json").read_text())
    del cfg["canvas"]
    (tmp_path / "rig.json").write_text(json.dumps(cfg))
    with pytest.raises(CalibrationError, match="canvas"):
        solve(tmp_path)
