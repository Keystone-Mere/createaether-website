# Aether V1.10 remote configuration staging lab

No existing engine, V1.7 player, watchdog or monitoring files are replaced.
No services or credentials are installed automatically. Python standard library.

## Desktop test

From the repository root:
`py -3 website/scripts/test-aether-remote-config-v110.py`

## Scope

- Authenticated admin publication, device-only polling and acknowledgement.
- A fixed allowlist of V1.7 environments (Ullswater, Hilbre Island, Thor's Stone),
  profiles, modes, lighting presets, bounded mist/rain/wind and daily schedule.
- Manual mode uses configured effects; cycle/schedule use the existing presets.
- Optimistic revision checks prevent lost administrator updates.
- One previous desired configuration retained; rollback republishes it with a new
  revision (first rollback restores the default). Rollback is configuration-only.
- Atomic local file replacement, monotonic revisions, offline retention and
  idempotent acknowledgment. Invalid local state requires operator intervention.
- Config digest detects mismatched content, not a cryptographic signature.
- Agent polling uses V1.9 HTTPS-only transport, except explicit loopback test.
- Receiver only listens on 127.0.0.1. It preserves V1.9 monitoring endpoints.
- Acknowledgements mean staged and verified on disk, not rendered.
- Existing V1.7 player loads the staged file at startup or page reload. No remote
  browser restarts, shell commands or live effects reconfiguration implemented.

## Optional Windows manual lab

From the repository root, open PowerShell and run:

```powershell
$lab = Join-Path $HOME "aether-v110-lab"
py -3 website/scripts/aether-remote-monitor-v19.py init --directory "$lab" --device desktop-lab
py -3 website/scripts/aether-remote-config-v110.py init-device --directory "$lab/device" --device desktop-lab
py -3 website/scripts/aether-remote-config-v110.py serve --database "$lab/monitor.sqlite"
```

Use a new lab directory. The credentials are generated outside the repo;
keep the directory private. Leave the receiver running.

In a second PowerShell window, from the repository root:

```powershell
$lab = Join-Path $HOME "aether-v110-lab"
$common = @("--receiver","http://127.0.0.1:8095","--allow-loopback-http","--device","desktop-lab")
py -3 website/scripts/aether-remote-config-v110.py publish @common --token-file "$lab/admin.token" --expected 0 --config website/scripts/aether-remote-config-v110.example.json
py -3 website/scripts/aether-remote-config-v110.py sync @common --token-file "$lab/device.token" --directory "$lab/device" --once
py -3 website/scripts/aether-remote-config-v110.py status @common --token-file "$lab/admin.token"
Get-Content "$lab/device/player-config.json"
```

Expected: desiredRevision 1, stagedRevision 1, state staged, rendererApplied
not-verified. To roll back, issue rollback with --expected 1 (admin token),
then sync (device token) again. Revision becomes 2, default configuration
returns. Ctrl+C stops the receiver.

### Optional visual compatibility check after building the website

In a third PowerShell window, from the repository root, build the existing
website if necessary (npm.cmd run build in website), then run:

```powershell
$lab = Join-Path $HOME "aether-v110-lab"
py -3 website/scripts/aether-player-server-v17.py --directory website/dist --data-directory "$lab/player-logs" --config "$lab/device/player-config.json" --port 8096
```

Open http://127.0.0.1:8096/display/enterprise-v17/ in the desktop browser.
D toggles diagnostics; reload the page after staging a new configuration.
The sample is manual mode, so its mist/rain/wind/lighting apply on load.
This is an isolated Windows player using separate local files and port.
It does not change the Pi service or its browser configuration.

## Production work remaining

Remote internet hosting, credential revocation/rotation, tenant isolation,
production ingress rate limiting, renderer-level confirmation, live application,
safe handling of corrupted local state and hardware acceptance remain outstanding.
No actual remote configuration has been deployed to the Pi. Keep the V1.7
endurance test uninterrupted.
