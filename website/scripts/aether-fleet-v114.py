#!/usr/bin/env python3
"""V1.14 loopback-only tenant access control prototype, additive schema."""
import argparse
import base64
import hashlib
import importlib.util
import os
import re
import sqlite3
import sys
import time
from http.server import HTTPServer
from pathlib import Path
from contextlib import contextmanager

spec = importlib.util.spec_from_file_location("fleet_v113", Path(__file__).with_name("aether-fleet-v113.py"))
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
v, m = g.v, g.m
ROLES = ("viewer", "operator")
AGENT = {"/v110/poll", "/v110/ack", "/v112/heartbeat"}
WRITES = {"/v114/publish", "/v114/rollback", "/v114/metadata"}


class Denied(Exception):
    def __init__(self, status, reason):
        self.status, self.reason = status, reason


class Registry(g.Registry):
    def __init__(self, db):
        super().__init__(db)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS tenants_v114 (
            id TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS ownership_v114 (
            device TEXT PRIMARY KEY REFERENCES devices(id),
            tenant TEXT NOT NULL REFERENCES tenants_v114(id));
        CREATE INDEX IF NOT EXISTS ownership_tenant_v114 ON ownership_v114(tenant,device);
        CREATE TABLE IF NOT EXISTS credentials_v114 (
            id TEXT PRIMARY KEY, tenant TEXT NOT NULL REFERENCES tenants_v114(id),
            role TEXT NOT NULL CHECK(role IN ('viewer','operator')),
            token_hash TEXT NOT NULL UNIQUE, revoked INTEGER NOT NULL DEFAULT 0
            CHECK(revoked IN (0,1)));
        """)
        self.db.commit()

    @contextmanager
    def transaction(self, write=False):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield

    def create_tenant(self, tenant):
        if not m.valid_id(tenant):
            raise ValueError("Invalid tenant ID")
        with self.db:
            self.db.execute("INSERT INTO tenants_v114 VALUES (?)", (tenant,))

    def bind(self, device, tenant):
        if not m.valid_id(device) or not m.valid_id(tenant):
            raise ValueError("Invalid identity")
        # No reassignment. Explicit migration and history policy required for transfer.
        with self.db:
            self.db.execute("INSERT INTO ownership_v114 VALUES (?,?)", (device, tenant))

    def issue(self, credential, tenant, role, token):
        if not m.valid_id(credential) or not m.valid_id(tenant) or role not in ROLES or not m.token_ok(token):
            raise ValueError("Invalid credential")
        hashed = m.digest(token)
        with self.transaction(True):
            if self.authenticate(token) or self.db.execute("SELECT 1 FROM devices WHERE token_hash=?", (hashed,)).fetchone():
                raise ValueError("Credential collision")
            self.db.execute("INSERT INTO credentials_v114(id,tenant,role,token_hash) VALUES (?,?,?,?)",
                            (credential,tenant,role,hashed))

    def revoke(self, credential):
        with self.db:
            if self.db.execute("UPDATE credentials_v114 SET revoked=1 WHERE id=?", (credential,)).rowcount != 1:
                raise ValueError("Unknown credential")

    def principal(self, token):
        if self.authenticate(token):
            return {"role":"platform-admin","tenantId":None}
        if m.token_ok(token):
            row = self.db.execute("SELECT tenant,role FROM credentials_v114 WHERE token_hash=? AND revoked=0",
                                  (m.digest(token),)).fetchone()
            if row:
                return {"role":row[1],"tenantId":row[0]}
        raise Denied(401,"unauthorized")

    def owner(self, device):
        row = self.db.execute("SELECT tenant FROM ownership_v114 WHERE device=?", (device,)).fetchone()
        return row[0] if row else None

    def require_device(self, principal, device):
        # Same answer for nonexistent and foreign device IDs.
        if not self.enrolled(device) or (principal["role"] != "platform-admin" and self.owner(device) != principal["tenantId"]):
            raise Denied(404,"not-found")

    def scoped_fleet(self, token, now):
        with self.transaction():
            p = self.principal(token)
            if p["role"] == "platform-admin":
                names = self.db.execute("SELECT id FROM devices ORDER BY id")
            else:
                names = self.db.execute("SELECT device FROM ownership_v114 WHERE tenant=? ORDER BY device", (p["tenantId"],))
            devices = [self.fleet_device(name,now) for (name,) in names]
            return {"access":p,"devices":devices}

    def fleet_device(self, name, now):
        # Never materialize another tenant's configuration or telemetry.
        row=self.db.execute("SELECT seen,report,confirmed_rev,confirmed_at,confirmed_session FROM fleet_v112 WHERE device=?",(name,)).fetchone()
        seen=row[0] if row else None
        connection="never-seen" if seen is None else "offline" if now-seen>=m.OFFLINE else "online"
        d=m.json_load(row[1]) if row else None
        current=bool(connection=="online" and d and d["sampleAt"] and -5<=now-m.epoch(d["sampleAt"])<=m.STALE and d["status"] in m.HEALTH)
        conf=row[2] if row else None
        status=self.status(name)
        status.pop("rendererApplied",None)
        desired=self.desired(name)
        return {**status,"connection":connection,"lastSeen":m.stamp(seen) if seen is not None else None,
            "rendererState":d["status"] if current else "unknown" if connection!="online" else "telemetry-stale" if d and d["status"] in m.HEALTH else d["status"] if d else "unknown",
            "telemetry":d if current else None,"confirmedRevision":conf,
            "confirmedAt":m.stamp(row[3]) if row and row[3] is not None else None,
            "confirmationState":"confirmed-event" if conf is not None and conf==status["desiredRevision"] and current and row[4]==d["sessionId"] else "historical" if conf is not None else "unverified",
            "configuration":desired["config"] if desired else v.default_config(),
            "metadata":self.metadata(name),"tenantId":self.owner(name)}

    def scoped_write(self, token, route, body):
        # Authorization and mutations share the same SQLite write transaction.
        with self.transaction(True):
            p = self.principal(token)
            if p["role"] == "viewer" or (route == "/v114/metadata" and p["role"] != "platform-admin"):
                raise Denied(403,"forbidden")
            name = body.get("deviceId")
            self.require_device(p,name)
            expected = v.revision(body.get("expectedRevision"))
            if route == "/v114/metadata":
                v.keys(body,("deviceId","expectedRevision",*g.LABELS))
                customer,site,display = (g.label(body[k]) for k in g.LABELS)
                if site and not customer:
                    raise ValueError("Site requires customer")
                previous=self.metadata(name)
                if previous["revision"]!=expected:
                    raise v.Conflict()
                if tuple(previous[k] for k in g.LABELS)==(customer,site,display):
                    return previous
                rev=v.revision(expected+1)
                self.db.execute("""INSERT INTO fleet_labels_v113 VALUES(?,?,?,?,?)
                    ON CONFLICT(device) DO UPDATE SET customer=excluded.customer,site=excluded.site,
                    display_name=excluded.display_name,revision=excluded.revision""",(name,customer,site,display,rev))
                return self.metadata(name)
            rollback=route=="/v114/rollback"
            v.keys(body,("deviceId","expectedRevision") if rollback else ("deviceId","expectedRevision","config"))
            row=self.db.execute("SELECT rev,config,previous FROM config_v110 WHERE device=?",(name,)).fetchone()
            current=row[0] if row else 0
            if expected!=current or (rollback and (not row or row[2] is None)):
                raise v.Conflict()
            config=m.json_load(row[2]) if rollback else body["config"]
            out=v.envelope(name,current+1,config)
            old=row[1] if row else v.canonical(v.default_config())
            self.db.execute("""INSERT INTO config_v110(device,rev,config,previous) VALUES(?,?,?,?)
                ON CONFLICT(device) DO UPDATE SET rev=excluded.rev,config=excluded.config,previous=excluded.previous""",
                (name,out["revision"],v.canonical(config),old))
            return out


class Receiver(g.Receiver):
    server_version = "AetherFleet/1.14"
    def token(self):
        return super().token() if len(self.headers.get_all("Authorization") or []) == 1 else ""

    def do_GET(self):
        if not self.allowed_ui():
            return self.reply(403,{"error":"local-origin-required"})
        if self.path == "/v114/fleet":
            try:
                return self.reply(200,self.server.registry.scoped_fleet(self.token(),time.time()))
            except Denied as e:
                return self.reply(e.status,{"error":e.reason})
            except sqlite3.Error:
                return self.reply(503,{"error":"storage-unavailable"})
        if self.path != "/":
            return self.reply(404,{"error":"not-found"})
        body=Path(__file__).with_name("aether-fleet-v114.html").read_bytes()
        script=re.search(rb"<script>(.*?)</script>",body,re.S)[1].replace(b"\r\n",b"\n")
        digest=base64.b64encode(hashlib.sha256(script).digest()).decode()
        self.send_response(200)
        self.send_header("Content-Type","text/html; charset=utf-8")
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Security-Policy",f"default-src 'none'; script-src 'sha256-{digest}'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.send_header("X-Content-Type-Options","nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if not self.allowed_ui(self.path in WRITES):
            return self.reject_post(403,"local-origin-required")
        if self.path not in WRITES and self.path not in AGENT:
            return self.reject_post(404,"not-found")
        lengths=self.headers.get_all("Content-Length") or []
        if self.headers.get_all("Transfer-Encoding") or len(lengths)!=1 or not re.fullmatch(r"[0-9]{1,6}",lengths[0]) or not 0<int(lengths[0])<=m.MAX_BODY:
            return self.reject_post(400,"invalid-request")
        if self.headers.get_content_type()!="application/json":
            return self.reject_post(400,"invalid-request")
        if self.path in AGENT:
            return super().do_POST()
        try:
            return self.reply(200,self.server.registry.scoped_write(self.token(),self.path,self.body()))
        except Denied as e:
            return self.reply(e.status,{"error":e.reason})
        except v.Conflict:
            return self.reply(409,{"error":"revision-conflict"})
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError):
            return self.reply(400,{"error":"invalid-request"})
        except sqlite3.Error:
            return self.reply(503,{"error":"storage-unavailable"})


def main():
    p=argparse.ArgumentParser(description=__doc__)
    subs=p.add_subparsers(dest="command",required=True)
    for cmd in ("serve","create-tenant","bind","issue","revoke"):
        s=subs.add_parser(cmd)
        s.add_argument("--database",type=Path,required=True)
        if cmd=="serve":
            s.add_argument("--port",type=int,default=8098)
        else:
            s.add_argument("--admin-token",type=Path,required=True)
        if cmd in ("create-tenant","bind","issue"):
            s.add_argument("--tenant",required=True)
        if cmd=="bind":
            s.add_argument("--device",required=True)
        if cmd in ("issue","revoke"):
            s.add_argument("--credential",required=True)
        if cmd=="issue":
            s.add_argument("--role",choices=ROLES,required=True)
            s.add_argument("--token-file",type=Path,required=True)
    a=p.parse_args()
    os.umask(0o077)
    try:
        if not a.database.is_file():
            raise ValueError("Existing database required")
        r=Registry(a.database)
        try:
            if a.command=="serve":
                if not 1024<=a.port<=65535:
                    raise ValueError("Invalid port")
                with HTTPServer(("127.0.0.1",a.port),Receiver) as server:
                    server.registry=r
                    print(f"Aether V1.14 tenant lab: http://127.0.0.1:{a.port}/",flush=True)
                    server.serve_forever()
            else:
                if not r.authenticate(m.read_token(a.admin_token)):
                    raise ValueError("Administrator credential rejected")
                if a.command=="create-tenant":
                    r.create_tenant(a.tenant)
                elif a.command=="bind":
                    r.bind(a.device,a.tenant)
                elif a.command=="issue":
                    token=m.new_token()
                    m.write_new(a.token_file,token)
                    try:
                        r.issue(a.credential,a.tenant,a.role,token)
                    except Exception:
                        a.token_file.unlink()
                        raise
                else:
                    r.revoke(a.credential)
                print("Completed. Keep all credential files private.")
        finally:
            r.close()
    except KeyboardInterrupt:
        return 0
    except (ValueError,OSError,sqlite3.Error):
        print("Command rejected. Check database, credentials, unique IDs and paths.",file=sys.stderr)
        return 1
    return 0


if __name__=="__main__":
    sys.exit(main())
