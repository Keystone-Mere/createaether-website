# Royal Albert Dock V1.5 local validation recorder

Development only. No service installation, cloud transport, remote access or change to the existing Pi kiosk/fleet. The Python standard-library recorder serves a **built** website on 127.0.0.1 and embeds the V1.5 showcase in a same-origin iframe with metrics switch enabled. The three-minute Windows rehearsal is not a Pi benchmark.

## Windows preflight and rehearsal

From the repository root:

```powershell
git status --short --branch
git log -1 --oneline
py -3 website/scripts/test-aether-dock-validation.py
cd website
npm.cmd run build
cd ..
$evidence = "$HOME\Documents\Aether-Dock-Rehearsal-$(Get-Date -Format yyyyMMdd-HHmmss)"
py -3 website/scripts/aether-dock-validation.py --dist website/dist --output "$evidence" --seconds 180 --port 8391 --debug
```

Open http://127.0.0.1:8391/ in a **visible, foreground** browser tab on the same Windows computer. Do not open the scene directly on port 4323 for this recording. Only one wrapper/scene permitted per run. Keep the browser in the foreground, do not enable inspection masks, and avoid sleep or navigation. Timer starts on first accepted sample (about five seconds after renderer startup). Wait for the terminal to emit the summary and return; close the browser tab after completion. Ctrl+C saves an interrupted summary. The wrapper may show retry/timeout after the server closes; the terminal summary is authoritative. Do not start another recorder in the same output directory. If the approved image hash differs from the pinned hash, stop and confirm the approved file before recording.

## Evidence

- run.json: exact source revision if available, asset and scene HTML SHA-256, local platform and configured duration.
- dist-manifest.json: file sizes and SHA-256 digests for every built asset; run.json includes the manifest hash. A copied build can specify its source SHA with --commit.
- browser.ndjson: append-only timestamped renderer samples, including session/sequence, frame gaps, FPS, draw metrics, visibility, lighting/weather state and canvas dimensions. Each accepted record is flushed to disk. A bounded client retry queue records dropped samples when later delivered.
- system.ndjson: approximately 30-second OS samples, including memory, swap, disk, load, temperature and throttle status where available. Unsupported fields are null, not zero.
- summary.json: reason, actual duration, sample/session counts, gaps, duplicates, coverage gate, renderer/window statistics and system extrema. A coverage gate is not performance or commercial acceptance.

The recorder rejects incorrect origin, host, token, malformed schema and out-of-order or conflicting samples. It binds only to loopback. No remote exposure, Sentry integration, install or production deployment. The timer stops at the requested monotonic duration, not a wall-clock date. A process kill or power loss can leave only partial NDJSON; absence of summary means incomplete. A new renderer session counts against uninterrupted coverage. An undelivered final queue can produce gaps; the last-arrival gap and sample rate are independently checked.

For Windows rehearsal, memory/load/temperature/throttle fields may be null. For Pi testing, verify availability of OS metrics and check real hardware mode, display resolution, codec/image hash, temperatures, memory and throttle flags before making claims. Record existing service/kiosk state and agree how to allocate the physical display before launching the Pi test. Do not force a second graphical workload alongside the production kiosk and present it as a representative benchmark.

## Validation gates proposed before physical Pi run

1. Windows rehearsal: duration reached, one renderer session, no invalid, lost or inspection samples, no gaps over 15 seconds, useful phase samples, coverage gate true.
2. Pi 4 preliminary: isolated one-hour run, same 90-second showcase and Pi4 quality, full recorded workload, visible foreground renderer, no unexpected reloads, OS metrics available, acceptable frame rate/p95, no new throttling flags and no sustained memory growth. Confirm thresholds with the initial run.
3. 168-hour run: use --seconds 604800 only after the preliminary gate is approved. Compare phase-specific FPS and p95, gaps, heap and system memory/temperature/throttle flags, and archive raw files and summary. Do not call a snapshot a pass. Historical throttle bits are not proof of new throttling: compare against starting flags.

The recorder's automated tests use synthetic browser payloads and real loopback HTTP handling. They do not substitute for a real browser, Raspberry Pi or endurance test.
