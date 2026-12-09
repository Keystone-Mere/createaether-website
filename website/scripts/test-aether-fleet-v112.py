import importlib.util
from pathlib import Path
import tempfile
import threading
import time
import unittest
import uuid
from http.server import HTTPServer
import urllib.request
import urllib.error
import json
import subprocess
import sys

spec=importlib.util.spec_from_file_location("fleet",Path(__file__).with_name("aether-fleet-v112.py"))
f=importlib.util.module_from_spec(spec)
spec.loader.exec_module(f)
v,m=f.v,f.m
NOW=time.time()
PLAYER=str(uuid.uuid4())
SESSION=str(uuid.uuid4())

def report(now=NOW,session=SESSION,confirmed=None,device="lab"):
    d=f.blank(device,PLAYER,now)
    d.update(sessionId=session,status="healthy",sampleAt=m.stamp(now-2),environment="ullswater",
             mode="schedule",profile="pi4",fps=60,p95Ms=16.8,confirmation=confirmed)
    return d

def event(e,now=NOW):
    return {"revision":e["revision"],"digest":e["digest"],"at":m.stamp(now-3)}

class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=Path(self.tmp.name)/"fleet.sqlite"
        self.r=f.Registry(self.db)
        self.admin=m.new_token();self.token=m.new_token();self.other=m.new_token()
        self.r.initialize(self.admin);self.r.enroll("lab",self.token);self.r.enroll("other",self.other)
        self.want=self.r.publish("lab",0,v.default_config())
        self.r.acknowledge("lab",1,self.want["digest"])
    def tearDown(self):
        self.r.close();self.tmp.cleanup()
    def state(self,now=NOW):
        return next(x for x in self.r.fleet(now) if x["deviceId"]=="lab")
    def test_never_seen_and_staged_not_confirmed(self):
        d=self.state()
        self.assertEqual((d["connection"],d["stagedRevision"],d["confirmedRevision"]),("never-seen",1,None))
    def test_confirm_exact_revision(self):
        self.assertEqual(self.r.ingest_live(report(confirmed=event(self.want)),self.token,NOW),200)
        d=self.state()
        self.assertEqual((d["connection"],d["confirmationState"],d["confirmedRevision"]),("online","confirmed-event",1))
        self.assertEqual(d["telemetry"]["fps"],60)
    def test_wrong_digest_and_other_token(self):
        c=event(self.want);c["digest"]="0"*64
        self.assertEqual(self.r.ingest_live(report(confirmed=c),self.other,NOW),401)
        self.assertEqual(self.r.ingest_live(report(confirmed=c),self.token,NOW),200)
        self.assertIsNone(self.state()["confirmedRevision"])
    def test_replay_does_not_refresh(self):
        d=report(confirmed=event(self.want))
        self.r.ingest_live(d,self.token,NOW)
        self.assertEqual(self.r.ingest_live(d,self.token,NOW+180),200)
        self.assertEqual(self.state(NOW+181)["connection"],"offline")
        self.assertIsNone(self.state(NOW+181)["telemetry"])
    def test_new_session_historical(self):
        self.r.ingest_live(report(confirmed=event(self.want)),self.token,NOW)
        self.r.ingest_live(report(NOW+20,str(uuid.uuid4())),self.token,NOW+20)
        self.assertEqual(self.state(NOW+20)["confirmationState"],"historical")
    def test_stale_metrics_hidden(self):
        self.r.ingest_live(report(confirmed=event(self.want)),self.token,NOW)
        self.assertIsNone(self.state(NOW+70)["telemetry"])
        self.assertEqual(self.state(NOW+70)["rendererState"],"telemetry-stale")
    def test_publish_and_rollback_revision(self):
        self.r.ingest_live(report(confirmed=event(self.want)),self.token,NOW)
        e=self.r.publish("lab",1,{**v.default_config(),"environment":"hilbre-island"})
        self.assertEqual(self.state()["confirmationState"],"historical")
        self.assertEqual(self.r.publish("lab",e["revision"],rollback=True)["revision"],3)
        with self.assertRaises(v.Conflict): self.r.publish("lab",1,v.default_config())
    def test_player_pin_and_rate(self):
        self.r.ingest_live(report(),self.token,NOW)
        d=report(NOW+20);d["playerId"]=str(uuid.uuid4())
        self.assertEqual(self.r.ingest_live(d,self.token,NOW+20),409)
        self.assertEqual(self.r.ingest_live(report(NOW+1),self.token,NOW+1),429)
    def test_invalid_report(self):
        d=report();d["fps"]=float("inf")
        with self.assertRaises(ValueError): self.r.ingest_live(d,self.token,NOW)
        d=report();d["sampleAt"]=m.stamp(NOW-100)
        with self.assertRaises(ValueError): self.r.ingest_live(d,self.token,NOW)
    def test_persistence(self):
        self.r.ingest_live(report(confirmed=event(self.want)),self.token,NOW)
        self.r.close();self.r=f.Registry(self.db)
        self.assertEqual(self.state()["confirmedRevision"],1)

class SourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)
    def tearDown(self): self.tmp.cleanup()
    def write(self,session=SESSION,kind="config-rendered",detail=None,now=NOW,file="telemetry.ndjson"):
        detail=detail or "lab revision 1 "+"a"*64
        row={"receivedAt":m.stamp(now),"browser":{"schemaVersion":1,"engineVersion":"1.11","playerId":PLAYER,"sessionId":session,
             "history":[{"timestamp":m.stamp(now-2),"health":"healthy","context":{"environment":"ullswater","mode":"schedule","profile":"pi4","paused":False,"hidden":False},"fps":60,"worstP95Ms":16.8}],
             "events":[{"timestamp":m.stamp(now-3),"kind":kind,"detail":detail}]},"host":None}
        with (self.path/file).open("a",encoding="utf-8") as stream: stream.write(json.dumps(row)+"\n")
    def test_fresh_and_confirmation(self):
        self.write()
        d=f.snapshot(self.path,"lab",PLAYER,NOW)
        self.assertEqual(d["fps"],60);self.assertEqual(d["confirmation"]["revision"],1)
        self.assertEqual(d["environment"],"ullswater")
    def test_old_session_not_confirmed(self):
        self.write(file="telemetry.ndjson.1",now=NOW-20)
        self.write(session=str(uuid.uuid4()),kind="config-applying")
        self.assertIsNone(f.snapshot(self.path,"lab",PLAYER,NOW)["confirmation"])
    def test_later_rollback_suppresses(self):
        self.write(now=NOW-15);self.write(kind="config-rollback")
        self.assertIsNone(f.snapshot(self.path,"lab",PLAYER,NOW)["confirmation"])
    def test_stale_and_missing(self):
        self.assertEqual(f.snapshot(self.path,"lab",PLAYER,NOW)["status"],"telemetry-missing")
        self.write(now=NOW-100)
        d=f.snapshot(self.path,"lab",PLAYER,NOW)
        self.assertEqual(d["status"],"telemetry-stale");self.assertIsNone(d["fps"])
    def test_partial_line_and_wrong_player(self):
        self.write()
        with (self.path/"telemetry.ndjson").open("ab") as stream: stream.write(b'{"broken":')
        self.assertEqual(f.snapshot(self.path,"lab",PLAYER,NOW)["fps"],60)
        self.assertEqual(f.snapshot(self.path,"lab",str(uuid.uuid4()),NOW)["status"],"telemetry-invalid")

class NetworkTests(unittest.TestCase):
    def test_real_http(self):
        with tempfile.TemporaryDirectory() as t:
            db=Path(t)/"fleet.sqlite";admin=m.new_token();device=m.new_token()
            ready=threading.Event();info={}
            def run():
                r=f.Registry(db)
                try:
                    r.initialize(admin);r.enroll("lab",device)
                    with HTTPServer(("127.0.0.1",0),f.Receiver) as server:
                        server.registry=r;info["server"]=server;ready.set();server.serve_forever()
                finally:r.close()
            th=threading.Thread(target=run,daemon=True);th.start()
            self.assertTrue(ready.wait(5));srv=info["server"];base=f"http://127.0.0.1:{srv.server_port}"
            try:
                with urllib.request.urlopen(base+"/",timeout=5) as res:
                    self.assertIn(b"Fleet management",res.read());self.assertIn("sha256-",res.headers["Content-Security-Policy"])
                self.assertEqual(m.send(base,"/v112/fleet",device,allow_http=True)[0],401)
                code,want=v.call(base,admin,"publish",{"deviceId":"lab","expectedRevision":0,"config":v.default_config()},True)
                self.assertEqual(code,200)
                local=Path(t)/"device";local.mkdir()
                staged=local/"player-config.json"
                v.write_local(staged,v.envelope("lab",0,v.default_config()))
                tok=Path(t)/"device.token";m.write_new(tok,device)
                now=time.time()
                row={"receivedAt":m.stamp(now),"browser":{"schemaVersion":1,"engineVersion":"1.11","playerId":PLAYER,"sessionId":SESSION,
                     "history":[{"timestamp":m.stamp(now-2),"health":"healthy","context":{"environment":"ullswater","mode":"schedule","profile":"pi4","paused":False,"hidden":False},"fps":60,"worstP95Ms":16.8}],
                     "events":[{"timestamp":m.stamp(now-3),"kind":"config-rendered","detail":"lab revision 1 "+want["digest"]}]},"host":None}
                (Path(t)/"telemetry.ndjson").write_text(json.dumps(row)+"\n",encoding="utf-8")
                result=subprocess.run([sys.executable,str(Path(f.__file__).resolve()),"agent","--receiver",base,"--device","lab","--player-id",PLAYER,"--token-file",str(tok),"--directory",str(local),"--data-directory",t,"--allow-loopback-http","--once"],capture_output=True,text=True,timeout=15)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                self.assertEqual(v.load_local(staged,"lab")["revision"],1)
                code,data=m.send(base,"/v112/fleet",admin,allow_http=True)
                self.assertEqual(code,200);self.assertEqual(data["devices"][0]["confirmedRevision"],1)
                req=urllib.request.Request(base+"/v112/fleet",headers={"Origin":"https://evil.example","Authorization":"Bearer "+admin})
                with self.assertRaises(urllib.error.HTTPError) as ctx: urllib.request.urlopen(req,timeout=5)
                self.assertEqual(ctx.exception.code,403);ctx.exception.close()
            finally:srv.shutdown();th.join(5)

if __name__=="__main__": unittest.main(verbosity=2)
