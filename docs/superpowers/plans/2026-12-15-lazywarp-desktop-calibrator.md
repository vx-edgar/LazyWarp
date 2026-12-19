# LazyWarp Desktop Calibrator Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Python command-line tool that calibrates 2 to 4 projectors on a flat screen from a phone camera and writes a `.mpcdi` (MPCDI 2.0, 2D profile) that WATCHOUT 7 imports.

**Architecture:** One package, `lazywarp`, split by pipeline stage: patterns/decode, geometry, blend, MPCDI I/O, reference renderer, capture, CLI. Every stage is tested against a synthetic camera simulator with known ground truth, so the whole pipeline runs in CI with no hardware. Hardware enters only through two small interfaces (`Display`, `CaptureSource`).

**Tech Stack:** Python ≥ 3.11, numpy, opencv-python, pytest. No other runtime dependencies.

**Spec:** `docs/superpowers/specs/2026-12-15-lazywarp-mvp-design.md`

## Global Constraints

- Runtime dependencies: `numpy`, `opencv-python` only. Dev: `pytest`. Standard library for XML (`xml.etree.ElementTree`) and zip (`zipfile`).
- Output: a zip named `*.mpcdi` with `mpcdi.xml` at the archive root; MPCDI `version="2.0"`, `profile="2d"`.
- Warp: `PF` (3-channel) float32 PFM, little-endian (scale `-1.0`), rows stored bottom-to-top as the PFM format requires; channel 0 = u, 1 = v, 2 = 0.0. Grid 32×32 by default (Level 1). No NaN anywhere; out-of-canvas points keep finite values and get alpha 0.
- Warp grid node (i, j) samples projector pixel (i·(W−1)/(gw−1), j·(H−1)/(gh−1)). UV is relative to the region, origin top-left, v pointing down.
- Alpha: 1-channel 16-bit PNG at projector resolution, stored value `round(65535 · w^(1/γ))`, `gammaEmbedded` γ = 2.2 by default, where w is the linear-light weight.
- Region rect (x, y, xsize, ysize) = bounding box of the projector's alpha > 0 UV, clipped to [0, 1]; buffer = canvas resolution from the rig file.
- Supported setups: 1 to 4 projectors, flat screen, one fixed camera that sees every projector fully.
- All errors the user can cause raise `lazywarp.errors.CalibrationError` with a message naming the projector id and the cause; the CLI prints it and exits 2.

## Review Focus

1. **WATCHOUT reads our file differently than we wrote it** (row order, UV origin, region placement, attribute names): a 2×1 demo file must import with the left half of the content on P1 and the right half on P2, upright. Pinned by Task 1's golden-structure test and its manual WATCHOUT gate.
2. **A projector is partly outside the camera view:** solve stops with `CalibrationError` naming the projector and its visible percentage, instead of exporting a warp extrapolated into nowhere. Test in Task 3.
3. **Too little contrast** (room lights on, camera too dark, projector shutter closed): decode marks pixels invalid instead of guessing, and solve reports which projector had too few valid pixels. Tests in Tasks 2 and 3.
4. **The camera moved or its exposure drifted during capture:** the white frames taken at the start and the end of each projector disagree, and capture stops with a clear error. Test in Task 6.
5. **A single projector, or projectors with a gap between them:** blend gives alpha 1 where only one projector covers, black (alpha 0) in the gap, and never divides by zero. Test in Task 4.

---

### Task 1: Package skeleton, MPCDI writer/reader and demo file

**Files:**
- Create: `pyproject.toml`, `lazywarp/__init__.py`, `lazywarp/errors.py`, `lazywarp/mpcdi.py`, `lazywarp/cli.py`
- Test: `tests/test_mpcdi.py`

**Interfaces:**
- Produces:
  - `class CalibrationError(Exception)` in `lazywarp/errors.py`
  - `@dataclass Region` in `lazywarp/mpcdi.py`: `id: str`, `width: int`, `height: int` (projector pixels), `x: float`, `y: float`, `xsize: float`, `ysize: float` (normalised in buffer), `warp: np.ndarray` float32 `(gh, gw, 2)` region UV, row 0 = top, `alpha: np.ndarray` float32 `(height, width)` linear weight in [0, 1]
  - `write_pfm(path: Path, data: np.ndarray) -> None` and `read_pfm(path: Path) -> np.ndarray` (arrays are top-row-first `(h, w, 3)` float32)
  - `write_mpcdi(path: Path, buffer_size: tuple[int, int], regions: list[Region], gamma: float = 2.2) -> None`
  - `read_mpcdi(path: Path) -> tuple[tuple[int, int], list[Region]]` (decodes gamma back to linear)
  - `demo_regions(buffer_size: tuple[int, int], proj_size: tuple[int, int]) -> list[Region]`: two projectors side by side, 10 % overlap, linear ramps, identity warp
  - CLI entry point `lazywarp = "lazywarp.cli:main"`, subcommand `lazywarp demo-mpcdi OUT --buffer 3840x1080 --projector 1920x1080`

The XML is written from this template (attribute names from the VESA reference library):

```xml
<?xml version="1.0" encoding="utf-8"?>
<MPCDI profile="2d" geometry="1" version="2.0" date="2026-12-15 10:00:00">
  <display>
    <buffer id="canvas" Xresolution="3840" Yresolution="1080">
      <region id="P1" Xresolution="1920" Yresolution="1080" x="0.0" y="0.0" xsize="0.55" ysize="1.0"/>
    </buffer>
  </display>
  <files>
    <fileset region="P1">
      <geometryWarpFile><path>P1_warp.pfm</path><interpolation>linear</interpolation></geometryWarpFile>
      <alphaMap><path>P1_alpha.png</path><componentDepth>1</componentDepth><bitDepth>16</bitDepth><gammaEmbedded>2.2</gammaEmbedded></alphaMap>
    </fileset>
  </files>
</MPCDI>
```

- [ ] **Step 1: Write the failing tests** in `tests/test_mpcdi.py`:
  - `test_pfm_round_trip`: random `(5, 7, 3)` float32 → `write_pfm` → `read_pfm` equal; file starts with `b"PF\n7 5\n-1.0\n"`; the first 12 data bytes are the values of the **last** row's first pixel (bottom-up storage).
  - `test_mpcdi_round_trip`: `demo_regions((3840, 1080), (1920, 1080))` → `write_mpcdi` → `read_mpcdi`: same buffer size, ids `["P1", "P2"]`, region rects equal to 1e-6, warp equal to 1e-6, alpha equal to within 1/65535 after gamma round trip.
  - `test_mpcdi_structure`: open the zip: names are exactly `{"mpcdi.xml", "P1_warp.pfm", "P1_alpha.png", "P2_warp.pfm", "P2_alpha.png"}`; root attrs `profile == "2d"`, `version == "2.0"`; `buffer` has `Xresolution="3840"`; each `fileset/@region` matches a `region/@id`; `cv2.imread(alpha, IMREAD_UNCHANGED)` has dtype uint16 and shape `(1080, 1920)`.
  - `test_demo_layout`: P1 region `x == 0.0`; P2 region `x + xsize == 1.0`; P1 `xsize == P2.xsize == 0.55`; P1 alpha at the left column is 1.0 and at the right column is 0.0; P1 alpha + P2 alpha over the overlap, sampled at the same buffer column, sums to 1 within 1e-3.
  - `test_no_nan_written`: `write_mpcdi` with a region whose warp contains NaN raises `ValueError`.
- [ ] **Step 2: Run** `pytest tests/test_mpcdi.py -v`. Expected: FAIL (`ModuleNotFoundError: lazywarp`).
- [ ] **Step 3: Implement** `pyproject.toml` (setuptools, Python ≥ 3.11, deps from Global Constraints), `errors.py`, `mpcdi.py`, and `cli.py` with `argparse` subcommands (only `demo-mpcdi` for now; `main()` catches `CalibrationError`, prints it, returns exit code 2). Alpha PNG via `cv2.imwrite` on uint16; XML via `ElementTree`.
- [ ] **Step 4: Run** `pytest tests/test_mpcdi.py -v`. Expected: 5 passed.
- [ ] **Step 5: Golden check (manual gate, blocks Task 5).** Get one real MPCDI 2.0 2D export from VIOSO, Scalable or Fly Elise (Edgar). Unzip and compare with ours: root attributes, `Xresolution` casing, `fileset` placement, PFM row order (is the first stored row the top or the bottom of the projector?), UV origin, region rect convention. Any difference: change `mpcdi.py` to match the real file, update `test_mpcdi_structure`, and record the finding in the spec's "Open risk" section. Then run `lazywarp demo-mpcdi demo.mpcdi`, import into WATCHOUT 7 with two 1920×1080 displays, play a numbered grid: P1 shows the left 55 % upright, P2 the right 55 %, soft overlap without a bright band. Record pass/fail in the spec.
- [ ] **Step 6: Commit** `git add -A && git commit -m "MPCDI 2D writer, reader and demo file"`

### Task 2: Gray-code patterns, decoder and camera simulator

**Files:**
- Create: `lazywarp/patterns.py`, `tests/sim.py`
- Test: `tests/test_patterns.py`

**Interfaces:**
- Produces:
  - `pattern_names(width: int, height: int) -> list[str]`: `"white"`, `"black"`, then `"x{bit:02d}p"`, `"x{bit:02d}n"` for each column bit (MSB first), then the same with `"y"`, then `"white_end"`. Bits per axis: `ceil(log2(size))`.
  - `render_pattern(name: str, width: int, height: int) -> np.ndarray` uint8 `(height, width)`: 255 where the Gray code bit of the column (or row) is 1 for `p`, inverted for `n`.
  - `decode(captures: dict[str, np.ndarray], width: int, height: int, min_contrast: int = 30) -> tuple[np.ndarray, np.ndarray]`: int32 `proj_x`, `proj_y` of camera shape, −1 where invalid. Invalid where `white − black < min_contrast` or the decoded coordinate ≥ size.
  - `tests/sim.py`: `@dataclass SimRig(proj_size: tuple[int, int], cam_size: tuple[int, int], homographies: list[np.ndarray], gamma: float = 2.2, ambient: float = 0.03, noise: float = 0.01, seed: int = 0)` with `camera_view(rig, lit: dict[int, np.ndarray]) -> np.ndarray` uint8 grayscale: each projector image is linearised with γ, warped projector→camera with `cv2.warpPerspective`, summed, ambient and Gaussian noise added, re-encoded with γ. Also `two_by_one_rig() -> SimRig` (two 320×200 projectors, 640×360 camera, ~12 % overlap, mild keystone) used by later tasks.
- [ ] **Step 1: Write the failing tests:**
  - `test_pattern_names_count`: `len(pattern_names(300, 170)) == 3 + 2 * (9 + 8)`.
  - `test_gray_adjacent_columns_differ_by_one_bit`: for 300 wide, the stacked `p` bits of columns c and c+1 differ in exactly one bit for every c.
  - `test_decode_identity`: captures = the patterns themselves at 300×170 (camera = projector) → `proj_x[r, c] == c` and `proj_y[r, c] == r` everywhere.
  - `test_decode_through_sim`: render every pattern through `two_by_one_rig()` for projector 0 only; for camera pixels inside the true footprint shrunk by 3 px, `|proj − H⁻¹(cam)| ≤ 1.5` px for ≥ 98 % of them; pixels outside the footprint are −1.
  - `test_low_contrast_is_invalid` (Review Focus 3): same with `ambient=0.9` so white − black < 30 → every pixel −1.
- [ ] **Step 2: Run** `pytest tests/test_patterns.py -v`. Expected: FAIL (import error).
- [ ] **Step 3: Implement** `patterns.py` (vectorised numpy; Gray code `g = v ^ (v >> 1)`, decode by cumulative XOR from MSB) and `tests/sim.py`.
- [ ] **Step 4: Run** `pytest tests/test_patterns.py -v`. Expected: 5 passed.
- [ ] **Step 5: Commit** `git commit -am "Gray-code patterns, decoder, camera simulator"` (add new files first).

### Task 3: Projector map and canvas

**Files:**
- Create: `lazywarp/geometry.py`
- Test: `tests/test_geometry.py`

**Interfaces:**
- Consumes: `decode` output from Task 2; `CalibrationError`.
- Produces:
  - `@dataclass ProjectorMap`: `id: str`, `size: tuple[int, int]`, `H: np.ndarray` (3×3 projector→camera), `residual: np.ndarray` float32 `(ch, cw, 2)` camera-pixel offsets on the 8×8-cell grid; method `to_camera(px: np.ndarray, py: np.ndarray) -> tuple[np.ndarray, np.ndarray]` = H applied, plus bilinearly sampled residual.
  - `fit_projector_map(proj_id: str, proj_x: np.ndarray, proj_y: np.ndarray, size: tuple[int, int], cell: int = 8, min_coverage: float = 0.9) -> ProjectorMap`. Bin valid pixels per cell (`np.add.at`, mean camera and mean projector position), `cv2.findHomography(..., cv2.RANSAC, 2.0)`, residual = cell means − H(cell projector means), smoothed by a 3×3 masked Gaussian, empty cells 0. Raises `CalibrationError(f"{proj_id}: only {pct}% of the projector is visible to the camera")` when filled cells / total cells < `min_coverage`.
  - `canvas_quad(maps: list[ProjectorMap], corners: list[tuple[float, float]] | None) -> np.ndarray` float32 (4, 2) camera px ordered TL, TR, BR, BL. With `corners`, just orders them. Without: convex hull of all projector borders (sampled via `to_camera`), `cv2.approxPolyDP` with ε growing by 0.5 % of perimeter until 4 points; raise `CalibrationError("could not find 4 screen corners; set canvas.corners in the rig file")` if never 4.
  - `canvas_homography(quad: np.ndarray) -> np.ndarray`: camera px → buffer UV [0,1]².
- [ ] **Step 1: Write the failing tests:**
  - `test_fit_recovers_homography`: decode `two_by_one_rig()` projector 0, fit; `to_camera` on a 20×20 grid of projector pixels is within 0.5 camera px of the true H.
  - `test_partial_view_raises` (Review Focus 2): shift projector 1's true homography so 40 % of it falls outside the camera → `pytest.raises(CalibrationError, match="P2: only")`.
  - `test_no_valid_pixels_raises` (Review Focus 3): all −1 input → `CalibrationError` naming the projector.
  - `test_quad_orders_corners`: corners given shuffled come back TL, TR, BR, BL.
  - `test_auto_quad_two_by_one`: auto quad of the sim rig is within 2 px of the hull of the two true footprints' outer corners.
  - `test_canvas_homography_corners`: TL → (0, 0), BR → (1, 1) within 1e-6.
- [ ] **Step 2: Run** `pytest tests/test_geometry.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `geometry.py` as specified.
- [ ] **Step 4: Run** `pytest tests/test_geometry.py -v`. Expected: 6 passed.
- [ ] **Step 5: Commit** `git add -A && git commit -m "Projector map fit and canvas"`

### Task 4: Blend and mask

**Files:**
- Create: `lazywarp/blend.py`
- Test: `tests/test_blend.py`

**Interfaces:**
- Consumes: `ProjectorMap.to_camera`, `canvas_homography` from Task 3.
- Produces:
  - `projector_uv(pmap: ProjectorMap, Hc: np.ndarray) -> np.ndarray` float32 `(h, w, 2)` buffer UV of every projector pixel.
  - `blend_weights(uvs: list[np.ndarray], buffer_size: tuple[int, int], masks: list[list[tuple[float, float]]] | None = None) -> list[np.ndarray]` float32 `(h, w)` per projector. Rasterise each projector's footprint (its UV border, `cv2.fillPoly`) on the buffer grid, AND with the canvas [0,1]² and NOT the mask polygons (UV coordinates), `cv2.distanceTransform` per footprint, sample every projector's distance at each pixel's UV (`cv2.remap`, linear), weight = d_i / Σ d_j, 0 where Σ d_j = 0.
- [ ] **Step 1: Write the failing tests:**
  - `test_weights_sum_to_one`: sim rig 2×1 → for every buffer pixel covered by at least one projector (2 px inside the union border), Σ of each projector's weight at that buffer pixel (sampled back through its UV) = 1 ± 0.02.
  - `test_single_projector_is_one` (Review Focus 5): one projector → weight 1 for every pixel inside the canvas, 0 outside.
  - `test_gap_is_black` (Review Focus 5): two projectors with a 20 px gap → no NaN or inf, each projector's weight is 1 in its interior; buffer pixels in the gap are covered by no weight.
  - `test_outside_canvas_is_zero`: projector pixels with UV outside [0,1]² have weight 0.
  - `test_mask_polygon_zeroes`: mask `[(0.4, 0.4), (0.6, 0.4), (0.6, 0.6), (0.4, 0.6)]` → weights 0 for pixels whose UV falls inside it (1 px tolerance).
- [ ] **Step 2: Run** `pytest tests/test_blend.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `blend.py` as specified.
- [ ] **Step 4: Run** `pytest tests/test_blend.py -v`. Expected: 5 passed.
- [ ] **Step 5: Commit** `git add -A && git commit -m "Distance blend and masks"`

### Task 5: Solve pipeline, reference renderer, `lazywarp solve`

Requires Task 1 Step 5 passed (export conventions confirmed).

**Files:**
- Create: `lazywarp/config.py`, `lazywarp/solve.py`, `lazywarp/render.py`
- Modify: `lazywarp/cli.py`
- Test: `tests/test_solve.py`

**Interfaces:**
- Consumes: Tasks 1 to 4 as declared above.
- Produces:
  - `config.py`: `@dataclass ProjectorConfig(id: str, x: int, y: int, width: int, height: int)` (desktop position of its output), `@dataclass RigConfig(projectors: list[ProjectorConfig], canvas_size: tuple[int, int], corners: list[tuple[float, float]] | None = None, masks: list[list[tuple[float, float]]] = field(default_factory=list), camera_index: int = 0, settle_ms: int = 300, flush_frames: int = 5, avg_frames: int = 3, min_contrast: int = 30, grid: int = 32)`; `load_rig(path: Path) -> RigConfig` reading JSON shaped `{"projectors": [...], "canvas": {"width": 3840, "height": 1080, "corners": [[x, y] ×4]?, "masks": [[[u, v], ...]]?}, "camera": {"index": 0}, ...}`; missing required keys raise `CalibrationError` naming the key.
  - `solve.py`: `solve(session_dir: Path) -> tuple[tuple[int, int], list[Region]]`. Reads `session_dir/rig.json` and `session_dir/<projector id>/<pattern>.png`, runs decode → fit → canvas → uv → blend, builds each `Region` (rect and region-relative grid per Global Constraints).
  - `render.py`: `render_projector(content: np.ndarray, buffer_size: tuple[int, int], region: Region) -> np.ndarray` float32 linear `(height, width[, 3])`: sample warp grid bilinearly at each projector pixel, map region UV → buffer pixel, `cv2.remap` content, multiply by alpha. This is the reference reading of our own export.
  - CLI: `lazywarp solve SESSION_DIR -o OUT.mpcdi`.
- [ ] **Step 1: Write the failing tests** (sessions are written by a helper that renders every pattern through `SimRig` into the session folder layout above):
  - `test_solve_geometry_2x1`: export UV at 200 random projector pixels vs ground truth `Hc_true(H_true(p))` (corners given in the rig file) → max error < 0.002.
  - `test_solve_seams_2x1`: `render_projector` white content for each region, push each through the sim rig (linear, no noise), sum in camera space → inside the canvas quad shrunk by 3 px, brightness 1 ± 0.05; outside the quad < 0.02.
  - `test_solve_2x2`: four 256×160 projectors in a 2×2 grid with overlaps → same seam check passes.
  - `test_export_reads_back`: `solve` → `write_mpcdi` → `read_mpcdi` → `render_projector` gives the same image as from the in-memory regions (max diff < 1/255).
  - `test_rig_missing_canvas`: rig JSON without `canvas` → `CalibrationError` mentioning `canvas`.
- [ ] **Step 2: Run** `pytest tests/test_solve.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `config.py`, `solve.py`, `render.py`, and the `solve` subcommand.
- [ ] **Step 4: Run** `pytest -v` (full suite). Expected: all passed.
- [ ] **Step 5: Commit** `git add -A && git commit -m "Solve pipeline, renderer, solve command"`

### Task 6: Capture and preview on real hardware

**Files:**
- Create: `lazywarp/capture.py`
- Modify: `lazywarp/cli.py`
- Test: `tests/test_capture.py`

**Interfaces:**
- Consumes: `RigConfig`, `pattern_names`, `render_pattern`, `read_mpcdi`, `render_projector`.
- Produces:
  - `class Display(Protocol)`: `show(projector_id: str, image: np.ndarray) -> None`, `close() -> None`. `OpenCVDisplay(rig)`: one borderless fullscreen `cv2.namedWindow` per projector, moved to its `x, y`.
  - `class CaptureSource(Protocol)`: `grab() -> np.ndarray` uint8 grayscale. `WebcamSource(index: int)`: `cv2.VideoCapture`, tries `CAP_PROP_AUTO_EXPOSURE` off, converts BGR → gray.
  - `run_capture(rig: RigConfig, display: Display, source: CaptureSource, out_dir: Path, sleep=time.sleep) -> Path`: for each projector, black on all others, then each pattern: show, `sleep(settle_ms/1000)`, discard `flush_frames`, average `avg_frames`, save PNG. Writes `out_dir/rig.json`. After each projector, if `mean(|white − white_end|) > 8` raise `CalibrationError(f"{id}: camera moved or exposure changed during capture")`. Warn (stderr) if more than 2 % of `white` pixels are 255.
  - `run_preview(rig: RigConfig, mpcdi_path: Path, display: Display) -> None`: renders a numbered grid buffer through each region and shows it until a key press.
  - CLI: `lazywarp capture RIG.json -o SESSION_DIR`, `lazywarp preview RIG.json SHOW.mpcdi`.
- [ ] **Step 1: Write the failing tests** with `FakeDisplay` (records the last image per projector) and `SimSource` (returns `camera_view` of what `FakeDisplay` currently shows), `sleep=lambda s: None`:
  - `test_capture_then_solve`: `run_capture` with the 2×1 sim rig → `solve(out_dir)` passes the Task 5 geometry check.
  - `test_capture_file_layout`: every name from `pattern_names` exists as `<id>/<name>.png` for each projector, plus `rig.json`.
  - `test_others_black`: while P1 patterns are shown, P2's last image is all zeros.
  - `test_drift_raises` (Review Focus 4): `SimSource` that brightens by 20 levels after half the frames → `CalibrationError` matching `"camera moved or exposure changed"`.
- [ ] **Step 2: Run** `pytest tests/test_capture.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `capture.py` and the two subcommands.
- [ ] **Step 4: Run** `pytest -v`. Expected: all passed.
- [ ] **Step 5: Hardware check (manual).** Two projectors on a flat wall, phone on a tripod as a webcam (Continuity Camera or DroidCam), exposure locked in the phone app. Run `lazywarp capture rig.json -o s1`, `lazywarp solve s1 -o show.mpcdi`, `lazywarp preview rig.json show.mpcdi`: the grid lines run straight across the seam with no visible double image or bright band. Import `show.mpcdi` into WATCHOUT 7 and check the same grid.
- [ ] **Step 6: Commit** `git add -A && git commit -m "Capture and preview commands"`

---

**Next plan (not this one):** native phone capture app (Android + iOS) with manual exposure, focus and white-balance lock, implementing `CaptureSource` over the local network.
