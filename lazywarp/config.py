"""Session rig file (rig.json) written by capture and read by solve."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .errors import CalibrationError


@dataclass
class ProjectorConfig:
    id: str
    width: int
    height: int


@dataclass
class RigConfig:
    projectors: list[ProjectorConfig]
    canvas_size: tuple[int, int]
    corners: list[tuple[float, float]] | None = None
    masks: list[list[tuple[float, float]]] = field(default_factory=list)
    min_contrast: int = 30
    grid: int = 32


def load_rig(path: Path) -> RigConfig:
    d = json.loads(Path(path).read_text())
    for key in ("projectors", "canvas"):
        if key not in d:
            raise CalibrationError(f"rig file {path}: missing '{key}'")
    c = d["canvas"]
    return RigConfig([ProjectorConfig(p["id"], p["width"], p["height"]) for p in d["projectors"]],
                     (c["width"], c["height"]), c.get("corners"), c.get("masks", []),
                     d.get("min_contrast", 30), d.get("grid", 32))
