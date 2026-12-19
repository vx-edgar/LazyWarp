import numpy as np

from lazywarp.blend import blend_weights
from lazywarp.finetune import FineTune, apply_warp_offsets, export_allowed
from lazywarp.mpcdi import Region, identity_warp
from lazywarp.solve import solve
from tests.sim import outer_corners, two_by_one_rig, write_session
from tests.test_blend import BUF, sim_uvs


def _region(grid=33, size=(321, 201)):
    w, h = size
    return Region("P1", w, h, 0.0, 0.0, 1.0, 1.0, identity_warp(grid), np.ones((h, w), np.float32))


def test_zero_offsets_identity():
    r = _region()
    assert np.array_equal(apply_warp_offsets(r, np.zeros((9, 9, 2), np.float32)).warp, r.warp)


def test_single_point_moves_locally():
    r = _region()
    off = np.zeros((9, 9, 2), np.float32)
    off[4, 4] = (10, 0)
    moved = apply_warp_offsets(r, off).warp
    du = (moved[..., 0] - r.warp[..., 0]) * (r.width - 1)  # in projector px
    assert abs(du[16, 16] + 10) < 0.5  # node now samples 10 px to the left: content shifts right
    two_cells = 2 * 32 // 8
    assert abs(du[16, 16 + two_cells]) < 0.5 and abs(du[16 + two_cells, 16]) < 0.5


def test_blend_width_limits_ramp():
    uvs = sim_uvs()
    wide = blend_weights(uvs, BUF)
    narrow = blend_weights(uvs, BUF, width_px=20)
    ramp = lambda w: ((w > 0.01) & (w < 0.99)).sum()  # noqa: E731
    assert ramp(narrow[0]) < 0.6 * ramp(wide[0])
    from tests.test_blend import splat
    total = np.zeros((140, 300))
    for uv, w in zip(uvs, narrow):
        a, c = splat([uv], [w])
        total += np.where(c > 0, a / np.maximum(c, 1), 0)
    covered = total > 0
    assert np.mean(np.abs(total[covered] - 1) <= 0.02) >= 0.97


def test_finetune_json_roundtrip():
    ft = FineTune(grid=5, offsets={"P1": np.ones((5, 5, 2), np.float32)}, blend={"P2": (30.0, 1.5)}, mask_feather_px=4.0)
    back = FineTune.from_json(ft.to_json())
    assert back.grid == 5 and back.blend == {"P2": (30.0, 1.5)} and back.mask_feather_px == 4.0
    assert np.array_equal(back.offsets["P1"], ft.offsets["P1"])


def test_export_blocked():
    assert export_allowed({"P1": 0.99, "P2": 0.91}) == (False, "P2: 91% coverage (needs 95%)")
    assert export_allowed({"P1": 0.99, "P2": 0.96}) == (True, "")


def test_recapture_keeps_finetune(tmp_path):
    rig = two_by_one_rig()
    write_session(rig, tmp_path / "a", corners=outer_corners(rig))
    write_session(rig, tmp_path / "b", corners=outer_corners(rig))
    off = np.zeros((9, 9, 2), np.float32)
    off[4, 4] = (6, 0)
    ft = FineTune(offsets={"P1": off})
    _, plain, _ = solve(tmp_path / "b")
    _, kept, _ = solve(tmp_path / "b", finetune=ft)
    _, first, _ = solve(tmp_path / "a", finetune=ft)
    assert not np.allclose(kept[0].warp, plain[0].warp)
    assert np.allclose(kept[0].warp, first[0].warp, atol=1e-3)
