# Aether V1.12 Fleet management laboratory

A separate loopback-only dashboard, registry receiver and device agent.
No previous files or rendering code changed. No Pi services installed.

## Automated test

From repository root:

    py -3 website/scripts/test-aether-fleet-v112.py

16 tests cover registry semantics, token isolation, replay/rate limiting, stale
telemetry, session identity, file rotation and real loopback agent/server traffic.
The network test uses synthetic renderer data, not a physical display.

## Desktop integration

Reuse the dedicated V1.11 desktop lab (not production or Pi data). Stop the
V1.10 receiver and its sync process first. Keep the V1.11 player server and its
browser profile running; if stopped, restart using the V1.11 instructions.
The database is extended with a new table, not a destructive migration. Back up
the stopped lab database before testing. In PowerShell from repository root:

    $lab = Join-Path $HOME "aether-v111-lab"
    Copy-Item "$lab/monitor.sqlite" "$lab/monitor-v112-before.sqlite"
    py -3 website/scripts/aether-fleet-v112.py serve --database "$lab/monitor.sqlite" --port 8098

Type http://127.0.0.1:8098/ directly into a separate browser window.
Paste the existing lab admin token into the password field and connect.
To copy it without showing it in terminal output, in another PowerShell:

    $lab = Join-Path $HOME "aether-v111-lab"
    Get-Content "$lab/admin.token" -Raw | Set-Clipboard

Clear the clipboard after pasting with Set-Clipboard -Value "". Never paste
tokens into chat. The dashboard does not persist its token.

Keep the V1.11 player visible (prefer separate windows); it polls only when
visible. Wait for a fresh player telemetry record, then in another PowerShell
from repository root:

    $lab = Join-Path $HOME "aether-v111-lab"
    $playerId = (Get-Content "$lab/player-logs/telemetry.ndjson" -Tail 1 | ConvertFrom-Json).browser.playerId
    py -3 website/scripts/aether-fleet-v112.py agent --receiver http://127.0.0.1:8098 --allow-loopback-http --device desktop-v111 --player-id $playerId --token-file "$lab/device.token" --directory "$lab/device" --data-directory "$lab/player-logs"

This uses the same V1.11 player identity as the current browser profile. Do not
open multiple player tabs or switch profiles. The first accepted report pins
the player ID to the enrollment.

## Manual acceptance

1. Before agent starts: enrolled device, never-seen, no current metrics.
2. After agent starts: online, healthy, roughly 60 FPS on the tested desktop.
3. Edit environment to Hilbre Island and mode to manual, publish. Desired
   revision increments; staged revision follows within a successful agent poll.
4. Without refreshing the player, observe scene change and V1.11 diagnostic
   confirmation. The confirmed revision should match desired after another
   successful report, normally within 90 seconds of publishing.
5. Restore previous configuration via the dashboard. A new revision (not a
   decreasing revision number) is staged and confirmed.
6. Stop agent with Ctrl+C. Metrics become stale after 60 seconds from sample;
   connection becomes offline after 180 seconds from the last accepted report.
7. Restart agent, verify recovery. Reload player: previous confirmation is
   historical, not a new renderer confirmation. Publish a new revision to
   observe confirmation in the new session.
8. Open two editors of the same revision. Publish in one; try publishing the
   stale editor in the other. Conflict must not overwrite the latest revision.

Stop the lab servers and agent with Ctrl+C when finished.

## Additional enrollment (optional)

With receiver stopped, an administrator can enroll a separate device:

    py -3 website/scripts/aether-fleet-v112.py enroll --database "$lab/monitor.sqlite" --device desktop-second --admin-token "$lab/admin.token" --token-file "$lab/second.token"

Use the V1.10 init-device command for a separate staging directory and V1.11
player server for that device, with a unique browser origin and data directory.
Do not reuse credentials or player identities across devices. The token file
is generated once; keep it private.

## Operational boundaries

- Successful agent polling every 30 seconds, bounded retry delay up to 300s.
  Each report carries a small summary and scans at most 768 KiB of local logs.
- The desired configuration is V1.10, staged acknowledgement unchanged.
  Exact revision/digest/session matching is required for renderer evidence.
  Only matching events within the last five minutes are imported. The receiver
  retains the last matching event; after session change, revision change,
  missing/stale telemetry or offline status it is historical.
- Matching confirmation is a historical renderer event in a currently
  reporting session, not independent proof of what is on screen. No hardware
  attestation, screenshot verification or HDMI output checks.
- Host readings are optional and represent the most recently reported sample.
  Missing Windows host metrics are normal.
- Local loopback listener, authenticated endpoints and in-memory browser token.
  No internet exposure, cloud infrastructure, remote shell, multi-tenant
  authorization or production security assessment. Do not expose this server
  publicly. Before enterprise deployment, add TLS, tenant isolation, credential
  rotation/revocation, operator audit, and load testing.
- One SQLite latest-report row per enrolled device. No fleet history charts,
  bulk changes or fleet capacity guarantees. Keep the existing V1.7 endurance
  run unchanged until its results have been reviewed.
