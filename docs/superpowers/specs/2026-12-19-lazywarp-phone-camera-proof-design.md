# LazyWarp v1: phone camera + MPCDI export — design

Status: draft from the brainstorm thread, 2026-12-19. Items marked **(Claude's call)** were not decided by Edgar and are open to change. Supersedes the "phone as webcam" and "CLI only" parts of `2026-12-15-lazywarp-mvp-design.md`; the decode/solve/MPCDI pipeline described there still stands for later versions.

## Intent and why
LazyWarp is a **product** for other projection operators and for Edgar himself: projector auto-calibration in the spirit of VIOSO, disguise OmniCal, Scalable and Fly Elise, but using an ordinary phone (iPhone or Samsung Galaxy) as the camera, and exporting MPCDI for Dataton WATCHOUT 7.

Edgar works on every kind of surface (flat, curved, dome, mapping). Before any of that, **version 1 must prove that an Android or iOS phone camera can connect to the calibration computer and capture good enough images for calibration.** That is the whole job of v1.

## Goals (v1)
1. A desktop LazyWarp app and a LazyWarp phone app (iOS + Android) connect over local Wi-Fi.
2. The phone shows live preview to the desktop and lets the operator lock exposure (shutter, ISO), focus and white balance.
3. The desktop shows structured-light patterns (white, black, Gray-code columns/rows with inverses) on 1 to 4 projectors, and for each pattern tells the phone to take a full-resolution still with the locked settings; the still comes back to the desktop.
3b. Patterns reach the projectors mainly by **NDI** (Edgar: projectors are on WATCHOUT servers), with **Direct** fullscreen output only as a developer fallback. NDI: (desktop sends patterns as NDI streams that WATCHOUT 7 plays on its display servers). See "Pattern output over NDI".
4. The desktop decodes the captures and shows, per projector: a coverage map (which camera pixels see which projector pixels), percent of the projector visible, and a quality score. This is the evidence that the phone works.
5. Works with at least one recent iPhone and one recent Samsung Galaxy.
6. **Export MPCDI 2.0 for WATCHOUT 7** (Edgar, 2026-12-19): geometry warp, blend (alpha), mask and region layout, i.e. everything WATCHOUT 7 reads from MPCDI 2.0 (2D Media profile: warp PFM, alpha PNG with gammaEmbedded, buffer/region layout; WATCHOUT ignores frustum, coordinateFrame, LUTs). For v1 this covers **flat screens**, using the solve/blend/export pipeline of the 2026-12-15 plan (`plans/2026-12-15-lazywarp-desktop-calibrator.md`, Tasks 1–5) behind the GUI. Adds an **Adjust** step (blend preview, mask polygons) and an **Export** step to the workflow.

## Non-goals (v1)
Curved/dome/3D surfaces (next versions; Edgar uses them all), one-click Re-align, colour/brightness matching, multi-camera, licensing/accounts.

## Anti-goals
- Settings that drift during a capture (auto exposure kicking in) without the app noticing.
- A cluttered UI: related controls must be grouped, never scattered (Edgar's rule).
- Depending on third-party webcam apps.

## UX (applies to v1 and sets the frame for later)
Step-by-step workflow, one panel per step, only that step's buttons visible (Edgar: familiar, grouped, not scattered; reference VIOSO/OmniCal/Scalable/Fly Elise):

```
[ 1 Setup ] → [ 2 Camera ] → [ 3 Calibrate ] → [ 4 Align & Blend ] → [ 5 Export ]   (v2: Re-align)
```
Updated 2026-12-19 from the workflow research (`/mnt/project-files/lazywarp/reports/Mga workflow ng calibration software.md`): Capture and Result merged into **Calibrate**, because in every reference the result screen is only a pass/redo checkpoint.
- **Setup:** projector count 1–4, canvas W×H, WATCHOUT Operative IP. App shows the NDI names (`LazyWarp P1`…) with copy buttons; operator types each into that display's **NDI Calibration Stream** property in WATCHOUT. **Identify** flashes a big P1/P2 card on each stream.
- **Camera:** scan QR with the phone, frame all projectors on the tripod, press **Lock**. App auto-tunes: white on all projectors, raise shutter at lowest ISO until no clipping, lock focus and WB; green/red for "all projectors visible", "no clipping", "focus OK". ISO is checked, never raised on its own (gain hurts scans).
- **Calibrate:** one **Calibrate** button. App sets `displaycalibration` = 1.0 (toggle in Setup, on by default), measures NDI latency, captures all projectors, sets 0.0. Progress turns into per-projector coverage % with a traffic light (green ≥95%), plus camera-moved / exposure-drift warnings; **Re-capture P2** on a red one; coverage map under "Details".
- **Align & Blend:** drag 4 canvas corners onto the screen edges in the camera image; optional mask polygons. Auto-blend in overlaps, auto-mask from coverage hull, live preview on the projectors through the same NDI streams.
- **Fine-tune (manual, inside Align & Blend; Edgar 2026-12-19):** a "Fine-tune" tab in the same panel, per projector:
  - **Warp:** grid of control points over the auto warp (default 9×9, choose 5×5 to 17×17), drag with mouse or nudge with arrow keys (Shift = 10 px), select several points, live result on the projectors over NDI with a grid/checkerboard test pattern.
  - **Blend:** blend width and curve (gamma) per projector (per-edge later, Claude's call in the plan), live preview.
  - **Mask:** edit polygon points, feather.
  - Edits are layered on top of the auto result (non-destructive): **Reset point / Reset projector / Reset all**, and they are kept when re-capturing if the operator chooses.
- **No compromise behind the simple flow (Edgar 2026-12-19):** each screen has a collapsed **Advanced** drawer holding the expert settings (Gray-code bit depth, settle time, contrast threshold, ISO/shutter by hand, warp grid level, blend gamma). Defaults are tuned for quality, not speed. Export is blocked with a clear reason if any projector is below the coverage gate, and the Export screen shows the final per-projector score.
- **Export:** **Export to WATCHOUT** with a fixed WATCHOUT 7 preset (MPCDI 2.0, 2D Media, content rectangle on, blend with gammaEmbedded); written to a chosen Asset Watcher folder so WATCHOUT updates itself. First time only: in-app import checklist using 1-based channel numbers and the same P1/P2 labels.
- **Re-align (v2):** re-run 2–5 with saved exposure, corners and masks, compare to the last result, Accept or Revert (RigCheck style).
Phone app UI is minimal: pair, framing guide, lock status, "keep still" warning.

Feature ideas gathered from the references for later versions: per-projector error heatmap (OmniCal), one-click Re-align from saved setup (Scalable, Fly Elise), saved calibration datasets (Scalable), test patterns + checkerboard overlay and manual warp/blend fine-tune (Fly Elise, VIOSO), WATCHOUT 6/7 export presets (VIOSO).

## Approaches considered
- **A. Phone as webcam (Continuity Camera, DroidCam, Camo):** fastest, but exposure control is other people's, varies per user, video-quality frames. Rejected for a product; may be used for a day-one sanity test.
- **B. Own phone app over Wi-Fi, desktop drives patterns and capture timing (chosen by Edgar).** Full-res stills with locked manual settings; this is the product path.
- **C. Phone does everything:** impractical, the computer drives the projectors.

## How it gets made (all Claude's call)
- **Desktop app:** Python + PySide6 (Qt) GUI, numpy + OpenCV for patterns/decode, so the 2026-12-15 pipeline code is reused. Windows first (WATCHOUT runs on Windows), macOS should also run.
- **Phone apps:** native, thin: Swift/AVFoundation on iOS, Kotlin/Camera2 on Android, because manual shutter/ISO/focus/WB need native APIs.
- **Link:** desktop runs a local server; QR code carries IP, port and a one-time pairing token. WebSocket for control and preview (low-res JPEG ~5 fps); HTTP upload for stills.
- **Capture sync:** desktop shows a pattern, waits a settle time (measured per setup, see NDI timing; Direct fallback default 150 ms), sends `capture(id)`; phone captures with locked settings and uploads; desktop moves on only after the image arrives. Start and end white frames are compared to detect camera movement or exposure drift.
- **Image format:** high-quality JPEG (q≥95) or HEIC→decoded on desktop; grayscale decode. shortcut: lossy images, switch to RAW/PNG if decode quality suffers.
- **Phone detects** if any locked setting changes (e.g. thermal or OS override) and reports it; desktop then flags the capture.

## Pattern output over NDI (WATCHOUT 7)
Facts (checked 2026-12-19): WATCHOUT 7 adds NDI streams as assets (Assets → Add → Capture Source → Add NDI Source; found by mDNS on the subnet, other subnets via NDI Extra IPs) and plays them on any display ([NDI video sources](https://docs.dataton.com/watchout-7-new/watchout/network-setup/ndi-video-sources.html)). WATCHOUT 7 also has an external calibration mode: `POST /v0/inputs` on the Operative's external port with input `displaycalibration` = 1.0 to enter, 0.0 to exit, meant for external tools that project patterns, capture, and drop MPCDI files ([Display calibration](https://docs.dataton.com/watchout-7-new/watchout/displays-and-outputs/display-calibration.html)). No published NDI latency figure.

Design (Claude's call):
- LazyWarp sends **one NDI stream per projector**, named `LazyWarp P1` … `P4`, at that projector's native resolution, black when idle. Each WATCHOUT 7 display has an **NDI Calibration Stream** property (Device Properties → Calibration) that lets a calibration system take over that display; the operator sets it to the matching name (exact match). No NDI assets on the timeline. Identify card confirms mapping.
- Optional: LazyWarp calls the WATCHOUT `displaycalibration` input at start and end of capture (operator enters WATCHOUT IP/port).
- **Timing:** NDI + WATCHOUT latency is unknown and varies, so before capture LazyWarp measures it: flips a stream black→white and times when the phone preview sees the change; settle time = 3× measured, minimum 300 ms. Start/end white frames still checked.
- **Must verify early (risk):** whether the NDI Calibration Stream is shown raw (WATCHOUT's warp/blend/scaling bypassed) (needed for pixel-exact patterns), whether NDI compression blurs fine Gray-code stripes (fallback: drop the finest bits, or use NDI full-bandwidth), what the `displaycalibration` mode actually changes, whether the stream name can be set by API, and which warp grid level (Level 1 ≤32×32 vs denser/Level 2) WATCHOUT handles well.
- Library: cyndilib (MIT, Python wrapper of the NDI SDK). NDI SDK redistribution and branding terms must be checked before shipping.

## Builder-check calls (Claude's call, 2026-12-19)
- **Phone app distribution for v1:** developer builds (Android APK sideload, iOS via TestFlight). Store release is later. Needs an Apple Developer account and a Mac with Xcode for iOS.
- **Canvas size/aspect:** entered in Setup (width × height of the WATCHOUT stage area / content in pixels), not guessed from the camera.
- **Hardware testing:** everything is built against the simulator and a fake phone first; Edgar runs a short hardware check after each milestone (phone link, capture, NDI, export).

## Edgar's answers (2026-12-19)
- **Projectors are driven by WATCHOUT display servers.** So **NDI is the main pattern path**; Direct fullscreen output stays only as a developer/test fallback. The NDI risks above are checked first, in a spike on Edgar's WATCHOUT rig, before the GUI is built.
- **No reference MPCDI file** from VIOSO/Scalable/Fly Elise is available. The export format is therefore verified by import into Edgar's WATCHOUT 7: a 2×1 demo file must show the left half on P1 and the right half on P2, upright, with the blend in the overlap. Format details (attribute names, PFM row order, UV origin) are adjusted until that passes.
- **Test phones: iPhone 14 Pro Max and Samsung Galaxy S24+.** iOS: AVFoundation custom exposure, locked focus and WB. Android: Camera2 manual sensor; the app checks `MANUAL_SENSOR` and full-res still support on the S24+ at first launch, and the first milestone confirms it on Edgar's phone.

## Milestone order (Claude's call)
1. Spike: phone apps pair, preview, lock, capture a still; set a WATCHOUT display's NDI Calibration Stream to a LazyWarp stream and call `displaycalibration`; check the pattern is raw, measure latency and stripe sharpness. Edgar checks on his rig.
2. Full capture + decode + Result screen.
3. Solve, blend, mask, MPCDI export; WATCHOUT import check.
4. GUI polish across all five steps.

## Constraints
- Phone on a tripod; it must not move during capture.
- Desktop and phone on the same Wi-Fi network (or phone hotspot).
- Camera must see every projector fully.

## Left to the builder
Protocol message format, pairing token handling, preview rate, retry policy, exact quality-score formula (based on valid-decode coverage and contrast), app styling within the grouped-panel rule.

## Success
On a real setup with 2 projectors, an iPhone and a Galaxy each produce coverage maps with ≥95% of each projector decoded, captured in under ~2 minutes per projector, with no manual fiddling after the lock; the exported `.mpcdi` imports into WATCHOUT 7 and a test image lines up and blends across both projectors.
