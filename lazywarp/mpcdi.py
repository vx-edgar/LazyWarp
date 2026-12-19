"""MPCDI 2.0 2D-profile writer and reader (the subset WATCHOUT 7 reads)."""
from __future__ import annotations

import io
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np


@dataclass
class Region:
    id: str
    width: int
    height: int
    x: float
    y: float
    xsize: float
    ysize: float
    warp: np.ndarray   # float32 (gh, gw, 2) region UV, row 0 = top
    alpha: np.ndarray  # float32 (height, width) linear weight


def _pfm_bytes(data: np.ndarray) -> bytes:
    h, w, _ = data.shape
    return f"PF\n{w} {h}\n-1.0\n".encode() + np.ascontiguousarray(data[::-1], "<f4").tobytes()


def _pfm_parse(raw: bytes) -> np.ndarray:
    buf = io.BytesIO(raw)
    assert buf.readline().strip() == b"PF"
    w, h = map(int, buf.readline().split())
    scale = float(buf.readline())
    arr = np.frombuffer(buf.read(), "<f4" if scale < 0 else ">f4").reshape(h, w, 3)
    return arr[::-1].astype(np.float32)


def write_pfm(path: Path, data: np.ndarray) -> None:
    Path(path).write_bytes(_pfm_bytes(data))


def read_pfm(path: Path) -> np.ndarray:
    return _pfm_parse(Path(path).read_bytes())


def write_mpcdi(path: Path, buffer_size: tuple[int, int], regions: list[Region], gamma: float = 2.2) -> None:
    for r in regions:
        if not (np.isfinite(r.warp).all() and np.isfinite(r.alpha).all()):
            raise ValueError(f"{r.id}: warp or alpha contains NaN/inf")
    root = ET.Element("MPCDI", profile="2d", geometry="1", version="2.0",
                      date=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    buf = ET.SubElement(ET.SubElement(root, "display"), "buffer", id="canvas",
                        Xresolution=str(buffer_size[0]), Yresolution=str(buffer_size[1]))
    files = ET.SubElement(root, "files")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for r in regions:
            ET.SubElement(buf, "region", id=r.id, Xresolution=str(r.width), Yresolution=str(r.height),
                          x=repr(float(r.x)), y=repr(float(r.y)), xsize=repr(float(r.xsize)), ysize=repr(float(r.ysize)))
            fs = ET.SubElement(files, "fileset", region=r.id)
            g = ET.SubElement(fs, "geometryWarpFile")
            ET.SubElement(g, "path").text = f"{r.id}_warp.pfm"
            ET.SubElement(g, "interpolation").text = "linear"
            a = ET.SubElement(fs, "alphaMap")
            for tag, val in (("path", f"{r.id}_alpha.png"), ("componentDepth", "1"),
                             ("bitDepth", "16"), ("gammaEmbedded", str(gamma))):
                ET.SubElement(a, tag).text = val
            warp3 = np.dstack([r.warp, np.zeros(r.warp.shape[:2], np.float32)]).astype(np.float32)
            z.writestr(f"{r.id}_warp.pfm", _pfm_bytes(warp3))
            enc = np.round(65535 * np.clip(r.alpha, 0, 1) ** (1 / gamma)).astype(np.uint16)
            z.writestr(f"{r.id}_alpha.png", cv2.imencode(".png", enc)[1].tobytes())
        ET.indent(root)
        z.writestr("mpcdi.xml", b'<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root))


def read_mpcdi(path: Path) -> tuple[tuple[int, int], list[Region]]:
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("mpcdi.xml"))
        b = root.find("display/buffer")
        size = (int(b.get("Xresolution")), int(b.get("Yresolution")))
        out = []
        for reg in b.iter("region"):
            fs = next(f for f in root.iter("fileset") if f.get("region") == reg.get("id"))
            warp = _pfm_parse(z.read(fs.findtext("geometryWarpFile/path")))[..., :2].copy()
            gamma = float(fs.findtext("alphaMap/gammaEmbedded") or 1.0)
            enc = cv2.imdecode(np.frombuffer(z.read(fs.findtext("alphaMap/path")), np.uint8), cv2.IMREAD_UNCHANGED)
            alpha = ((enc.astype(np.float32) / 65535) ** gamma).astype(np.float32)
            out.append(Region(reg.get("id"), int(reg.get("Xresolution")), int(reg.get("Yresolution")),
                              float(reg.get("x")), float(reg.get("y")), float(reg.get("xsize")),
                              float(reg.get("ysize")), warp, alpha))
    return size, out


def identity_warp(grid: int = 32) -> np.ndarray:
    u, v = np.meshgrid(np.linspace(0, 1, grid), np.linspace(0, 1, grid))
    return np.dstack([u, v]).astype(np.float32)


def demo_regions(buffer_size: tuple[int, int], proj_size: tuple[int, int]) -> list[Region]:
    w, h = proj_size
    xsize = 0.55
    regs = []
    for i, x in enumerate((0.0, 1.0 - xsize)):
        u = x + np.linspace(0, 1, w, dtype=np.float32) * xsize  # buffer u of each column
        ramp = (0.55 - u) / 0.1 if i == 0 else (u - 0.45) / 0.1
        alpha = np.tile(np.clip(ramp, 0, 1).astype(np.float32), (h, 1))
        regs.append(Region(f"P{i + 1}", w, h, x, 0.0, xsize, 1.0, identity_warp(), alpha))
    return regs
