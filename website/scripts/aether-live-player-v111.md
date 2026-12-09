# Aether V1.11 live configuration application lab

New isolated route: /display/enterprise-v111/. Existing renderers, player,
watchdog and V1.10 registry/agent are unchanged. No services installed.

## Automated desktop acceptance

From repository root (Node 24 and Python 3):

    node website/scripts/test-aether-live-player-v111.mjs
    py -3 website/scripts/test-aether-player-server-v111.py

The Node tests exercise the real page logic and prior state, configuration and
telemetry modules with mocked browser, network and renderer. Five Python tests
use a real loopback HTTP server. These are not an actual Astro build or hardware
performance tests.

## Manual desktop integration

Use a NEW dedicated directory, not your existing V1.10 test or Pi installation.
Run in PowerShell from repo root, first terminal:

    $lab = Join-Path $HOME "aether-v111-lab"
    py -3 website/scripts/aether-remote-monitor-v19.py init --directory "$lab" --device desktop-v111
    py -3 website/scripts/aether-remote-config-v110.py init-device --directory "$lab/device" --device desktop-v111
    py -3 website/scripts/aether-remote-config-v110.py serve --database "$lab/monitor.sqlite" --port 8095

Second terminal, build the website and run the separate V1.11 server:

    cd "$HOME/Documents/createaether-website/website"
    npm.cmd run build
    $lab = Join-Path $HOME "aether-v111-lab"
    py -3 scripts/aether-player-server-v111.py --directory dist --data-directory "$lab/player-logs" --config "$lab/device/player-config.json" --device desktop-v111 --port 8097

Open http://127.0.0.1:8097/display/enterprise-v111/ once, press D for diagnostics.
Use a separate browser profile or a fresh private window for this lab, and keep
that profile open throughout. Only one player tab should be open.

Third terminal, from repository root:

    $lab = Join-Path $HOME "aether-v111-lab"
    $common = @("--receiver","http://127.0.0.1:8095","--allow-loopback-http","--device","desktop-v111")
    py -3 website/scripts/aether-remote-config-v110.py publish @common --token-file "$lab/admin.token" --expected 0 --config website/scripts/aether-remote-config-v110.example.json
    py -3 website/scripts/aether-remote-config-v110.py sync @common --token-file "$lab/device.token" --directory "$lab/device" --once

Without refreshing, confirm that Hilbre Island appears and the effects transition.
Diagnostics should say Renderer confirmed revision 1 within approximately
30 seconds if the visible renderer maintains at least 50 FPS. The telemetry log
should include a config-rendered event with the device, revision and digest.
This confirms renderer samples, not pixel-perfect appearance or actual HDMI output.

Now issue rollback with the admin token and --expected 1, then repeat sync.
Check that Ullswater returns and revision 2 is confirmed. To observe the report:

    Get-Content "$lab/player-logs/telemetry.ndjson" -Tail 5

Stop the local test servers using Ctrl+C. Do not deploy to the Pi.

## Design boundaries

- Poll every five seconds only while visible. No cloud requests by the page.
- The local server validates the V1.10 envelope digest, identity and schema.
- Same and older revisions cannot reapply; different device identity is rejected
  once a revision has been accepted or rejected. Keep one origin per device.
- New scene asset is decoded before switching, effect intensities transition
  using the V1.4 controller, and lighting uses the approved CSS transition.
  Scene background switches without promising a crossfade.
- Existing renderer reused on success; hardware profile updates may resize
  the canvas. The renderer is recreated only on failed-application rollback.
- Wait at least ten seconds after application and until transitions settle,
  then require three consecutive renderer samples at 50 FPS or above.
  Roll back on failure or after 30 visible seconds without confirmation.
  Visibility changes reset verification timing; no attempt while hidden.
- Failed revisions stay blocked until a higher revision arrives. Previous
  confirmed configuration and blocked revision persist in browser localStorage
  when available. Changes do not rewrite the V1.10 staged file; registry
  acknowledgement still means staged only. Browser storage failure is logged;
  persistence across restart is then not guaranteed.
- A local bounded telemetry log contains config-rendered and config-rollback
  events. A previously confirmed revision restored after a reload is historical,
  not a new confirmation. Central V1.9/V1.10 integration for V1.11 telemetry,
  per-session confirmation and fleet UI are future work.
- A browser hang cannot reliably execute its own rollback; the independent
  watchdog is needed for that failure mode. This lab is not a replacement for
  the V1.7 deployment or V1.8 watchdog.
- No production security, all-scene 60 FPS, crossfade or fleet throughput claims.
  Test real hardware after the V1.7 endurance run ends.
