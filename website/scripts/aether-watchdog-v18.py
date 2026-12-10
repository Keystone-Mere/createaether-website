#!/usr/bin/env python3
"""Independent V1.8 watchdog for the unchanged V1.7 kiosk. Observe by default."""
import argparse
import json
import math
import os
import signal
import sys
import time
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

BASE = "http://127.0.0.1:8093"
ROUTE = "/display/enterprise-v17/"
POLL = 10
GRACE = 90
CONFIRM = 30
STALE = 60
WINDOW = 3600
LIMIT = 3
AUDIT_LIMIT = 1024 * 1024
TAIL = 131072

def utc_stamp(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()

def timestamp(v):
    if not isinstance(v, str):
        raise ValueError("timestamp missing")
    d = datetime.fromisoformat(v.replace("Z", "+00:00"))
    if d.tzinfo is None:
        raise ValueError("timezone missing")
    return d.timestamp()

def valid_id(v):
    try:
        return isinstance(v, str) and str(uuid.UUID(v)) == v.lower()
    except ValueError:
        return False

@dataclass(frozen=True)
class Observation:
    reason: str
    session: str = ""
    received: float = 0
    sample: float = 0

def batches(data):
    """Read complete rows only, tolerate rotation; no scanning entire logs."""
    rows = []
    for path in (data / "telemetry.ndjson", data / "telemetry.ndjson.1"):
        try:
            with path.open("rb") as f:
                size = f.seek(0, os.SEEK_END)
                start = max(0, size - TAIL)
                f.seek(start)
                block = f.read(TAIL)
            lines = block.split(b"\n")
            if start:
                lines = lines[1:]
            # Last split element is empty or an incomplete concurrent write.
            for line in lines[:-1]:
                if not line:
                    continue
                r = json.loads(line)
                if not isinstance(r, dict):
                    raise ValueError("invalid log row")
                rows.append(r)
        except FileNotFoundError:
            continue
    return sorted(rows, key=lambda r: timestamp(r["receivedAt"]), reverse=True)

def observe(rows, player, now):
    if not rows:
        return Observation("telemetry-missing")
    try:
        latest = rows[0]
        b = latest["browser"]
        received = timestamp(latest["receivedAt"])
        session = b["sessionId"]
        if (b["playerId"] != player or not valid_id(session)
                or b["engineVersion"] != "1.7" or b["schemaVersion"] != 1):
            return Observation("identity-mismatch")
        if received > now + 5:
            return Observation("clock-invalid")
        newest = None
        for row in rows:
            packet = row["browser"]
            if packet["playerId"] != player or packet["sessionId"] != session:
                continue
            for sample in packet["history"]:
                t = timestamp(sample["timestamp"])
                if newest is None or t > newest[0]:
                    newest = (t, sample)
        if newest:
            sampled, sample = newest
            ctx = sample["context"]
            health = sample["health"]
            if sampled > now + 5 or sampled > received + 5:
                return Observation("clock-invalid", session, received, sampled)
            # Never restart an intentionally paused or invisible canvas.
            if health in {"paused", "hidden"} or ctx["paused"] or ctx["hidden"]:
                return Observation("suppressed", session, received, sampled)
        else:
            sampled, sample, health = 0, {}, ""
        if now - received > STALE:
            return Observation("telemetry-stale", session, received, sampled)
        if not newest or now - sampled > STALE:
            return Observation("render-samples-stale", session, received, sampled)
        if health in {"fault", "stalled"}:
            return Observation("renderer-" + health, session, received, sampled)
        if health in {"healthy", "degraded", "starting"}:
            return Observation(health, session, received, sampled)
        return Observation("telemetry-invalid", session, received, sampled)
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
        return Observation("telemetry-invalid")

RECOVERABLE = {"telemetry-stale", "render-samples-stale", "renderer-fault", "renderer-stalled"}

class Policy:
    def __init__(self):
        self.target = None
        self.session = ""
        self.since = 0
        self.reason = ""
        self.bad_since = 0

    def check(self, mono, target, server_ok, obs, storage_ok=True):
        if target != self.target:
            self.target, self.since = target, mono
            self.reason = ""
        if obs.session and obs.session != self.session:
            self.session, self.since = obs.session, mono
            self.reason = ""
        if target is None:
            self.reason = ""
            return "kiosk-not-unique"
        if not server_ok:
            self.reason = ""
            return "server-unavailable"
        if not storage_ok:
            self.reason = ""
            return "storage-unavailable"
        if mono - self.since < GRACE:
            self.reason = ""
            return "startup-grace"
        # No telemetry ever observed: do not guess if the kiosk is misconfigured.
        if obs.reason not in RECOVERABLE:
            self.reason = ""
            return obs.reason
        if obs.reason != self.reason:
            self.reason, self.bad_since = obs.reason, mono
        if mono - self.bad_since < CONFIRM:
            return "confirming-" + obs.reason
        return "recover-" + obs.reason

def atomic_json(path, value):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(value, f, separators=(",", ":"))
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    if os.name == "posix":
        fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

class Journal:
    def __init__(self, directory):
        self.directory = directory
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.budget = directory / "recovery-budget.json"
        self.audit = directory / "faults.ndjson"

    def event(self, event, **detail):
        line = json.dumps({"at": utc_stamp(time.time()), "event": event, **detail},
                          separators=(",", ":"), allow_nan=False) + "\n"
        if self.audit.exists() and self.audit.stat().st_size + len(line.encode()) > AUDIT_LIMIT:
            os.replace(self.audit, self.audit.with_suffix(".ndjson.1"))
        with self.audit.open("a", encoding="utf-8") as f:
            f.write(line)
            f.flush()
            os.fsync(f.fileno())
        print(line.rstrip(), flush=True)

    def reserve(self, now):
        try:
            state = json.loads(self.budget.read_text(encoding="utf-8"))
        except FileNotFoundError:
            # An initialized empty budget is valid, but a missing budget after
            # previous actions is an operator issue, not permission to reset.
            if self.audit.exists() or self.audit.with_suffix(".ndjson.1").exists():
                raise ValueError("recovery budget missing")
            state = {"attempts": []}
        attempts = state["attempts"]
        if (not isinstance(attempts, list) or len(attempts) > LIMIT
                or any(type(x) not in (int, float) or not math.isfinite(x) or x < 0 for x in attempts)):
            raise ValueError("invalid recovery budget")
        if any(t > now + 5 for t in attempts):
            raise ValueError("clock moved backwards")
        attempts = [t for t in attempts if now - t < WINDOW]
        if len(attempts) >= LIMIT:
            return False
        atomic_json(self.budget, {"attempts": attempts + [now]})
        return True

    def initialize(self):
        if not self.budget.exists() and not self.audit.exists() and not self.audit.with_suffix(".ndjson.1").exists():
            atomic_json(self.budget, {"attempts": []})

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def server_ok():
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    try:
        with opener.open(BASE + "/__aether/health", timeout=4) as r:
            h = json.loads(r.read(65536))
            if r.status != 200 or h.get("schemaVersion") != 1:
                return False
        req = urllib.request.Request(BASE + ROUTE, method="HEAD")
        with opener.open(req, timeout=4) as r:
            return r.status == 200
    except (OSError, ValueError, TypeError, AttributeError):
        return False

# Chromium on the qualified Pi rewrites argv into a flat process title.
# Only accept the exact observed title, not arbitrary whitespace-split argv.
# If the browser launch flags change, fail closed and requalify the title.
def kiosk_args_match(raw, profile):
    args = raw.split(b"\0")
    expected_url = (BASE + ROUTE).encode()
    expected_profile = ("--user-data-dir=" + str(profile)).encode()
    if len(args) == 2 and args[1] == b"":
        if any(c <= 32 or c >= 127 for c in expected_profile):
            return False
        qualified = b" ".join((
            b"/usr/lib/chromium/chromium",
            b"--force-renderer-accessibility",
            b"--enable-remote-extensions",
            b"--show-component-extension-options",
            b"--enable-gpu-rasterization",
            b"--no-default-browser-check",
            b"--disable-pings",
            b"--media-router=0",
            b"--disable-dev-shm-usage",
            b"--enable-remote-extensions",
            b"--load-extension",
            b"--use-angle=gles",
            b"--ozone-platform=wayland",
            b"--password-store=basic",
            b"--kiosk",
            expected_profile,
            b"--no-first-run",
            b"--disable-session-crashed-bubble",
            b"--disable-infobars",
            expected_url,
        ))
        return args[0] == qualified
    return (args.count(b"--kiosk") == 1
            and args.count(expected_url) == 1
            and args.count(expected_profile) == 1
            and sum(a.startswith(b"--user-data-dir=") for a in args) == 1
            and not any(a == b"--type" or a.startswith(b"--type=") for a in args))


def process_identity(p, profile):
    try:
        if p.stat().st_uid != os.getuid():
            return None
        exe = os.readlink(p / "exe")
        if exe != "/usr/lib/chromium/chromium":
            return None
        if not kiosk_args_match((p / "cmdline").read_bytes(), profile):
            return None
        # /proc stat field 22; comm can contain spaces and parentheses.
        token = (p / "stat").read_text().rsplit(")", 1)[1].split()[19]
        return (int(p.name), token)
    except (OSError, ValueError, IndexError):
        return None

def find_target(profile):
    matches = [v for p in Path("/proc").iterdir() if p.name.isdigit()
               if (v := process_identity(p, profile)) is not None]
    return matches[0] if len(matches) == 1 else None

def recover(target, profile, journal, reason):
    # pidfd prevents signalling a recycled PID. Recheck after opening.
    import select
    pid, _ = target
    fd = os.pidfd_open(pid)
    try:
        if process_identity(Path("/proc") / str(pid), profile) != target or find_target(profile) != target:
            journal.event("target-changed", pid=pid)
            return False
        if not journal.reserve(time.time()):
            journal.event("rate-limited", pid=pid, reason=reason)
            return False
        journal.event("recovery-attempt", pid=pid, reason=reason)
        signal.pidfd_send_signal(fd, signal.SIGTERM)
        poll = select.poll()
        poll.register(fd, select.POLLIN)
        if not poll.poll(15000):
            # Escalate only against the same pinned process.
            journal.event("recovery-escalation", pid=pid)
            signal.pidfd_send_signal(fd, signal.SIGKILL)
            poll.poll(5000)
        journal.event("signal-sequence-complete", pid=pid)
        return True
    finally:
        os.close(fd)

def storage_ok(data):
    try:
        stat = os.statvfs(data)
        return os.access(data, os.R_OK | os.W_OK) and stat.f_bavail * stat.f_frsize >= 1024 * 1024
    except OSError:
        return False

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--player-id", required=True)
    p.add_argument("--data-directory", type=Path, default=Path.home() / "aether-player-data-v17")
    p.add_argument("--state-directory", type=Path, default=Path.home() / "aether-watchdog-v18")
    p.add_argument("--recover", action="store_true", help="Enable actual Linux kiosk recovery")
    p.add_argument("--once", action="store_true", help="Inspect once without changing any process")
    args = p.parse_args()
    if not valid_id(args.player_id):
        p.error("Use the deployed persistent V1.7 player UUID")
    if args.recover and args.once:
        p.error("--once cannot signal processes")
    if not sys.platform.startswith("linux") or not hasattr(os, "pidfd_open") or not hasattr(signal, "pidfd_send_signal"):
        p.error("Live watchdog requires Linux pidfd support; use the unit tests on Windows")
    if os.getuid() == 0:
        p.error("Run as the kiosk user, never root")
    os.umask(0o077)
    d, s = args.data_directory.resolve(), args.state_directory.resolve()
    if d == s or d in s.parents or s in d.parents:
        p.error("Use independent telemetry and watchdog state directories")
    profile = Path.home() / ".config/aether-fullscreen-test"
    import fcntl
    journal = Journal(args.state_directory)
    lock = (args.state_directory / "watchdog.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        p.error("Another watchdog owns this state directory")
    journal.initialize()
    policy = Policy()
    last = None
    last_action = float("-inf")
    awaiting = None
    journal.event("watchdog-start", mode="recover" if args.recover else "observe")
    while True:
        target = find_target(profile)
        available = server_ok()
        try:
            obs = observe(batches(args.data_directory), args.player_id, time.time())
        except (OSError, ValueError, KeyError, TypeError):
            obs = Observation("telemetry-unreadable")
        mono = time.monotonic()
        decision = policy.check(mono, target, available, obs, storage_ok(args.data_directory))
        if awaiting:
            old_target, old_session, started = awaiting
            if (target and target != old_target and obs.session
                    and obs.session != old_session and obs.reason == "healthy"
                    and time.time() - obs.received <= 30 and time.time() - obs.sample <= 30):
                journal.event("recovery-verified", pid=target[0], session=obs.session, elapsed_seconds=round(mono-started, 1))
                awaiting = None
            elif mono - started >= 120:
                journal.event("recovery-unverified", old_pid=old_target[0])
                awaiting = None
        key = (target, decision, obs.session)
        if key != last:
            journal.event("decision", decision=decision, reason=obs.reason,
                          pid=target[0] if target else None, session=obs.session)
            last = key
        if args.once:
            print(json.dumps({"observation": obs.reason, "decision": decision, "server": available}))
            return
        if not awaiting and decision.startswith("recover-") and mono - last_action >= GRACE:
            last_action = mono
            if args.recover:
                try:
                    # Recheck server and storage just before the destructive step.
                    if server_ok() and storage_ok(args.data_directory):
                        fresh = observe(batches(args.data_directory), args.player_id, time.time())
                        if fresh.reason == obs.reason and fresh.session == obs.session:
                            if recover(target, profile, journal, decision):
                                awaiting = (target, obs.session, mono)
                except (OSError, ValueError, KeyError, TypeError) as e:
                    journal.event("recovery-error", detail=str(e)[:240])
            else:
                journal.event("would-recover", reason=decision, pid=target[0])
            policy.since = time.monotonic()
            policy.reason = ""
        time.sleep(POLL)

if __name__ == "__main__":
    main()
