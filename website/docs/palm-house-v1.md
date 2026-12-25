# Palm House V1.0 research scene

Isolated development route; based on the Royal Albert Dock branch. No existing scene, homepage, kiosk, database, cloud transport or dependency changes. Aether's lightweight image plus canvas approach is retained. This is not a shared rendering-engine refactor.

## Master image
Place an approved local WebP at `website/public/scene-lab/palm-house/palm-house-background.webp`. The directory ignores the image intentionally. Candidate AI-generated master (not yet approved): 1672 x 941, 468964 bytes, SHA-256 `b17bc0b3dbab0a6bfca3cffd6439206d94d6b59e4a8c17e2d5dc80735819668c`. Use a neutral daylight, stationary, wide architectural image and record provenance, usage rights and SHA-256 locally before commercial publication. The missing asset is visibly reported and weather animation does not start. Scene sizing uses the source aspect ratio. No authentic photographic representation is claimed for AI-generated images.

## Local Windows review
From the repository root:
```powershell
node website/scripts/test-palm-house-v1.mjs
cd website
npm.cmd ci
npm.cmd run build
npm.cmd run dev -- --background --port 4324
```
Open http://127.0.0.1:4324/scene-lab/palm-house/ manually. Fullscreen research: `?player=1&quality=pi4&showcase=1&debug=1`. Tests are pure-state tests, not browser-render or hardware tests. Development only.

## Scope and acceptance
- Independent time, cloud, rain, snow and wind controls; 90-second smooth repeating scenario. Manual input stops the scenario.
- Cached static image and inexpensive colour overlays; one weather canvas capped at 864 x 480 in Pi4 mode, 220 rain strokes and 65 snow particles maximum. High quality is optional. No simulated water, video, third-party renderer, audio or network.
- Diagnostics are a rolling FPS estimate, canvas dimensions and particle counts, not persistent fleet telemetry. Hidden tabs suspend animation; showcase restarts on visibility restoration.
- Day/night grading and snow particles are artistic prototypes. Glass lights, sky segmentation, localized vegetation motion, snow accumulation, accurate sun position and persistent validation integration remain deferred pending asset approval and masks. Snow over green foliage may look implausible; assess separately.
- Review neutral daylight, clear night, rain and snow separately, then run the loop. Approve the master and trace glass panes, sky and foreground before adding lighting. Compare against a visible isolated Pi4 workload, record actual FPS, frame p95, CPU, memory, temperature and throttle status. No 60 FPS or endurance claim until measured. Do not alter the active Pi kiosk.
