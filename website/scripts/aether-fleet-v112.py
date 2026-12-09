#!/usr/bin/env python3
"""Local V1.12 fleet lab. No public listener, no renderer changes."""
import argparse
import base64
import hashlib
import importlib.util
import json
import os
import re
import sqlite3
import sys
import time
import uuid
from http.server import HTTPServer
from pathlib import Path

spec = importlib.util.spec_from_file_location("config_v110", Path(__file__).with_name("aether-remote-config-v110.py"))
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)
m = v.m
REPORT_FIELDS = {"deviceId","sentAt","playerId","sessionId","status","sampleAt","environment","mode","profile",
                 "fps","p95Ms","temperatureC","availableMemoryMiB","chromiumPssMiB","throttled","confirmation"}
BLOB = re.compile(r"[a-f0-9]{64}")
EVENT = re.compile(r"([A-Za-z0-9_-]{1,64}) revision ([0-9]{1,10}) ([a-f0-9]{64})")
UUID = re.compile(r"[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}",re.I)
MAX_LOG_SCAN = 262144

def valid_uuid(x):
    return isinstance(x,str) and UUID.fullmatch(x) is not None

def blank(device, player, now):
    d = dict.fromkeys(REPORT_FIELDS)
    d.update(deviceId=device,playerId=player,sentAt=m.stamp(now),status="telemetry-missing")
    return d

def rows_from_logs(directory):
    rows = []
    for name in ("telemetry.ndjson","telemetry.ndjson.1","telemetry.ndjson.2"):
        try:
            with (directory/name).open("rb") as f:
                end=f.seek(0,os.SEEK_END)
                start=max(0,end-MAX_LOG_SCAN)
                f.seek(start)
                data=f.read(MAX_LOG_SCAN)
        except FileNotFoundError:
            continue
        for line in data.split(b"\n")[1 if start else 0:-1]:
            if line:
                row=m.json_load(line)
                rows.append((m.epoch(row["receivedAt"]),row))
    return sorted(rows,key=lambda item:item[0])

def snapshot(directory,device,player,now):
    out=blank(device,player,now)
    try:
        rows=rows_from_logs(directory)
        if not rows:
            return out
        received,row=rows[-1]
        b=row["browser"]
        if b["engineVersion"]!="1.11" or b["schemaVersion"]!=1 or b["playerId"]!=player or not valid_uuid(b["sessionId"]) or received>now+5:
            raise ValueError("Invalid player identity")
        session=b["sessionId"]
        out["sessionId"]=session
        # Inspect only this session; earlier events can never confirm a new session.
        history=[]
        events=[]
        for received,r in rows:
            browser=r["browser"]
            if browser.get("engineVersion")!="1.11" or browser.get("playerId")!=player or browser.get("sessionId")!=session:
                continue
            if received>now+5:
                raise ValueError("Clock")
            for h in browser["history"]:
                at=m.epoch(h["timestamp"])
                if at<=received+5 and at<=now+5:
                    history.append((at,h))
            for e in browser["events"]:
                at=m.epoch(e["timestamp"])
                if at<=received+5 and at<=now+5 and e["kind"] in {"config-rendered","config-applying","config-rollback","config-rejected"}:
                    events.append((at,e))
        if not history:
            return out
        at,h=max(history,key=lambda item:item[0])
        out["sampleAt"]=m.stamp(at)
        if now-at>m.STALE:
            out["status"]="telemetry-stale"
            return out
        c=h["context"]
        v.enum(c["environment"],v.ENVIRONMENTS)
        v.enum(c["mode"],v.MODES)
        v.enum(c["profile"],v.PROFILES)
        v.enum(h["health"],m.HEALTH)
        if any(type(c[k]) is not bool for k in ("hidden","paused")):
            raise ValueError("Invalid context")
        out.update(status="hidden" if c["hidden"] else "paused" if c["paused"] else h["health"],
                   environment=c["environment"],mode=c["mode"],profile=c["profile"],
                   fps=m.metric(h.get("fps"),0,1000),p95Ms=m.metric(h.get("worstP95Ms"),0,1e9))
        host=row.get("host")
        if isinstance(host,dict) and -5<=now-m.epoch(host["timestamp"])<=m.STALE:
            out.update(temperatureC=m.metric(host.get("temperatureC"),-40,150),
                       availableMemoryMiB=m.metric(host.get("availableMemoryMiB"),0,1e8),
                       chromiumPssMiB=m.metric(host.get("chromiumPssMiB"),0,1e8))
            f=host.get("throttled")
            if isinstance(f,str) and re.fullmatch(r"0x[0-9a-fA-F]{1,8}",f):
                out["throttled"]=f
        if events:
            at,e=max(events,key=lambda item:item[0])
            match=EVENT.fullmatch(e["detail"]) if e["kind"]=="config-rendered" else None
            if match and match[1]==device and now-at<=300:
                out["confirmation"]={"revision":v.revision(int(match[2])),"digest":match[3],"at":m.stamp(at)}
        return out
    except (OSError,ValueError,KeyError,TypeError,AttributeError,OverflowError,RecursionError):
        out=blank(device,player,now)
        out["status"]="telemetry-invalid"
        return out

def validate_report(d,now):
    v.keys(d,REPORT_FIELDS)
    if not m.valid_id(d["deviceId"]) or not valid_uuid(d["playerId"]):
        raise ValueError("Identity")
    if d["sessionId"] is not None and not valid_uuid(d["sessionId"]):
        raise ValueError("Session")
    t=m.epoch(d["sentAt"])
    if not -30<=now-t<=300:
        raise ValueError("Clock")
    v.enum(d["status"],m.STATUSES)
    sample=m.epoch(d["sampleAt"]) if d["sampleAt"] is not None else None
    if sample is not None and sample>t+5:
        raise ValueError("Sample clock")
    if d["status"] in m.HEALTH:
        if sample is None or t-sample>m.STALE or d["sessionId"] is None:
            raise ValueError("Stale or missing sample")
        for k,allowed in (("environment",v.ENVIRONMENTS),("mode",v.MODES),("profile",v.PROFILES)):
            v.enum(d[k],allowed)
    else:
        if any(d[k] is not None for k in ("environment","mode","profile","fps","p95Ms","temperatureC","availableMemoryMiB","chromiumPssMiB","throttled","confirmation")):
            raise ValueError("Metrics without valid sample")
    for k,lo,hi in (("fps",0,1000),("p95Ms",0,1e9),("temperatureC",-40,150),("availableMemoryMiB",0,1e8),("chromiumPssMiB",0,1e8)):
        if d[k] is not None and not m.number(d[k],lo,hi):
            raise ValueError("Metric")
    if d["throttled"] is not None and (not isinstance(d["throttled"],str) or not re.fullmatch(r"0x[0-9a-fA-F]{1,8}",d["throttled"])):
        raise ValueError("Throttled")
    c=d["confirmation"]
    if c is not None:
        v.keys(c,("revision","digest","at"))
        v.revision(c["revision"])
        if not isinstance(c["digest"],str) or not BLOB.fullmatch(c["digest"]) or not -5<=t-m.epoch(c["at"])<=300 or d["sessionId"] is None:
            raise ValueError("Confirmation")
    return t

class Registry(v.Registry):
    def __init__(self,db):
        super().__init__(db)
        self.db.execute("""CREATE TABLE IF NOT EXISTS fleet_v112 (
            device TEXT PRIMARY KEY, player TEXT, sent REAL, seen REAL, report TEXT,
            confirmed_rev INTEGER, confirmed_digest TEXT, confirmed_at REAL, confirmed_session TEXT)""")
        self.db.commit()

    def ingest_live(self,d,token,now):
        t=validate_report(d,now)
        name=d["deviceId"]
        if not self.authenticate(token,name):
            return 401
        payload=v.canonical(d)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            old=self.db.execute("SELECT player,sent,seen,report FROM fleet_v112 WHERE device=?",(name,)).fetchone()
            if old:
                if old[0]!=d["playerId"]:
                    return 409
                if t==old[1] and payload==old[3]:
                    return 200
                if t<=old[1]:
                    return 409
                if now-old[2]<10:
                    return 429
            self.db.execute("""INSERT INTO fleet_v112(device,player,sent,seen,report) VALUES(?,?,?,?,?)
                ON CONFLICT(device) DO UPDATE SET sent=excluded.sent,seen=excluded.seen,report=excluded.report""",
                (name,d["playerId"],t,now,payload))
            c=d["confirmation"]
            desired=self.desired(name)
            # A token-authenticated device report is evidence, not hardware attestation.
            if c and desired and c["revision"]==desired["revision"] and c["digest"]==desired["digest"]:
                oldc=self.db.execute("SELECT confirmed_rev,confirmed_at FROM fleet_v112 WHERE device=?",(name,)).fetchone()
                ct=m.epoch(c["at"])
                if oldc[0] is None or c["revision"]>oldc[0] or (c["revision"]==oldc[0] and ct>oldc[1]):
                    self.db.execute("UPDATE fleet_v112 SET confirmed_rev=?,confirmed_digest=?,confirmed_at=?,confirmed_session=? WHERE device=?",
                                    (c["revision"],c["digest"],ct,d["sessionId"],name))
        return 200

    def fleet(self,now):
        result=[]
        for (name,) in self.db.execute("SELECT id FROM devices ORDER BY id"):
            row=self.db.execute("SELECT seen,report,confirmed_rev,confirmed_at,confirmed_session FROM fleet_v112 WHERE device=?",(name,)).fetchone()
            seen=row[0] if row else None
            connection="never-seen" if seen is None else "offline" if now-seen>=m.OFFLINE else "online"
            d=m.json_load(row[1]) if row else None
            current=bool(connection=="online" and d and d["sampleAt"] and -5<=now-m.epoch(d["sampleAt"])<=m.STALE and d["status"] in m.HEALTH)
            conf=row[2] if row else None
            status=self.status(name)
            status.pop("rendererApplied",None)
            desired=self.desired(name)
            result.append({**status,"connection":connection,"lastSeen":m.stamp(seen) if seen is not None else None,
                "rendererState":d["status"] if current else "unknown" if connection!="online" else "telemetry-stale" if d and d["status"] in m.HEALTH else d["status"] if d else "unknown",
                "telemetry":d if current else None,"confirmedRevision":conf,
                "confirmedAt":m.stamp(row[3]) if row and row[3] is not None else None,
                "confirmationState":"confirmed-event" if conf is not None and conf==status["desiredRevision"] and current and row[4]==d["sessionId"] else "historical" if conf is not None else "unverified",
                "configuration":desired["config"] if desired else v.default_config()})
        return result

class Receiver(v.Receiver):
    def allowed_ui(self,write=False):
        host=f"127.0.0.1:{self.server.server_port}"
        origin=self.headers.get("Origin")
        return self.headers.get("Host")==host and (origin==f"http://{host}" if write else origin in (None,f"http://{host}")) and self.headers.get("Sec-Fetch-Site","same-origin") in ("same-origin","none")
    def do_GET(self):
        if not self.allowed_ui():
            return self.reply(403,{"error":"local-origin-required"})
        if self.path=="/":
            body=Path(__file__).with_name("aether-fleet-v112.html").read_bytes()
            script=re.search(rb"<script>(.*?)</script>",body,re.S)[1].replace(b"\r\n",b"\n")
            hashval=base64.b64encode(hashlib.sha256(script).digest()).decode()
            self.send_response(200)
            self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Content-Length",str(len(body)))
            self.send_header("Cache-Control","no-store")
            self.send_header("Content-Security-Policy",f"default-src 'none'; script-src 'sha256-{hashval}'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.send_header("X-Content-Type-Options","nosniff")
            self.end_headers()
            self.wfile.write(body)
        elif self.path=="/v112/fleet":
            if not self.server.registry.authenticate(self.token()):
                return self.reply(401,{"error":"unauthorized"})
            self.reply(200,{"devices":self.server.registry.fleet(time.time())})
        else:
            super().do_GET()
    def do_POST(self):
        if self.headers.get("Origin") is not None and not self.allowed_ui(True):
            return self.reply(403,{"error":"local-origin-required"})
        if self.path=="/v112/heartbeat":
            try:
                code=self.server.registry.ingest_live(self.body(),self.token(),time.time())
                return self.reply(code,{"accepted":code==200})
            except (ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError):
                return self.reply(400,{"error":"invalid-request"})
            except sqlite3.Error:
                return self.reply(503,{"error":"storage-unavailable"})
        # Browser posts require local origin, while existing token-authenticated CLI calls
        # have no Origin. A foreign Origin is rejected before delegation.
        super().do_POST()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    s=sub.add_parser("serve")
    s.add_argument("--database",type=Path,required=True);s.add_argument("--port",type=int,default=8098)
    e=sub.add_parser("enroll")
    e.add_argument("--database",type=Path,required=True);e.add_argument("--device",required=True)
    e.add_argument("--admin-token",type=Path,required=True);e.add_argument("--token-file",type=Path,required=True)
    a=sub.add_parser("agent")
    a.add_argument("--receiver",required=True);a.add_argument("--device",required=True)
    a.add_argument("--player-id",required=True);a.add_argument("--token-file",type=Path,required=True)
    a.add_argument("--directory",type=Path,required=True);a.add_argument("--data-directory",type=Path,required=True)
    a.add_argument("--allow-loopback-http",action="store_true");a.add_argument("--once",action="store_true")
    args=p.parse_args()
    os.umask(0o077)
    try:
        if args.command in ("serve","enroll"):
            if not args.database.is_file():
                raise ValueError("Initialize V1.9 lab first")
            reg=Registry(args.database)
            try:
                if args.command=="serve":
                    if not 1024<=args.port<=65535: raise ValueError("Port")
                    with HTTPServer(("127.0.0.1",args.port),Receiver) as server:
                        server.registry=reg
                        print(f"Aether fleet lab: http://127.0.0.1:{server.server_port}/",flush=True)
                        server.serve_forever()
                else:
                    if not reg.authenticate(m.read_token(args.admin_token)) or not m.valid_id(args.device) or reg.enrolled(args.device):
                        raise ValueError("Enrollment rejected")
                    tok=m.new_token()
                    # Exclusive new token file; never overwrite credentials.
                    m.write_new(args.token_file,tok)
                    try: reg.enroll(args.device,tok)
                    except (sqlite3.Error,ValueError):
                        args.token_file.unlink()
                        raise
                    print("Device enrolled. Keep token file private.")
            finally: reg.close()
        else:
            if not m.valid_id(args.device) or not valid_uuid(args.player_id): raise ValueError("Identity")
            tok=m.read_token(args.token_file)
            m.target(args.receiver,"/v112/heartbeat",args.allow_loopback_http)
            failures=0
            while True:
                try:
                    sync=v.sync_once(args.receiver,tok,args.device,args.directory/"player-config.json",args.allow_loopback_http)
                except (OSError,ValueError,KeyError,TypeError,AttributeError,RecursionError):
                    sync="sync-rejected"
                report=snapshot(args.data_directory,args.device,args.player_id,time.time())
                status,result=m.send(args.receiver,"/v112/heartbeat",tok,report,args.allow_loopback_http)
                good=status==200 and isinstance(result,dict) and result.get("accepted") is True
                print(m.stamp(),"sync",sync,"heartbeat",status,flush=True)
                failures=0 if good and sync in ("staged-acknowledged","no-desired-retained") else failures+1
                if args.once: return 0 if failures==0 else 1
                time.sleep(30 if failures==0 else m.next_delay(failures))
    except KeyboardInterrupt: return 0
    except (OSError,ValueError,sqlite3.Error):
        print("Fleet command failed. Check paths, identity, credentials and port.",file=sys.stderr)
        return 1
    return 0

if __name__=="__main__":
    sys.exit(main())
