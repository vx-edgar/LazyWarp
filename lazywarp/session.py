"""A calibration project: capture every projector over phone + NDI, then solve and export to WATCHOUT."""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .camera_tune import measure_latency, settle_ms
from .errors import CalibrationError
from .finetune import FineTune, export_allowed
from .mpcdi import write_mpcdi
from .patterns import decode, pattern_names, render_pattern
from .solve import load_captures, solve
from .spike import cell_coverage, check_lock
from .watchout import set_calibration_mode

EXPORT_NAME = "LazyWarp.mpcdi"


@dataclass
class Project:
    projectors: list[tuple[int, int]]
    canvas: tuple[int, int]
    watchout: tuple[str, int] | None = None
    calib_mode: bool = True
    corners: list[tuple[float, float]] | None = None
    masks: list[list[tuple[float, float]]] = field(default_factory=list)
    finetune: FineTune = field(default_factory=FineTune)
    keep_finetune: bool = True
    locked: dict | None = None
    settle_ms: int | None = None
    export_dir: Path | None = None
    coverage: dict[str, float] = field(default_factory=dict)
    advanced: dict = field(default_factory=lambda: {"min_contrast": 30, "grid": 32, "settle_override_ms": None})

    @property
    def ids(self) -> list[str]:
        return [f"P{i + 1}" for i in range(len(self.projectors))]

    def save(self, path: Path) -> None:
        d = asdict(self)
        d["finetune"] = json.loads(self.finetune.to_json())
        d["export_dir"] = str(self.export_dir) if self.export_dir else None
        Path(path).write_text(json.dumps(d, indent=2))

    @classmethod
    def load(cls, path: Path) -> "Project":
        d = json.loads(Path(path).read_text())
        d["projectors"] = [tuple(p) for p in d["projectors"]]
        d["canvas"] = tuple(d["canvas"])
        d["watchout"] = tuple(d["watchout"]) if d["watchout"] else None
        d["finetune"] = FineTune.from_json(json.dumps(d["finetune"]))
        d["export_dir"] = Path(d["export_dir"]) if d["export_dir"] else None
        return cls(**d)


def _black(size):
    return np.zeros(size[::-1], np.uint8)


def _write_rig(project: Project, session_dir: Path) -> None:
    canvas = {"width": project.canvas[0], "height": project.canvas[1], "masks": project.masks}
    if project.corners:
        canvas["corners"] = project.corners
    (session_dir / "rig.json").write_text(json.dumps({
        "projectors": [{"id": pid, "width": w, "height": h} for pid, (w, h) in zip(project.ids, project.projectors)],
        "canvas": canvas, "min_contrast": project.advanced["min_contrast"], "grid": project.advanced["grid"]}))


def session_coverage(project: Project, session_dir: Path) -> dict[str, float]:
    cov = {}
    for pid, (w, h) in zip(project.ids, project.projectors):
        if (session_dir / pid / "white.png").exists():
            px, py = decode(load_captures(session_dir / pid, w, h), w, h, project.advanced["min_contrast"])
            cov[pid] = cell_coverage(px, py, (w, h))
    return cov


def capture_all(project: Project, display, phone, session_dir: Path, only: list[int] | None = None,
                progress=lambda proj, step, total: None, sleep=time.sleep, latency_settle: float = 1.0) -> dict[str, float]:
    session_dir = Path(session_dir)
    targets = only if only is not None else list(range(len(project.ids)))
    wo = project.watchout if project.calib_mode else None
    for i, size in enumerate(project.projectors):
        display.show(project.ids[i], _black(size))
    if wo:
        set_calibration_mode(*wo, True)
    try:
        override = project.advanced.get("settle_override_ms")
        settle = override or settle_ms(measure_latency(display, phone, targets[0], settle=latency_settle))
        project.settle_ms = settle
        for i in targets:
            pid, (w, h) = project.ids[i], project.projectors[i]
            folder = session_dir / pid
            folder.mkdir(parents=True, exist_ok=True)
            names = pattern_names(w, h)
            shots = {}
            for k, name in enumerate(names):
                display.show(pid, render_pattern(name, w, h))
                sleep(settle / 1000)
                shots[name] = phone.capture(f"{pid}_{name}")
                check_lock(phone)
                progress(i, k + 1, len(names))
            display.show(pid, _black((w, h)))
            if np.abs(shots["white"].astype(np.int16) - shots["white_end"]).mean() > 8:
                raise CalibrationError(f"{pid}: camera moved or exposure changed during capture")
            for name, img in shots.items():
                cv2.imwrite(str(folder / f"{name}.png"), img)
    finally:
        for i, size in enumerate(project.projectors):
            display.show(project.ids[i], _black(size))
        if wo:
            set_calibration_mode(*wo, False)
    _write_rig(project, session_dir)
    project.coverage = session_coverage(project, session_dir)
    return project.coverage


def export(project: Project, session_dir: Path) -> Path:
    ok, why = export_allowed(project.coverage or session_coverage(project, Path(session_dir)))
    if not ok:
        raise CalibrationError(why)
    if project.export_dir is None:
        raise CalibrationError("choose the WATCHOUT Asset Watcher folder in Setup")
    _write_rig(project, Path(session_dir))  # corners/masks may have changed in Align & Blend
    size, regions, _ = solve(session_dir, finetune=project.finetune)
    project.export_dir.mkdir(parents=True, exist_ok=True)
    out = project.export_dir / EXPORT_NAME
    write_mpcdi(out, size, regions)
    return out


def _demo(project_file: str) -> None:  # pragma: no cover - hardware check
    import tempfile
    from .camera_tune import auto_tune
    from .ndi_display import NdiDisplay
    from .phone.protocol import qr_png
    from .phone.server import PhoneServer
    project = Project.load(project_file)
    server = PhoneServer()
    url = server.url(server.start())
    qr = Path(tempfile.gettempdir()) / "lazywarp-pair.png"
    qr.write_bytes(qr_png(url))
    print(f"Scan {qr} with LazyWarp Cam ({url})")
    caps = server.wait_for_phone(600)["caps"]
    display = NdiDisplay(project.projectors)
    try:
        project.locked = auto_tune(display, server, caps, len(project.projectors))
        t = time.monotonic()
        cov = capture_all(project, display, server, Path(project_file).with_suffix(".session"),
                          progress=lambda i, k, n: print(f"\rP{i + 1}: {k}/{n}", end=""))
        print(f"\ncoverage {cov}, {time.monotonic() - t:.0f} s")
        print("exported", export(project, Path(project_file).with_suffix(".session")))
        project.save(project_file)
    finally:
        display.close()
        server.stop()


if __name__ == "__main__":  # pragma: no cover
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "--demo":
        _demo(sys.argv[2])
