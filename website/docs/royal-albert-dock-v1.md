# Royal Albert Dock V1.1 (development only)

Derived from the existing Ullswater V7.1 canvas implementation. No homepage, Ullswater or enterprise files are changed. Still image and environmental effects are separate. No cloud inference, video or new dependencies are required at runtime.

## Local asset setup

Use the approved Runware result `flux1-dev-781d7dff.webp` (1920 x 1088, 207688 bytes; SHA-256 `8db7e6a69c1b619da7791b7956013c26667bacf3d4cb5b353810357ad164e32f`). Copy it to `website/public/scene-lab/royal-albert-dock/royal-albert-dock-background.webp`. The image is intentionally ignored by Git because the repository is public and commercial usage rights are not yet confirmed. Do not force-add or publish it until permissions are confirmed. A missing or mismatched image is reported in the scene. Local development only; no production deployment.

## Run

From website: `npm.cmd ci`, `npm.cmd run build`, `npm.cmd run dev -- --background`. Open /scene-lab/royal-albert-dock/. Initial settings are rain 100%, ripples 100%, vapour 0%. Check the sliders and green water mask before assessing the effects. Fullscreen: /scene-lab/royal-albert-dock/?player=1&quality=pi4&debug=1 ; add &mask=1 to inspect clipping. The mask is a conservative first pass; visually confirm the waterfront boundary before further work. The existing weather sequence remains optional. The source image is AI-enhanced; it is not an exact photograph. No performance claims until measured. Sky mask, lighting and reflection layers are future stages.

## Smoke test

Run `node website/scripts/test-royal-albert-dock-v11.mjs` from the repository root (Node 24). This exercises the actual component script with a mocked canvas and checks mask samples, rain/ripple drawing calls and the Pi 4 canvas size. It is not a browser render or performance benchmark. Review the mask visually in a real browser before approval.
