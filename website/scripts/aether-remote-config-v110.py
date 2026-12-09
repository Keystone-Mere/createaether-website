#!/usr/bin/env python3
"""V1.10 local laboratory: revisioned desired configuration and device staging."""
import argparse
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
import sqlite3
import sys
import tempfile
import time
from http.server import HTTPServer
from pathlib import Path

spec = importlib.util.spec_from_file_location("monitor_v19", Path(__file__).with_name("aether-remote-monitor-v19.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
ENVIRONMENTS = {"ullswater", "hilbre-island", "thors-stone"}
PROFILES = {"pi4", "economy", "standard"}
MODES = {"manual", "cycle", "schedule"}
LIGHTING = {"neutral", "bright", "overcast", "dusk", "night"}
SCHEDULE = ("morning", "afternoon", "evening", "night")
MAX_REV = 2**31-1

def keys(value, expected):
    if not isinstance(value, dict) or set(value) != set(expected):
        raise ValueError("Unexpected configuration keys")

def enum(v, allowed):
    if not isinstance(v, str) or v not in allowed:
        raise ValueError("Unknown configuration value")

def revision(n, low=0):
    if type(n) is not int or not low <= n <= MAX_REV:
        raise ValueError("Invalid revision")
    return n

def validate_config(c):
    keys(c, ("schemaVersion","environment","profile","mode","state","schedule"))
    if type(c["schemaVersion"]) is not int or c["schemaVersion"] != 1:
        raise ValueError("Unsupported configuration")
    enum(c["environment"], ENVIRONMENTS)
    enum(c["profile"], PROFILES)
    enum(c["mode"], MODES)
    s = c["state"]
    keys(s, ("mist","rain","wind","lighting"))
    enum(s["lighting"], LIGHTING)
    for k, low in (("mist",0),("rain",0),("wind",-1)):
        if not m.number(s[k],low,1):
            raise ValueError("Invalid effect intensity")
    times = c["schedule"]
    keys(times,SCHEDULE)
    values = [times[k] for k in SCHEDULE]
    if any(type(v) is not int or not 0 <= v <= 1439 for v in values) or any(a >= b for a,b in zip(values,values[1:])):
        raise ValueError("Schedule must be strictly ascending minutes")
    return c

def canonical(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False)

def checksum(config):
    return hashlib.sha256(canonical(config).encode("utf-8")).hexdigest()

def default_config():
    return {"schemaVersion":1,"environment":"ullswater","profile":"pi4","mode":"schedule",
            "state":{"mist":0.35,"rain":0,"wind":0.2,"lighting":"neutral"},
            "schedule":{"morning":360,"afternoon":720,"evening":1080,"night":1320}}

def envelope(device, rev, config):
    if not m.valid_id(device):
        raise ValueError("Invalid device")
    revision(rev)
    validate_config(config)
    return {"deviceId":device,"revision":rev,"digest":checksum(config),"config":config}

def validate_envelope(e, device, minimum=0):
    keys(e,("deviceId","revision","digest","config"))
    if e["deviceId"] != device:
        raise ValueError("Wrong device")
    revision(e["revision"],minimum)
    validate_config(e["config"])
    if e["digest"] != checksum(e["config"]):
        raise ValueError("Digest mismatch")
    return e

class Conflict(ValueError):
    pass

class Registry(m.Registry):
    def __init__(self, db):
        super().__init__(db)
        self.db.execute("""
        CREATE TABLE IF NOT EXISTS config_v110 (
          device TEXT PRIMARY KEY, rev INTEGER NOT NULL, config TEXT NOT NULL,
          previous TEXT, staged_rev INTEGER, staged_digest TEXT, staged_at REAL)
        """)
        self.db.commit()
    def enrolled(self, device):
        return m.valid_id(device) and self.db.execute("SELECT 1 FROM devices WHERE id=?",(device,)).fetchone() is not None
    def desired(self, device):
        row = self.db.execute("SELECT rev,config FROM config_v110 WHERE device=?",(device,)).fetchone()
        return envelope(device,row[0],m.json_load(row[1])) if row else None
    def publish(self, device, expected, config=None, rollback=False):
        if not self.enrolled(device):
            raise ValueError("Unknown device")
        revision(expected)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute("SELECT rev,config,previous FROM config_v110 WHERE device=?",(device,)).fetchone()
            current = row[0] if row else 0
            if expected != current:
                raise Conflict("Configuration revision changed")
            if rollback:
                if not row or row[2] is None:
                    raise Conflict("No previous configuration")
                config = m.json_load(row[2])
            out = envelope(device,current+1,config)
            old = row[1] if row else canonical(default_config())
            self.db.execute("""INSERT INTO config_v110(device,rev,config,previous) VALUES(?,?,?,?)
                ON CONFLICT(device) DO UPDATE SET rev=excluded.rev,config=excluded.config,previous=excluded.previous""",
                (device,out["revision"],canonical(config),old))
        return out
    def acknowledge(self, device, rev, digest):
        revision(rev,1)
        if not isinstance(digest,str):
            raise ValueError("Invalid digest")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            want = self.desired(device)
            if not want or want["revision"] != rev or want["digest"] != digest:
                raise Conflict("Acknowledgement does not match desired configuration")
            row = self.db.execute("SELECT staged_rev,staged_digest FROM config_v110 WHERE device=?",(device,)).fetchone()
            if row != (rev,digest):
                self.db.execute("UPDATE config_v110 SET staged_rev=?,staged_digest=?,staged_at=? WHERE device=?",
                                (rev,digest,time.time(),device))
        return {"staged":True,"revision":rev}
    def status(self, device):
        if not self.enrolled(device):
            raise ValueError("Unknown device")
        row = self.db.execute("SELECT rev,staged_rev,staged_at FROM config_v110 WHERE device=?",(device,)).fetchone()
        return {"deviceId":device,"desiredRevision":row[0] if row else 0,
                "stagedRevision":row[1] if row else None,
                "stagedAt":m.stamp(row[2]) if row and row[2] is not None else None,
                "state":"staged" if row and row[0]==row[1] else ("pending" if row else "unconfigured"),
                "rendererApplied":"not-verified"}

class Receiver(m.Receiver):
    server_version = "AetherConfig/1.10"
    def body(self):
        lengths = self.headers.get_all("Content-Length") or []
        if self.headers.get("Transfer-Encoding") or self.headers.get_content_type() != "application/json" or len(lengths)!=1:
            raise ValueError("Invalid body")
        size=int(lengths[0])
        if not 0<size<=m.MAX_BODY:
            raise ValueError("Size")
        raw=self.rfile.read(size)
        if len(raw)!=size:
            raise ValueError("Incomplete body")
        return m.json_load(raw)
    def do_POST(self):
        if self.path == "/v19/heartbeat":
            return super().do_POST()
        if self.path not in ("/v110/publish","/v110/rollback","/v110/poll","/v110/ack","/v110/status"):
            return self.reply(404,{"error":"not-found"})
        r=self.server.registry
        try:
            body=self.body()
            device=body.get("deviceId")
            if not m.valid_id(device):
                raise ValueError("Device")
            admin=self.path in ("/v110/publish","/v110/rollback","/v110/status")
            if not r.authenticate(self.token(),None if admin else device):
                return self.reply(401,{"error":"unauthorized"})
            if self.path=="/v110/publish":
                keys(body,("deviceId","expectedRevision","config"))
                out=r.publish(device,body["expectedRevision"],body["config"])
            elif self.path=="/v110/rollback":
                keys(body,("deviceId","expectedRevision"))
                out=r.publish(device,body["expectedRevision"],rollback=True)
            elif self.path=="/v110/poll":
                keys(body,("deviceId",))
                out={"desired":r.desired(device)}
            elif self.path=="/v110/ack":
                keys(body,("deviceId","revision","digest"))
                out=r.acknowledge(device,body["revision"],body["digest"])
            else:
                keys(body,("deviceId",))
                out=r.status(device)
            self.reply(200,out)
        except Conflict:
            self.reply(409,{"error":"revision-conflict"})
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError):
            self.reply(400,{"error":"invalid-request"})
        except sqlite3.Error:
            self.reply(503,{"error":"storage-unavailable"})

def load_local(path,device):
    with path.open("rb") as f:
        raw=f.read(m.MAX_BODY+1)
    if len(raw)>m.MAX_BODY:
        raise ValueError("Local file too large")
    config=m.json_load(raw)
    meta=config.pop("_aetherRemote")
    keys(meta,("deviceId","revision","digest"))
    return validate_envelope({**meta,"config":config},device)

def write_local(path, e):
    data={**e["config"],"_aetherRemote":{k:e[k] for k in ("deviceId","revision","digest")}}
    # Atomic replacement in the same directory; metadata and config commit together.
    fd,tmp=tempfile.mkstemp(prefix=".config-",suffix=".tmp",dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            f.write(canonical(data)+"\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp,path)
        if os.name=="posix":
            d=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
            try: os.fsync(d)
            finally: os.close(d)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

@contextmanager
def stage_lock(path):
    # Advisory lock is released by the OS if the process dies.
    with path.with_name(".config.lock").open("a+b") as f:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            try: yield
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
        else:
            import fcntl
            fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            try: yield
            finally: fcntl.flock(f.fileno(),fcntl.LOCK_UN)

def stage(path,device,want):
    with stage_lock(path):
        return stage_locked(path,device,want)

def stage_locked(path,device,want):
    current=load_local(path,device)
    validate_envelope(want,device,1)
    if want["revision"]<current["revision"]:
        raise Conflict("Refusing older revision")
    if want["revision"]==current["revision"]:
        if current["digest"]!=want["digest"]:
            raise Conflict("Same revision with different content")
        return False
    write_local(path,want)
    if load_local(path,device)!=want:
        raise ValueError("Local verification failed")
    return True

def call(base,token,route,data,loopback):
    return m.send(base,"/v110/"+route,token,data,loopback)

def sync_once(base,token,device,path,loopback):
    load_local(path,device)
    code,result=call(base,token,"poll",{"deviceId":device},loopback)
    if code!=200 or not isinstance(result,dict):
        return "offline-retained"
    keys(result,("desired",))
    want=result["desired"]
    if want is None:
        return "no-desired-retained"
    stage(path,device,want)
    code,ack=call(base,token,"ack",{"deviceId":device,"revision":want["revision"],"digest":want["digest"]},loopback)
    return "staged-acknowledged" if code==200 and isinstance(ack,dict) and ack.get("staged") is True and ack.get("revision")==want["revision"] else "staged-ack-pending"

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="cmd",required=True)
    init=sub.add_parser("init-device")
    init.add_argument("--directory",type=Path,required=True)
    init.add_argument("--device",required=True)
    srv=sub.add_parser("serve")
    srv.add_argument("--database",type=Path,required=True)
    srv.add_argument("--port",type=int,default=8095)
    for name in ("publish","rollback","status","sync"):
        q=sub.add_parser(name)
        q.add_argument("--receiver",required=True)
        q.add_argument("--token-file",type=Path,required=True)
        q.add_argument("--device",required=True)
        q.add_argument("--allow-loopback-http",action="store_true")
        if name in ("publish","rollback"):
            q.add_argument("--expected",type=int,required=True)
        if name=="publish":
            q.add_argument("--config",type=Path,required=True)
        if name=="sync":
            q.add_argument("--directory",type=Path,required=True)
            q.add_argument("--once",action="store_true")
    a=p.parse_args()
    os.umask(0o077)
    try:
        if a.cmd=="init-device":
            e=envelope(a.device,0,default_config())
            a.directory.mkdir(mode=0o700,parents=True,exist_ok=False)
            write_local(a.directory/"player-config.json",e)
            print("Initialized isolated device configuration directory.")
        elif a.cmd=="serve":
            if not a.database.is_file():
                raise ValueError("Initialize V1.9 database first")
            r=Registry(a.database)
            try:
                with HTTPServer(("127.0.0.1",a.port),Receiver) as server:
                    server.registry=r
                    print(f"Configuration lab on http://127.0.0.1:{server.server_port}",flush=True)
                    server.serve_forever()
            finally:
                r.close()
        else:
            if not m.valid_id(a.device):
                raise ValueError("Invalid device")
            token=m.read_token(a.token_file)
            m.target(a.receiver,"/v110/status",a.allow_loopback_http)
            if a.cmd=="sync":
                path=a.directory/"player-config.json"
                failures=0
                while True:
                    try:
                        outcome=sync_once(a.receiver,token,a.device,path,a.allow_loopback_http)
                    except (OSError,ValueError,KeyError,TypeError,AttributeError,RecursionError):
                        outcome="sync-rejected-check-local-state"
                    print(outcome,flush=True)
                    good=outcome in ("staged-acknowledged","no-desired-retained")
                    if a.once:
                        return 0 if good else 1
                    failures=0 if good else failures+1
                    time.sleep(m.next_delay(failures))
            else:
                d={"deviceId":a.device}
                if a.cmd in ("publish","rollback"):
                    d["expectedRevision"]=revision(a.expected)
                if a.cmd=="publish":
                    with a.config.open("rb") as f:
                        raw=f.read(m.MAX_BODY+1)
                    if len(raw)>m.MAX_BODY:
                        raise ValueError("Configuration too large")
                    d["config"]=validate_config(m.json_load(raw))
                code,result=call(a.receiver,token,a.cmd,d,a.allow_loopback_http)
                if code!=200:
                    print(f"Request rejected (HTTP {code})",file=sys.stderr)
                    return 1
                print(json.dumps(result,indent=2))
    except KeyboardInterrupt:
        return 0
    except (OSError,ValueError,KeyError,TypeError,AttributeError,sqlite3.Error):
        print("Configuration operation failed; check paths, credentials, revision and schema.",file=sys.stderr)
        return 1
    return 0

if __name__=="__main__":
    sys.exit(main())
