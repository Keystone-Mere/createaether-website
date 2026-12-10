#!/usr/bin/env python3
"""V1.13 local fleet grouping. Existing V1.12 agent and renderer unchanged."""
import argparse
import base64
import hashlib
import importlib.util
import re
import sqlite3
import sys
import time
from http.server import HTTPServer
from pathlib import Path

spec = importlib.util.spec_from_file_location("fleet_v112", Path(__file__).with_name("aether-fleet-v112.py"))
f = importlib.util.module_from_spec(spec)
spec.loader.exec_module(f)
v, m = f.v, f.m
LABELS = ("customer", "site", "displayName")


def label(value):
    if not isinstance(value, str) or len(value) > 80 or value != value.strip() or (value and not all(c.isprintable() for c in value)):
        raise ValueError("Invalid label")
    return value


class Registry(f.Registry):
    def __init__(self, db):
        super().__init__(db)
        self.db.execute("""CREATE TABLE IF NOT EXISTS fleet_labels_v113 (
            device TEXT PRIMARY KEY REFERENCES devices(id),
            customer TEXT NOT NULL, site TEXT NOT NULL, display_name TEXT NOT NULL,
            revision INTEGER NOT NULL)""")
        self.db.commit()

    def metadata(self, name):
        row = self.db.execute("SELECT customer,site,display_name,revision FROM fleet_labels_v113 WHERE device=?", (name,)).fetchone()
        return dict(zip((*LABELS, "revision"), row or ("", "", "", 0)))

    def assign(self, request):
        v.keys(request, ("deviceId", "expectedRevision", *LABELS))
        name = request["deviceId"]
        if not m.valid_id(name):
            raise ValueError("Invalid device")
        expected = v.revision(request["expectedRevision"])
        customer, site, display_name = (label(request[k]) for k in LABELS)
        if site and not customer:
            raise ValueError("Site requires a customer")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if not self.enrolled(name):
                raise KeyError("Unknown device")
            previous = self.metadata(name)
            if previous["revision"] != expected:
                raise v.Conflict("Metadata revision changed")
            if tuple(previous[k] for k in LABELS) == (customer, site, display_name):
                return previous
            revision = v.revision(expected + 1)
            self.db.execute("""INSERT INTO fleet_labels_v113 VALUES(?,?,?,?,?)
                ON CONFLICT(device) DO UPDATE SET customer=excluded.customer,
                site=excluded.site,display_name=excluded.display_name,revision=excluded.revision""",
                (name, customer, site, display_name, revision))
            return self.metadata(name)

    def fleet(self, now):
        return [{**d, "metadata": self.metadata(d["deviceId"])} for d in super().fleet(now)]


class Receiver(f.Receiver):
    def do_GET(self):
        if self.path not in ("/", "/v113/fleet"):
            return super().do_GET()
        if not self.allowed_ui():
            return self.reply(403, {"error": "local-origin-required"})
        if self.path == "/v113/fleet":
            if not self.server.registry.authenticate(self.token()):
                return self.reply(401, {"error": "unauthorized"})
            try:
                return self.reply(200, {"devices": self.server.registry.fleet(time.time())})
            except sqlite3.Error:
                return self.reply(503, {"error": "storage-unavailable"})
        body = Path(__file__).with_name("aether-fleet-v113.html").read_bytes()
        script = re.search(rb"<script>(.*?)</script>", body, re.S)[1].replace(b"\r\n", b"\n")
        digest = base64.b64encode(hashlib.sha256(script).digest()).decode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", f"default-src 'none'; script-src 'sha256-{digest}'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def reject_post(self, status, error):
        # Consume a bounded, well-framed body before closing the connection.
        lengths = self.headers.get_all("Content-Length") or []
        if (not self.headers.get_all("Transfer-Encoding") and len(lengths) == 1
                and re.fullmatch(r"[0-9]{1,6}", lengths[0])):
            size = int(lengths[0])
            if 0 < size <= m.MAX_BODY:
                try:
                    self.rfile.read(size)
                except OSError:
                    pass
        return self.reply(status, {"error": error})

    def do_POST(self):
        if self.headers.get("Origin") is not None and not self.allowed_ui(True):
            return self.reject_post(403, "local-origin-required")
        if self.path != "/v113/metadata":
            return super().do_POST()
        if not self.allowed_ui(True):
            return self.reject_post(403, "local-origin-required")
        if not self.server.registry.authenticate(self.token()):
            return self.reject_post(401, "unauthorized")
        try:
            return self.reply(200, self.server.registry.assign(self.body()))
        except v.Conflict:
            return self.reply(409, {"error": "metadata-conflict"})
        except KeyError:
            return self.reply(400, {"error": "unknown-device-or-field"})
        except (ValueError, TypeError, AttributeError, OverflowError, RecursionError):
            return self.reply(400, {"error": "invalid-request"})
        except sqlite3.Error:
            return self.reply(503, {"error": "storage-unavailable"})


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=["serve"])
    p.add_argument("--database", required=True, type=Path)
    p.add_argument("--port", type=int, default=8098)
    a = p.parse_args()
    if not a.database.is_file() or not 1024 <= a.port <= 65535:
        p.error("Existing lab database and valid port required")
    try:
        r = Registry(a.database)
        try:
            with HTTPServer(("127.0.0.1", a.port), Receiver) as server:
                server.registry = r
                print(f"Aether V1.13 fleet lab: http://127.0.0.1:{a.port}/", flush=True)
                server.serve_forever()
        finally:
            r.close()
    except KeyboardInterrupt:
        return 0
    except (OSError, sqlite3.Error, ValueError):
        print("Fleet startup failed. Check database and port.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
