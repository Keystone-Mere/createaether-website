#!/usr/bin/env python3
"""Aether V1.9: outbound-only monitoring prototype, Python standard library."""
import argparse
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import sqlite3
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

MAX_BODY = 4096
MAX_TAIL = 262144
INTERVAL = 60
OFFLINE = 180
STALE = 60
MAX_DEVICES = 1000
ID_RE = re.compile(r"[a-zA-Z0-9_-]{1,64}")
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{43}")
HEALTH = {"starting", "healthy", "degraded", "stalled", "paused", "hidden", "fault"}
STATUSES = HEALTH | {"telemetry-missing", "telemetry-stale", "telemetry-invalid"}
FIELDS = {"schemaVersion", "deviceId", "sentAt", "engineVersion", "status",
          "fps", "p95Ms", "temperatureC", "availableMemoryMiB", "chromiumPssMiB",
          "throttled", "sampleAgeSeconds"}

def stamp(n=None):
    return datetime.fromtimestamp(time.time() if n is None else n, timezone.utc).isoformat()

def epoch(s):
    if not isinstance(s, str) or len(s) > 40:
        raise ValueError("timestamp")
    v = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if v.tzinfo is None:
        raise ValueError("timezone required")
    return v.timestamp()

def valid_id(s):
    return isinstance(s, str) and ID_RE.fullmatch(s) is not None

def token_ok(s):
    return isinstance(s, str) and TOKEN_RE.fullmatch(s) is not None

def digest(s):
    return hashlib.sha256(s.encode("ascii")).hexdigest()

def new_token():
    return secrets.token_urlsafe(32)

def read_token(p):
    if os.name == "posix" and p.stat().st_mode & 0o077:
        raise ValueError("Token file must not be group/world accessible")
    s = p.read_text(encoding="ascii").strip()
    if not token_ok(s):
        raise ValueError("Invalid token file")
    return s

def write_new(p, s):
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as f:
        f.write(s + "\n")

def number(v, low, high):
    return type(v) in (int, float) and math.isfinite(v) and low <= v <= high

def metric(v, low, high):
    return round(v, 3) if number(v, low, high) else None

def json_load(raw):
    def pairs(items):
        d = {}
        for k, v in items:
            if k in d:
                raise ValueError("Duplicate field")
            d[k] = v
        return d
    def bad(_):
        raise ValueError("Non-finite JSON")
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=bad)

def latest_record(directory):
    rows = []
    for name in ("telemetry.ndjson", "telemetry.ndjson.1"):
        try:
            with (directory / name).open("rb") as f:
                size = f.seek(0, os.SEEK_END)
                start = max(0, size - MAX_TAIL)
                f.seek(start)
                data = f.read(MAX_TAIL)
        except FileNotFoundError:
            continue
        lines = data.split(b"\n")
        for line in reversed(lines[1 if start else 0:-1]):
            if line:
                row = json_load(line)
                rows.append((epoch(row["receivedAt"]), row))
                break
    return max(rows, key=lambda v: v[0]) if rows else None

def snapshot(directory, device, player, now):
    out = dict.fromkeys(FIELDS)
    out.update(schemaVersion=1, deviceId=device, sentAt=stamp(now),
               engineVersion="1.7", status="telemetry-missing")
    try:
        record = latest_record(directory)
        if record is None:
            return out
        received, row = record
        b = row["browser"]
        if (b["schemaVersion"] != 1 or b["engineVersion"] != "1.7"
                or b["playerId"] != player or b.get("identityPersistent") is not True):
            raise ValueError("Wrong source player")
        if received > now + 5:
            raise ValueError("Clock mismatch")
        history = b["history"]
        if not history:
            return out
        sample = max(history, key=lambda x: epoch(x["timestamp"]))
        t = epoch(sample["timestamp"])
        if t > now + 5 or t > received + 5 or sample["health"] not in HEALTH:
            raise ValueError("Invalid renderer record")
        age = max(0, now - min(t, received))
        if age > STALE:
            out.update(status="telemetry-stale", sampleAgeSeconds=min(age, 1e10))
            return out
        status = sample["health"]
        context = sample["context"]
        if any(type(context.get(k)) is not bool for k in ("paused", "hidden")):
            raise ValueError("Invalid context")
        if context["hidden"]:
            status = "hidden"
        elif context["paused"]:
            status = "paused"
        out.update(status=status, sampleAgeSeconds=round(age, 3),
                   fps=metric(sample.get("fps"), 0, 1000),
                   p95Ms=metric(sample.get("worstP95Ms"), 0, 1e9))
        host = row.get("host")
        if isinstance(host, dict) and number(now-epoch(host["timestamp"]), -5, STALE):
            out.update(temperatureC=metric(host.get("temperatureC"), -40, 150),
                       availableMemoryMiB=metric(host.get("availableMemoryMiB"), 0, 1e8),
                       chromiumPssMiB=metric(host.get("chromiumPssMiB"), 0, 1e8))
            flags = host.get("throttled")
            if isinstance(flags, str) and re.fullmatch(r"0x[0-9a-fA-F]{1,8}", flags):
                out["throttled"] = flags.lower()
        return out
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        # Never retransmit an old healthy reading when the local source fails.
        out.update({k: None for k in FIELDS - {"schemaVersion", "deviceId", "sentAt", "engineVersion", "status"}})
        out["status"] = "telemetry-invalid"
        return out

def validate(d, now):
    if not isinstance(d, dict) or set(d) != FIELDS:
        raise ValueError("Schema")
    if type(d["schemaVersion"]) is not int or d["schemaVersion"] != 1 or d["engineVersion"] != "1.7":
        raise ValueError("Version")
    if not valid_id(d["deviceId"]) or d["status"] not in STATUSES:
        raise ValueError("Identity or state")
    t = epoch(d["sentAt"])
    if not -30 <= now-t <= 300:
        raise ValueError("Timestamp outside window")
    for k, lo, hi in (("fps", 0, 1000), ("p95Ms", 0, 1e9),
                      ("temperatureC", -40, 150), ("availableMemoryMiB", 0, 1e8),
                      ("chromiumPssMiB", 0, 1e8), ("sampleAgeSeconds", 0, 1e10)):
        if d[k] is not None and not number(d[k], lo, hi):
            raise ValueError("Invalid metric")
    if d["throttled"] is not None and (not isinstance(d["throttled"], str) or not re.fullmatch(r"0x[0-9a-f]{1,8}", d["throttled"])):
        raise ValueError("Invalid throttle flag")
    age = d["sampleAgeSeconds"]
    if d["status"] in HEALTH and (age is None or age > STALE):
        raise ValueError("Stale health")
    if d["status"] == "telemetry-stale" and (age is None or age <= STALE):
        raise ValueError("Invalid stale status")
    if d["status"] not in HEALTH and any(d[k] is not None for k in ("fps", "p95Ms", "temperatureC", "availableMemoryMiB", "chromiumPssMiB", "throttled")):
        raise ValueError("Stale metrics")
    return t

class Registry:
    def __init__(self, db):
        self.db = sqlite3.connect(db, timeout=5)
        self.db.executescript("""
          CREATE TABLE IF NOT EXISTS devices (
            id TEXT PRIMARY KEY, token_hash TEXT NOT NULL UNIQUE,
            sent REAL, received REAL, payload TEXT);
          CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL);
        """)
    def close(self):
        self.db.close()
    def initialize(self, admin):
        with self.db:
            self.db.execute("INSERT INTO settings VALUES ('admin_hash',?)", (digest(admin),))
    def enroll(self, name, token):
        if not valid_id(name) or not token_ok(token):
            raise ValueError("Invalid enrollment")
        with self.db:
            if self.db.execute("SELECT count(*) FROM devices").fetchone()[0] >= MAX_DEVICES:
                raise ValueError("Device limit")
            self.db.execute("INSERT INTO devices(id,token_hash) VALUES (?,?)", (name, digest(token)))
    def authenticate(self, token, name=None):
        if not token_ok(token):
            return False
        if name is None:
            row = self.db.execute("SELECT value FROM settings WHERE name='admin_hash'").fetchone()
        else:
            row = self.db.execute("SELECT token_hash FROM devices WHERE id=?", (name,)).fetchone()
        return row is not None and hmac.compare_digest(row[0], digest(token))
    def ingest(self, d, tok, now):
        t = validate(d, now)
        name = d["deviceId"]
        if not self.authenticate(tok, name):
            return 401
        payload = json.dumps(d, sort_keys=True, separators=(",", ":"), allow_nan=False)
        with self.db:
            row = self.db.execute("SELECT sent,received,payload FROM devices WHERE id=?", (name,)).fetchone()
            if row[0] is not None:
                if t == row[0] and payload == row[2]:
                    return 200  # Idempotent, does not refresh last seen.
                if t <= row[0]:
                    return 409
                if now-row[1] < 10:
                    return 429
            self.db.execute("UPDATE devices SET sent=?,received=?,payload=? WHERE id=?",
                            (t,now,payload,name))
        return 200
    def list(self, now):
        rows = []
        for name, seen, payload in self.db.execute("SELECT id,received,payload FROM devices ORDER BY id"):
            status = "never-seen" if seen is None else ("offline" if now-seen >= OFFLINE else "online")
            reading = json_load(payload) if payload else None
            renderer = "unknown"
            if status == "online" and reading:
                renderer = reading["status"]
                if renderer in HEALTH and (reading["sampleAgeSeconds"] + max(0, now-epoch(reading["sentAt"])) > STALE):
                    renderer = "telemetry-stale"
            rows.append({"deviceId":name,"connection":status,
                         "lastSeen":stamp(seen) if seen is not None else None,
                         "rendererState":renderer,
                         "telemetry":reading})
        return rows

class Receiver(BaseHTTPRequestHandler):
    server_version = "AetherMonitor/1.9"
    sys_version = ""
    def log_message(self, *args):
        pass  # Never log URLs, headers, tokens or payloads.
    def setup(self):
        super().setup()
        self.connection.settimeout(5)
    def reply(self, status, data):
        raw = json.dumps(data, allow_nan=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(raw)
    def token(self):
        val = self.headers.get("Authorization", "")
        return val[7:] if val.startswith("Bearer ") else ""
    def do_POST(self):
        if self.path != "/v19/heartbeat":
            self.reply(404, {"error":"not-found"})
            return
        try:
            if self.headers.get("Transfer-Encoding") or self.headers.get_content_type() != "application/json":
                self.reply(400, {"error":"invalid-request"})
                return
            lengths = self.headers.get_all("Content-Length") or []
            if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,6}", lengths[0]):
                raise ValueError("Length")
            size = int(lengths[0])
            if not 0 < size <= MAX_BODY:
                self.reply(413, {"error":"size"})
                return
            body = self.rfile.read(size)
            if len(body) != size:
                raise ValueError("Incomplete")
            d = json_load(body)
            status = self.server.registry.ingest(d, self.token(), time.time())
            self.reply(status, {"accepted":status == 200})
        except (ValueError, TypeError, KeyError, OverflowError):
            self.reply(400, {"error":"invalid-request"})
        except sqlite3.Error:
            self.reply(503, {"error":"storage-unavailable"})
    def do_GET(self):
        if self.path != "/v19/devices":
            self.reply(404, {"error":"not-found"})
        elif not self.server.registry.authenticate(self.token()):
            self.reply(401, {"error":"unauthorized"})
        else:
            self.reply(200, {"devices":self.server.registry.list(time.time())})

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def target(base, path, allow_http=False):
    u = urllib.parse.urlsplit(base)
    if not u.hostname or u.username or u.password or u.path not in ("", "/") or u.query or u.fragment:
        raise ValueError("Receiver URL must be an origin only")
    if u.scheme != "https" and not (allow_http and u.scheme == "http" and u.hostname in {"127.0.0.1", "::1"}):
        raise ValueError("HTTPS required; HTTP allowed only in explicit loopback lab")
    return base.rstrip("/") + path

def send(base, path, token, data=None, allow_http=False):
    url = target(base, path, allow_http)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(),
                                         urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    blob = json.dumps(data, separators=(",", ":"), allow_nan=False).encode("utf-8") if data is not None else None
    req = urllib.request.Request(url, data=blob, headers={"Authorization":"Bearer "+token, "Content-Type":"application/json"})
    try:
        with opener.open(req, timeout=5) as r:
            limit = 2_000_000 if data is None else MAX_BODY
            raw = r.read(limit+1)
            if len(raw) > limit:
                raise ValueError("Response too large")
            return r.status, json_load(raw)
    except urllib.error.HTTPError as e:
        e.close()
        return e.code, None
    except (OSError, ValueError):
        return 0, None

def next_delay(failures):
    return min(300, INTERVAL * 2 ** min(max(failures, 0), 3))

def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    init = sub.add_parser("init")
    init.add_argument("--directory", type=Path, required=True)
    init.add_argument("--device", required=True)
    srv = sub.add_parser("serve")
    srv.add_argument("--database", type=Path, required=True)
    srv.add_argument("--port", type=int, default=8094)
    for name in ("agent", "list"):
        q = sub.add_parser(name)
        q.add_argument("--receiver", required=True)
        q.add_argument("--token-file", type=Path, required=True)
        q.add_argument("--allow-loopback-http", action="store_true")
        if name == "agent":
            q.add_argument("--device", required=True)
            q.add_argument("--player-id", required=True)
            q.add_argument("--data-directory", type=Path, required=True)
            q.add_argument("--once", action="store_true")
    a = p.parse_args()
    os.umask(0o077)
    try:
        if a.cmd == "init":
            if not valid_id(a.device):
                raise ValueError("Invalid device ID")
            a.directory.mkdir(mode=0o700, parents=True, exist_ok=False)
            admin, device = new_token(), new_token()
            r = Registry(a.directory / "monitor.sqlite")
            try:
                r.initialize(admin)
                r.enroll(a.device, device)
                write_new(a.directory / "admin.token", admin)
                write_new(a.directory / "device.token", device)
            finally:
                r.close()
            print("Initialized local lab. Keep token files private and outside Git.")
        elif a.cmd == "serve":
            if not a.database.is_file():
                raise ValueError("Initialize the monitoring database first")
            r = Registry(a.database)
            with HTTPServer(("127.0.0.1", a.port), Receiver) as server:
                server.registry = r
                print(f"Monitoring lab on http://127.0.0.1:{server.server_port}", flush=True)
                try:
                    server.serve_forever()
                finally:
                    r.close()
        elif a.cmd == "list":
            tok = read_token(a.token_file)
            status, result = send(a.receiver, "/v19/devices", tok, allow_http=a.allow_loopback_http)
            if status != 200:
                raise ValueError(f"Cannot retrieve devices (HTTP {status})")
            print(json.dumps(result, indent=2))
        else:
            if not valid_id(a.device):
                raise ValueError("Invalid device ID")
            uuid.UUID(a.player_id)
            tok = read_token(a.token_file)
            target(a.receiver, "/v19/heartbeat", a.allow_loopback_http)
            failures = 0
            while True:
                d = snapshot(a.data_directory, a.device, a.player_id, time.time())
                status, response = send(a.receiver, "/v19/heartbeat", tok, d, a.allow_loopback_http)
                accepted = status == 200 and isinstance(response, dict) and response.get("accepted") is True
                failures = 0 if accepted else failures+1
                print(stamp(), "accepted" if accepted else "not-delivered", "HTTP",status,"state",d["status"],flush=True)
                if a.once:
                    return 0 if accepted else 1
                time.sleep(next_delay(failures))
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, sqlite3.Error):
        print("Monitoring command failed. Check paths, private credentials and configuration.", file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
