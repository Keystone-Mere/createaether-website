# Aether V1.13 installation grouping lab

An additive local dashboard and administrator-only metadata endpoint. The
V1.12 agent, heartbeat protocol, configuration registry, renderer and player
server are unchanged. Customer / site / display labels are per-device metadata,
not tenant authorization or a customer account system. Exact, case-sensitive
customer and site pairs identify groups. Duplicate display names are allowed;
the enrolled device ID remains the unique identity. No bulk configuration
actions or public hosting.

## Tests

From repository root:

    py -3 website/scripts/test-aether-fleet-v113.py
    py -3 website/scripts/test-aether-fleet-v112.py

Nine new tests and sixteen existing V1.12 tests cover metadata persistence,
validation, conflict handling, admin-only endpoints, foreign-origin rejection,
compatibility, and per-device configuration rollback isolation. Synthetic
registry data does not prove multiple physical displays.

## Desktop migration (keep the Pi untouched)

Use the existing desktop-only V1.11 lab. In VS Code, stop only the V1.12 fleet
server on port 8098 (Ctrl+C). The device agent may remain running and will retry.
Do not stop the player server or refresh the player. From repository root:

    $lab = Join-Path $HOME "aether-v111-lab"
    $backup = "$lab/monitor-before-v113-$(Get-Date -Format yyyyMMdd-HHmmss).sqlite"
    if (Test-Path $backup) { throw "Backup already exists" }
    Copy-Item "$lab/monitor.sqlite" $backup
    py -3 website/scripts/aether-fleet-v113.py serve --database "$lab/monitor.sqlite" --port 8098

The new table is created without replacing existing device/config/telemetry
tables. The original V1.12 receiver can still run against the same database
after stopping V1.13. Never run both receivers against it concurrently.

Open http://127.0.0.1:8098/ in the dashboard browser. Reload once to replace
the previous V1.12 page, then connect with the existing admin token. Do not
refresh the player. Copy token privately in a separate PowerShell:

    Get-Content "$HOME/aether-v111-lab/admin.token" -Raw | Set-Clipboard

Clear clipboard after pasting. Never share credentials. Allow time for the
existing agent to retry, up to five minutes depending on backoff. If it was
stopped, restart it using the existing V1.12 agent command (same port and files).

## Acceptance

1. Existing desktop-v111 still enrolled, same config revision, healthy
   after agent reconnects. No fresh enrollment needed.
2. Click Assign. Set customer "Pilot Hotel", site "Liverpool", display name
   "Reception". Save. Assignment changes without incrementing config revision.
3. Click Refresh. Observe in-progress button and completion status; automatic
   refresh also runs every 10 seconds. Disconnect displays unknown totals.
4. Filter by customer, site, health and search. Totals are fleet-wide and the
   filtered display count is explicit.
5. Verify grouping persistence by restarting the dashboard server and connecting.
6. For multi-device isolation, enroll a second test device while the fleet
   server is stopped (commands below). Group both, including a same-named
   site under a different customer if desired. Filter each independently.
7. Publish/rollback on one device only; other device desired revision and
   labels must be unchanged. Verify actual render confirmations independently
   if both players are running.
8. Open two assignment editors on the same revision in separate dashboard
   windows. Save a change in one then attempt to save the stale editor;
   the second must report a conflict, not overwrite the first.

## Second device (optional until first assignment verified)

Stop fleet receiver before enrollment. Use a fresh token file, staging
directory, log directory, and a different browser origin. From repo root:

    $lab = Join-Path $HOME "aether-v111-lab"
    py -3 website/scripts/aether-fleet-v112.py enroll --database "$lab/monitor.sqlite" --device desktop-second --admin-token "$lab/admin.token" --token-file "$lab/second.token"
    py -3 website/scripts/aether-remote-config-v110.py init-device --directory "$lab/second-device" --device desktop-second
    py -3 website/scripts/aether-fleet-v113.py serve --database "$lab/monitor.sqlite" --port 8098

Until a separate player and agent are started, desktop-second remains
never-seen. That is the correct state, not a telemetry failure.

For a second live player, from a separate terminal at repo root (existing dist
must contain V1.11):

    $lab = Join-Path $HOME "aether-v111-lab"
    py -3 website/scripts/aether-player-server-v111.py --directory website/dist --data-directory "$lab/second-logs" --config "$lab/second-device/player-config.json" --device desktop-second --port 8099

Open http://127.0.0.1:8099/display/enterprise-v111/ in a visible separate window;
wait for telemetry and confirm its player ID differs from the first. Then in
another terminal at repo root:

    $lab = Join-Path $HOME "aether-v111-lab"
    $secondId = (Get-Content "$lab/second-logs/telemetry.ndjson" -Tail 1 | ConvertFrom-Json).browser.playerId
    py -3 website/scripts/aether-fleet-v112.py agent --receiver http://127.0.0.1:8098 --allow-loopback-http --device desktop-second --player-id $secondId --token-file "$lab/second.token" --directory "$lab/second-device" --data-directory "$lab/second-logs"

Keep both player windows visible. Publish the initial desired configuration
from the dashboard for desktop-second, then check staged and confirmed. Do
not open more than one player per origin.

## Boundaries

Existing V1.12 security and telemetry limitations remain: loopback only,
single administrator, no tenant isolation, no remote shell, no HDMI proof.
No cloud fees introduced. Fleet-wide polling returns all enrolled devices, so
pagination and scale testing are needed before large installs. No actual
hardware or browser performance claims from synthetic tests. Pi endurance
monitor and kiosk must remain untouched.
