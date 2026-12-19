# LazyWarp MVP: design

Status: draft written from the project chat on 2026-12-15. Decisions marked **(default)** were chosen by Claude and are open for Edgar to change.

## Goal

Calibrate 2 to 4 projectors on a **flat** screen with a phone camera, and export one `.mpcdi` file (VESA MPCDI 2.0, 2D Media profile) holding warp, blend and mask that Dataton WATCHOUT 7 imports.

## What WATCHOUT 7 reads (checked 2026-12-15, docs.dataton.com, WATCHOUT 7.8.2 guide)

- MPCDI v1.0 and v2.0, **2D Media profile only**. 3D, Advanced 3D and Shader Lamp files import but render wrong.
- Reads: `geometryWarpFile` (PFM, 2D UV map, Level 1 ≤32×32 grid or Level 2 per-pixel), `alphaMap` (PNG, 1 or 3 channels, 8 or 16 bit, `gammaEmbedded` applied), `betaMap` (optional), `display/buffer/region` resolutions, one encode gamma.
- Ignores: `frustum`, `coordinateFrame`, `distortionMap`, LUTs, `extensionSet`.

So "everything MPCDI 2.0 carries" reduces, for WATCHOUT, to warp + alpha (+ optional beta). The MVP writes exactly that.

## Architecture

1. **Desktop app (Python)** does everything: shows structured-light patterns on each projector, grabs camera frames, decodes, solves, blends, exports. **(default)**
2. **Phone = camera.** MVP reaches the phone as a webcam through existing apps (iPhone Continuity Camera on a Mac; DroidCam, Iriun or Camo on Android/Windows) via OpenCV. Phone on a tripod, exposure/focus/white balance locked in that app. **(default)**
3. A **native phone capture app** (Android and iOS, manual exposure lock, higher-quality stills) is a **separate, later plan**. It plugs into the same `CaptureSource` interface.

## Pipeline

1. **Capture:** per projector (others black): white, black, Gray-code column and row patterns each with inverse, then white again. Grayscale frames saved to a session folder.
2. **Decode:** per camera pixel, projector (x, y) or invalid. Bit = positive > inverse. Valid only where white − black ≥ `min_contrast` (default 30 of 255).
3. **Projector map:** bin decoded pixels into 8×8 projector cells, fit a RANSAC homography projector→camera, add a smoothed residual mesh (handles projector lens non-linearity), fill gaps from the homography.
4. **Canvas:** the content area is a quad in the camera image (screen corners from the rig file, or auto: convex hull of all lit areas reduced to 4 points). A homography maps it to buffer UV [0,1]². Buffer resolution comes from the rig file (e.g. 3840×1080); a single uncalibrated view cannot know the screen's real aspect.
5. **Blend + mask:** distance-to-edge weights per projector in canvas space, normalised to sum to 1 in linear light. Outside the canvas or inside a user mask polygon: alpha 0.
6. **Export:** one region per projector. Region rect = bounding box of the projector's lit UV, so WATCHOUT renders each display at full resolution. Warp grid 32×32 (Level 1), UV relative to the region, top-left origin. Alpha 16-bit 1-channel PNG at projector resolution, `gammaEmbedded` 2.2. No beta map.
7. **Preview:** show a test grid on the projectors through the computed warp and blend, before going into WATCHOUT.

## Out of scope for the MVP

Curved screens, domes, 3D profiles, frustum/pose export, beta (black-level) maps, colour/LUT matching, multiple camera positions, a GUI, the native phone app.

## Open risk

No public source pins the exact 2D-profile XML attribute names, PFM row order and UV origin; sources disagree (`Xresolution` vs `xResolution`). The first task builds a demo file and checks it against a real VIOSO or Scalable MPCDI 2.0 export and a WATCHOUT 7 import before anything else is built on it.
