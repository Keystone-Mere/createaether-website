# V1.9 remote monitoring laboratory

Read-only outbound health monitoring. No renderer, watchdog, player server,
configuration or Pi service changes. Python 3.9+ standard library; no packages.

## Desktop acceptance
From the repository root: `py -3 website/scripts/test-aether-remote-monitor-v19.py`.
All tests use temporary files and loopback sockets only.

## Optional manual local lab
In PowerShell, from repository root:

```powershell
$lab = Join-Path $HOME "aether-monitor-v19-lab"
py -3 website/scripts/aether-remote-monitor-v19.py init --directory $lab --device desktop-lab
py -3 website/scripts/aether-remote-monitor-v19.py serve --database "$lab/monitor.sqlite"
```

Initialization requires a new directory and generates unique admin and device
credentials. Do not commit, paste, or share token files; restrict the folder to
your Windows account (on Linux the program requires private token permissions).

In a second PowerShell window, from repository root:

```powershell
$lab = Join-Path $HOME "aether-monitor-v19-lab"
py -3 website/scripts/aether-remote-monitor-v19.py agent --receiver http://127.0.0.1:8094 --allow-loopback-http --device desktop-lab --player-id 5670207f-981f-4a60-9fea-06f0c1047c44 --token-file "$lab/device.token" --data-directory "$lab/no-telemetry" --once
py -3 website/scripts/aether-remote-monitor-v19.py list --receiver http://127.0.0.1:8094 --allow-loopback-http --token-file "$lab/admin.token"
```

The lab intentionally has no renderer log, so connection is online and
rendererState is telemetry-missing. Stop the receiver using Ctrl+C.
The agent does not create or read the browser profile or modify the source log.

## Protocol and operational boundaries
- POST /v19/heartbeat: device-specific bearer credential, strict schema, 4 KiB limit.
- GET /v19/devices: separate administrator credential; no mutation.
- Receiver stores only current per-device readings, maximum 1,000 enrolled IDs.
- The newest source health data is selected from the active/rotated V1.7 log.
- Normal send interval 60 seconds; failed sends back off to at most 300 seconds.
  No offline backlog; no renderer impact from network delays.
- A receiver marks a device offline at 180 seconds after last accepted heartbeat.
  Renderer freshness is separate: old health is marked stale or unknown.
- Agent rejects plain HTTP except explicit numeric loopback test mode; remote
  connections require HTTPS with normal certificate verification and no redirects.
- Identical replays are acknowledged without moving lastSeen; older reports rejected.
  This is timestamp-based replay resistance, not cryptographic message signing.
- Local receiver is deliberately bound to 127.0.0.1, not a production HTTP service.
- Production needs TLS ingress, provisioning/revocation/rotation, tenant isolation,
  request throttling at ingress, retention policy, and deployment/security review.
- No live remote deployment or fleet control in this release.

Do not install on the Pi during the running V1.7 endurance test. The current
prototype is not evidence of production security, fleet throughput or remote
network availability.
