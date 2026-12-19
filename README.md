# LazyWarp

Phone-camera projector calibration for Dataton WATCHOUT 7. A phone on a tripod (LazyWarp Cam, iOS or Android)
photographs structured-light patterns that LazyWarp sends to each WATCHOUT display over NDI. LazyWarp solves
warp and blend and writes one MPCDI 2.0 file (2D Media profile) that WATCHOUT imports.

Five steps in the app: **Setup → Camera → Calibrate → Align & Blend → Export**.

## Run from source

```
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
lazywarp-gui
```

Tests: `pytest` (GUI tests run headless with `QT_QPA_PLATFORM=offscreen`).

## Build the Windows app

On Windows, from the repo root:

```
pip install -e ".[dev]"
pyinstaller --noconfirm --onedir --windowed --name LazyWarp LazyWarp.py
```

The app is in `dist\LazyWarp\LazyWarp.exe`; ship the whole `dist\LazyWarp` folder.

## NDI

LazyWarp sends patterns as NDI streams named `LazyWarp P1` … `LazyWarp P4` (via cyndilib). If no stream
appears in WATCHOUT, install the NDI Runtime (part of NDI Tools) from https://ndi.video. NDI® is a registered
trademark of Vizrt NDI AB; the NDI runtime is under the NDI licence and is not redistributed by this project.

In WATCHOUT, put each stream name into the matching display's **NDI Calibration Stream** property (Setup shows the
names with a Copy button).

## Phone apps

See `android/README.md` and `ios/README.md`.
