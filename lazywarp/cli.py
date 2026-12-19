import argparse
import sys

from .errors import CalibrationError


def _size(s: str) -> tuple[int, int]:
    w, h = s.lower().split("x")
    return int(w), int(h)


def _spike(args) -> None:  # pragma: no cover - hardware
    import json
    from pathlib import Path
    from .ndi_display import NdiDisplay
    from .phone.protocol import qr_png
    from .phone.server import PhoneServer
    from .spike import run_spike
    server = PhoneServer()
    url = server.url(server.start())
    Path(args.out).mkdir(parents=True, exist_ok=True)
    (Path(args.out) / "pair.png").write_bytes(qr_png(url))
    print(f"Scan {Path(args.out) / 'pair.png'} with LazyWarp Cam ({url})")
    caps = server.wait_for_phone(600)["caps"]
    if not caps.get("manual_sensor"):
        raise CalibrationError("phone: this phone does not allow manual camera control")
    display = NdiDisplay([args.projector])
    print("Set the WATCHOUT display's NDI Calibration Stream to: LazyWarp P1")
    wo = None
    if args.watchout:
        host, port = args.watchout.rsplit(":", 1)
        wo = (host, int(port))
    try:
        print(json.dumps(run_spike(display, server, caps, args.projector, Path(args.out), wo), indent=2))
    finally:
        display.close()
        server.stop()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="lazywarp")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("demo-mpcdi", help="write a 2x1 demo .mpcdi for a WATCHOUT import test")
    d.add_argument("out")
    d.add_argument("--buffer", type=_size, default=(3840, 1080))
    d.add_argument("--projector", type=_size, default=(1920, 1080))
    sp = sub.add_parser("spike", help="milestone-1 test: phone + one projector over NDI")
    sp.add_argument("--projector", type=_size, default=(1920, 1080))
    sp.add_argument("--watchout", help="Operative HOST:PORT for calibration mode")
    sp.add_argument("-o", "--out", default="spike")
    args = p.parse_args(argv)
    try:
        if args.cmd == "demo-mpcdi":
            from .mpcdi import demo_regions, write_mpcdi
            write_mpcdi(args.out, args.buffer, demo_regions(args.buffer, args.projector))
        elif args.cmd == "spike":
            _spike(args)
    except CalibrationError as e:
        print(e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
