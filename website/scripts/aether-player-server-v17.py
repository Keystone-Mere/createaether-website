#!/usr/bin/env python3
"""Loopback-only static signage and bounded telemetry server for Aether V1.7.
Run as the kiosk user. Keep configuration and data outside the static build.
No cloud, third-party packages, or privileged commands.
"""
import argparse
from datetime import datetime, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import math
import socket
from pathlib import Path
import re
import subprocess
import threading
import time
from urllib.parse import urlsplit

PROCS = Path("/proc")
THERMAL = Path("/sys/class/thermal/thermal_zone0/temp")

def read_metric(path, fn):
    try:
        return fn(path.read_text())
    except (OSError, ValueError, IndexError, KeyError):
        return None

def memory_map(text):
    return {line.split(":")[0]: int(line.split()[1]) for line in text.splitlines()
            if ":" in line and len(line.split()) >= 2 and line.split()[1].isdigit()}

def chromium_memory():
    count = rss_seen = pss_seen = rss = pss = 0
    for proc in PROCS.iterdir():
        if not proc.name.isdigit():
            continue
        name = read_metric(proc / "comm", str.strip)
        if name not in ("chromium", "chromium-browse", "chrome"):
            continue
        count += 1
        r = read_metric(proc / "status", lambda txt: memory_map(txt)["VmRSS"])
        p = read_metric(proc / "smaps_rollup", lambda txt: memory_map(txt)["Pss"])
        if r is not None:
            rss_seen += 1
            rss += r
        if p is not None:
            pss_seen += 1
            pss += p
    # Do not label partial process totals as whole-browser totals.
    return count, round(rss / 1024, 2) if rss_seen == count else None, round(pss / 1024, 2) if pss_seen == count else None, pss_seen

def throttled():
    try:
        output = subprocess.run(["vcgencmd", "get_throttled"], capture_output=True, text=True,
                                timeout=2, check=True).stdout.strip()
        match = re.fullmatch(r"throttled=(0x[0-9a-fA-F]+)", output)
        return match[1] if match else None
    except (OSError, subprocess.SubprocessError):
        return None

def collect():
    mem = read_metric(PROCS / "meminfo", memory_map) or {}
    count, rss, pss, readable = chromium_memory()
    temp = read_metric(THERMAL, lambda txt: round(float(txt.strip()) / 1000, 2))
    return {
        "schemaVersion": 1, "timestamp": datetime.now(timezone.utc).isoformat(),
        "uptimeSeconds": read_metric(PROCS / "uptime", lambda txt: float(txt.split()[0])),
        "load1m": read_metric(PROCS / "loadavg", lambda txt: float(txt.split()[0])),
        "availableMemoryMiB": round(mem["MemAvailable"] / 1024, 2) if "MemAvailable" in mem else None,
        "swapUsedMiB": round((mem["SwapTotal"] - mem["SwapFree"]) / 1024, 2)
            if "SwapTotal" in mem and "SwapFree" in mem else None,
        "temperatureC": temp, "throttled": throttled(),
        "chromiumProcesses": count, "chromiumRssMiB": rss, "chromiumPssMiB": pss,
        "chromiumPssReadable": readable,
    }

class HealthCache:
    def __init__(self):
        self.lock = threading.Lock()
        self.last = float("-inf")
        self.data = None

    def get(self):
        with self.lock:
            if self.data is None or time.monotonic() - self.last >= 15:
                self.data = collect()
                self.last = time.monotonic()
            return self.data

MAX_BODY = 65536
MAX_LOG_BYTES = 4 * 1024 * 1024
LOG_FILES = 3
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
HEALTH_STATES = {"starting", "healthy", "degraded", "stalled", "paused", "hidden", "fault"}

def timestamp(value):
    if not isinstance(value, str) or len(value) > 40:
        return False
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).tzinfo is not None
    except ValueError:
        return False

def number(value, maximum, nullable=False):
    if value is None:
        return nullable
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value <= maximum

def label(value, maximum):
    return isinstance(value, str) and 0 < len(value) <= maximum

def validate_batch(data):
    if not isinstance(data, dict) or data.get("schemaVersion") != 1 or data.get("engineVersion") != "1.7":
        raise ValueError("Schema")
    for field in ("playerId", "sessionId"):
        if not isinstance(data.get(field), str) or not UUID.fullmatch(data[field]):
            raise ValueError("Identity")
    if type(data.get("identityPersistent")) is not bool or not timestamp(data.get("sentAt")) or data.get("presentation") != "viewport":
        raise ValueError("Metadata")
    viewport = data.get("viewport")
    if not isinstance(viewport, dict) or not all(number(viewport.get(k), 32768) for k in ("width", "height")):
        raise ValueError("Viewport")
    history, events = data.get("history"), data.get("events")
    if not isinstance(history, list) or len(history) > 60 or not isinstance(events, list) or len(events) > 40:
        raise ValueError("Batch size")
    for row in history:
        if not isinstance(row, dict) or not timestamp(row.get("timestamp")) or row.get("health") not in HEALTH_STATES:
            raise ValueError("History row")
        ctx = row.get("context")
        if not isinstance(ctx, dict) or not all(label(ctx.get(k), 80) for k in ("environment", "profile", "mode")) or not all(type(ctx.get(k)) is bool for k in ("paused", "hidden", "fullscreen")):
            raise ValueError("Context")
        for key, limit, nullable in (("uptimeSeconds", 1e10, False), ("fps", 1000, True), ("jsMs", 100000, True),
                                     ("worstP95Ms", 1e9, True), ("renderSamples", 10000, False),
                                     ("width", 32768, True), ("height", 32768, True), ("lastRenderAgeMs", 1e12, True)):
            if key not in row or not number(row[key], limit, nullable):
                raise ValueError("Metric")
    for event in events:
        if not isinstance(event, dict) or not timestamp(event.get("timestamp")) or not label(event.get("kind"), 40) or not label(event.get("detail"), 240):
            raise ValueError("Event")
    return data

class BoundedLog:
    """One active NDJSON segment plus two archived segments, maximum 12 MiB."""
    def __init__(self, directory, limit=MAX_LOG_BYTES):
        self.directory = directory
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = directory / "telemetry.ndjson"
        self.limit = limit
        self.lock = threading.Lock()

    def segment(self, index):
        return self.path if index == 0 else self.directory / f"telemetry.ndjson.{index}"

    def append(self, record):
        line = (json.dumps(record, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
        if len(line) > self.limit:
            raise ValueError("Record exceeds segment capacity")
        with self.lock:
            # Repair a partial final line left by power loss before appending.
            if self.path.exists():
                with self.path.open("rb+") as file:
                    size = file.seek(0, os.SEEK_END)
                    if size:
                        file.seek(-1, os.SEEK_END)
                        if file.read(1) != b"\n":
                            file.seek(max(0, size - MAX_BODY * 2))
                            block = file.read()
                            end = block.rfind(b"\n")
                            file.truncate(size - len(block) + end + 1 if end >= 0 else 0)
                    size = file.seek(0, os.SEEK_END)
                if size + len(line) > self.limit:
                    for i in range(LOG_FILES - 1, 0, -1):
                        previous = self.segment(i - 1)
                        if previous.exists():
                            os.replace(previous, self.segment(i))
            with self.path.open("ab") as file:
                file.write(line)
                file.flush()
                os.fsync(file.fileno())

class Handler(SimpleHTTPRequestHandler):
    cache = HealthCache()

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, fmt, *args):
        pass

    def list_directory(self, path):
        self.send_error(403, "Directory listing disabled")
        return None

    def allowed(self, write=False):
        host = self.headers.get("Host")
        origin = self.headers.get("Origin")
        if host not in {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}:
            return False
        if write:
            return origin == f"http://{host}" and self.headers.get("Sec-Fetch-Site", "same-origin") == "same-origin"
        return origin is None or origin == f"http://{host}"

    def json_response(self, data, status=200):
        blob = json.dumps(data, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(blob)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(blob)

    def send_head(self):
        if not self.allowed():
            self.send_error(403, "Local origin required")
            return None
        path = urlsplit(self.path).path
        if path == "/__aether/health":
            try:
                self.json_response(self.cache.get())
            except (OSError, ValueError):
                self.send_error(503, "Host metrics unavailable")
            return None
        if path == "/__aether/config":
            config = self.server.config_path
            if config is None or not config.is_file():
                self.send_error(404, "No local configuration")
            else:
                try:
                    with config.open("rb") as file:
                        raw = file.read(MAX_BODY + 1)
                    if len(raw) > MAX_BODY:
                        raise ValueError("Configuration exceeds limit")
                    data = json.loads(raw)
                    if not isinstance(data, dict):
                        raise ValueError("Configuration must be an object")
                    self.json_response(data)
                except (OSError, ValueError, UnicodeError):
                    self.send_error(503, "Configuration unavailable")
            return None
        if path.startswith("/__aether/"):
            self.send_error(404)
            return None
        if not Path(self.translate_path(self.path)).resolve().is_relative_to(Path(self.directory).resolve()):
            self.send_error(403)
            return None
        return super().send_head()

    def do_POST(self):
        if not self.allowed(write=True):
            self.send_error(403, "Same local origin required")
            return
        if urlsplit(self.path).path != "/__aether/telemetry":
            self.send_error(404)
            return
        if self.headers.get_content_type() != "application/json" or self.headers.get("Transfer-Encoding"):
            self.send_error(415)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_BODY:
                self.send_error(413)
                return
            raw = self.rfile.read(size)
            if len(raw) != size:
                raise ValueError("Incomplete request")
            batch = validate_batch(json.loads(raw))
        except (ValueError, UnicodeError, TypeError, OverflowError, RecursionError, socket.timeout):
            self.send_error(400, "Invalid telemetry")
            return
        try:
            host = self.cache.get()
        except (OSError, ValueError):
            host = None
        try:
            self.server.telemetry_log.append({"receivedAt": datetime.now(timezone.utc).isoformat(), "browser": batch, "host": host})
        except (OSError, ValueError):
            self.send_error(503, "Local log unavailable")
            return
        self.json_response({"accepted": True, "host": host})

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--data-directory", required=True, type=Path)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--port", type=int, default=8093)
    args = parser.parse_args()
    root = args.directory.resolve()
    data = args.data_directory.resolve()
    config = args.config.resolve() if args.config else None
    if not (root / "display/enterprise-v17/index.html").is_file():
        parser.error("Directory must contain built V1.7 signage player")
    if data.is_relative_to(root) or root.is_relative_to(data) or (config and config.is_relative_to(root)):
        parser.error("Data and configuration must not be inside the static root; use a dedicated data directory")
    if not 1024 <= args.port <= 65535:
        parser.error("Use an unprivileged port")
    os.umask(0o077)
    with ThreadingHTTPServer(("127.0.0.1", args.port), partial(Handler, directory=str(root))) as server:
        server.config_path = config
        server.telemetry_log = BoundedLog(data)
        print(f"Aether V1.7 player: http://127.0.0.1:{args.port}/display/enterprise-v17/", flush=True)
        server.serve_forever()

if __name__ == "__main__":
    main()
