import zipfile
import xml.etree.ElementTree as ET

import cv2
import numpy as np
import pytest

from lazywarp.mpcdi import Region, demo_regions, read_mpcdi, read_pfm, write_mpcdi, write_pfm


def test_pfm_round_trip(tmp_path):
    data = np.random.default_rng(0).random((5, 7, 3), dtype=np.float32)
    p = tmp_path / "a.pfm"
    write_pfm(p, data)
    assert np.array_equal(read_pfm(p), data)
    raw = p.read_bytes()
    head = b"PF\n7 5\n-1.0\n"
    assert raw.startswith(head)
    first = np.frombuffer(raw[len(head):len(head) + 12], "<f4")
    assert np.array_equal(first, data[-1, 0])


def test_mpcdi_round_trip(tmp_path):
    regs = demo_regions((3840, 1080), (1920, 1080))
    p = tmp_path / "d.mpcdi"
    write_mpcdi(p, (3840, 1080), regs)
    size, back = read_mpcdi(p)
    assert size == (3840, 1080)
    assert [r.id for r in back] == ["P1", "P2"]
    for a, b in zip(regs, back):
        assert np.allclose([a.x, a.y, a.xsize, a.ysize], [b.x, b.y, b.xsize, b.ysize], atol=1e-6)
        assert np.allclose(a.warp, b.warp, atol=1e-6)
        assert np.abs(a.alpha - b.alpha).max() <= 1 / 65535 * 3


def test_mpcdi_structure(tmp_path):
    p = tmp_path / "d.mpcdi"
    write_mpcdi(p, (3840, 1080), demo_regions((3840, 1080), (1920, 1080)))
    with zipfile.ZipFile(p) as z:
        assert set(z.namelist()) == {"mpcdi.xml", "P1_warp.pfm", "P1_alpha.png", "P2_warp.pfm", "P2_alpha.png"}
        root = ET.fromstring(z.read("mpcdi.xml"))
        alpha = cv2.imdecode(np.frombuffer(z.read("P1_alpha.png"), np.uint8), cv2.IMREAD_UNCHANGED)
    assert root.get("profile") == "2d" and root.get("version") == "2.0"
    assert root.find("display/buffer").get("Xresolution") == "3840"
    ids = {r.get("id") for r in root.iter("region")}
    assert {f.get("region") for f in root.iter("fileset")} == ids
    assert alpha.dtype == np.uint16 and alpha.shape == (1080, 1920)


def test_demo_layout():
    p1, p2 = demo_regions((3840, 1080), (1920, 1080))
    assert p1.x == 0.0 and p2.x + p2.xsize == pytest.approx(1.0)
    assert p1.xsize == p2.xsize == pytest.approx(0.55)
    assert p1.alpha[:, 0].min() == 1.0 and p1.alpha[:, -1].max() == 0.0
    # buffer column b (in buffer px) -> projector column
    W = 3840
    for b in range(int(0.45 * W) + 1, int(0.55 * W) - 1, 7):
        cols = np.arange(1920)
        a1 = np.interp((b / W - p1.x) / p1.xsize * 1919, cols, p1.alpha[500])
        a2 = np.interp((b / W - p2.x) / p2.xsize * 1919, cols, p2.alpha[500])
        assert a1 + a2 == pytest.approx(1.0, abs=1e-3)


def test_no_nan_written(tmp_path):
    r = demo_regions((3840, 1080), (1920, 1080))[0]
    r.warp[0, 0, 0] = np.nan
    with pytest.raises(ValueError):
        write_mpcdi(tmp_path / "x.mpcdi", (3840, 1080), [r])
