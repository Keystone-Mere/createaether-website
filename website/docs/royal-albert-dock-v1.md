# Royal Albert Dock V1.4 (development only)

Derived from the existing Ullswater V7.1 canvas implementation. No homepage, Ullswater or enterprise files are changed. Still image and environmental effects are separate. No cloud inference, video or new dependencies are required at runtime.

## Local asset setup

Use the approved Runware result `flux1-dev-781d7dff.webp` (1920 x 1088, 207688 bytes; SHA-256 `8db7e6a69c1b619da7791b7956013c26667bacf3d4cb5b353810357ad164e32f`). Copy it to `website/public/scene-lab/royal-albert-dock/royal-albert-dock-background.webp`. The image is intentionally ignored by Git because the repository is public and commercial usage rights are not yet confirmed. Do not force-add or publish it until permissions are confirmed. A missing or mismatched image is reported in the scene. Local development only; no production deployment.

## Run

From website: `npm.cmd ci`, `npm.cmd run build`, `npm.cmd run dev -- --background`. Open /scene-lab/royal-albert-dock/. Initial settings are rain 100%, ripples 100%, vapour 0%. Check the sliders and green water mask before assessing the effects. Fullscreen: /scene-lab/royal-albert-dock/?player=1&quality=pi4&debug=1 ; add &mask=1 to inspect clipping. The mask is a conservative first pass; visually confirm the waterfront boundary before further work. The existing weather sequence remains optional. The source image is AI-enhanced; it is not an exact photograph. No performance claims until measured. V1.2 adds a provisional sky mask and separate cached low-resolution tonal overlay; the time slider is an artistic day-to-night transition, and rain increases overcast shading. V1.3 adds 27 inset window panes and three streetlamp fixtures with staggered activation and manual intensity. Normal sky grading uses a smooth upper gradient that fades above the skyline to avoid V1.2 polygon edge artifacts. The provisional sky polygon remains diagnostic only. Water-specific grading is deferred until shoreline accuracy is approved. V1.4 adds six masked light reflection groups, linked to existing lights and drawn from two seeded, pre-rendered sprites. Unseen or occluded fixtures do not receive artificial reflections shifted sideways into the water. Moving clouds remain future work.

## Smoke test

Run `node website/scripts/test-royal-albert-dock-v11.mjs` from the repository root (Node 24). This exercises the actual component script with a mocked canvas and checks mask samples, rain/ripple drawing calls the Pi 4 canvas size, and cached tone changes. It is not a browser render or performance benchmark. Review the mask visually in a real browser before approval.

## V1.2 visual review

Review `/scene-lab/royal-albert-dock/?player=1&quality=pi4&debug=1&rain=100&time=0` and clear daylight (`&rain=0&ripples=0`), dusk (`&time=50&rain=0`), night (`&time=100&rain=0`) and sky mask (`&skyMask=1`). In the control panel time is an artistic 0–100 phase, not a real-time clock. The revised masks remain provisional. No Pi 4 physical measurement yet. V1.1 Windows screenshot showed 60 FPS, 17.1 ms p95 frame interval, 0.98 ms average JS drawing, 1.30 ms JS drawing p95, 380 rain strokes active, 24 ripples, 0 vapour, 44.7 MB reported JS heap and 847 x 480 canvas; a single diagnostic window, not an endurance result.

## V1.3 review

Use `&time=0&rain=0&ripples=0` (no lights), `&time=50&rain=0&ripples=0` (partial lights), `&time=100&rain=0&ripples=0` (30 active fixtures), `&lights=0` to disable illumination, and `&lightMask=1` to inspect positions. Window/lamp alignment is hand-traced from the master and requires visual sign-off. No live local solar time yet. The smoke test now checks daylight/dusk/night activation, override, cache and diagnostic toggle. V1.2 Windows screenshots at time 50 and 100 reported respectively 56.8 and 55.7 FPS, p95 frame intervals 17.0 ms, average JS draw 0.30 and 0.26 ms, worst gaps 217 and 267 ms; both had rain/ripples/vapour off. These are snapshots, not an apples-to-apples comparison with V1.1 full rain or Pi 4 validation.

## V1.4 visual review

Use `&time=100&rain=0&ripples=0&lights=100&reflections=100` for clear night and `&time=100&rain=100&ripples=100&lights=100&reflections=100` for rainy night. Compare with `&reflections=0` using the same state. Reflections are linked to active light groups, capped at six sprite blits per frame and masked by the existing ripple mask; the two right-hand lamps and right facade have no invented visible reflection where the quay occludes the water. Combined nighttime/overcast tint is bounded below 0.74 to retain building texture, and nighttime rain/ripple contrast reduced. The first-pass reflection shape and placement require visual review. No new rendering dependency or full-surface shader. V1.3 screenshot: clear night 57.2 FPS, p95 frame interval 17.1 ms, mean JS draw 0.29 ms, 30/30 lights. Dusk 56.6 FPS, p95 17.1 ms, draw average 0.30 ms, 10/30 lights. Rainy night 60.0 FPS, p95 17.0 ms, JS average 0.98 ms/p95 1.40 ms, 380/380 rain, 24 ripples, 30/30 lights, 46.7 MB heap. Windows diagnostics snapshots only; no endurance or physical Pi 4 claims. Smoke test checks draw-count cap, day/night and independent controls, not visual realism or hardware performance.
