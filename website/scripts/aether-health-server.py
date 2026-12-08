#!/usr/bin/env python3
"""Optional local Linux static server and read-only health API for Aether V1.6.
No remote listener, third-party packages, disk logging, or privileged commands.
Run as the kiosk user, on a new port, using a trusted static build directory.
"""
import argparse
from datetime import datetime, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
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

class Handler(SimpleHTTPRequestHandler):
    cache = HealthCache()

    def log_message(self, fmt, *args):
        # No per-request disk/journal spam in an unattended player.
        pass

    def list_directory(self, path):
        self.send_error(403, "Directory listing disabled")
        return None

    def send_head(self):
        # Restrict requests to the loopback address, including Host and Origin.
        host = self.headers.get("Host")
        port = self.server.server_port
        allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
        origin = self.headers.get("Origin")
        if host not in allowed or (origin is not None and origin != f"http://{host}"):
            self.send_error(403, "Local origin required")
            return None
        path = urlsplit(self.path)
        if path.path == "/__aether/health":
            try:
                data = json.dumps(self.cache.get(), allow_nan=False).encode("utf-8")
            except (OSError, ValueError):
                self.send_error(503, "Host metrics unavailable")
                return None
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if self.command == "GET":
                self.wfile.write(data)
            return None
        # Prevent access through symlinks that leave the trusted build directory.
        if not Path(self.translate_path(self.path)).resolve().is_relative_to(Path(self.directory).resolve()):
            self.send_error(403)
            return None
        return super().send_head()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--port", type=int, default=8092)
    args = parser.parse_args()
    if not (args.directory / "scene-lab/effects-v16/index.html").is_file():
        parser.error("Directory must contain built V1.6 laboratory")
    if not 1024 <= args.port <= 65535:
        parser.error("Use an unprivileged port")
    with ThreadingHTTPServer(("127.0.0.1", args.port),
                             partial(Handler, directory=str(args.directory.resolve()))) as server:
        print(f"Aether V1.6 local health server: http://127.0.0.1:{args.port}/scene-lab/effects-v16/", flush=True)
        server.serve_forever()

if __name__ == "__main__":
    main()
