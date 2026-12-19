"""WATCHOUT 7 external calibration mode (Operative external port, input `displaycalibration`)."""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from .errors import CalibrationError


def set_calibration_mode(host: str, port: int, on: bool, timeout: float = 3.0) -> None:
    # shortcut: body shape inferred from the Dataton docs; the spike (Task 6) confirms it on a real Operative.
    req = urllib.request.Request(
        f"http://{host}:{port}/v0/inputs",
        data=json.dumps({"displaycalibration": 1.0 if on else 0.0}).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout):
            pass
    except (urllib.error.URLError, OSError) as e:
        raise CalibrationError(f"WATCHOUT {host}:{port}: {getattr(e, 'reason', e)}") from e
