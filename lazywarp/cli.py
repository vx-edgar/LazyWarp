import argparse
import sys

from .errors import CalibrationError


def _size(s: str) -> tuple[int, int]:
    w, h = s.lower().split("x")
    return int(w), int(h)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="lazywarp")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("demo-mpcdi", help="write a 2x1 demo .mpcdi for a WATCHOUT import test")
    d.add_argument("out")
    d.add_argument("--buffer", type=_size, default=(3840, 1080))
    d.add_argument("--projector", type=_size, default=(1920, 1080))
    args = p.parse_args(argv)
    try:
        if args.cmd == "demo-mpcdi":
            from .mpcdi import demo_regions, write_mpcdi
            write_mpcdi(args.out, args.buffer, demo_regions(args.buffer, args.projector))
    except CalibrationError as e:
        print(e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
