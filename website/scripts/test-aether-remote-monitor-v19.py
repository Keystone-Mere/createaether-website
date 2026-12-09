"""V1.9 desktop acceptance tests. All network traffic stays on loopback."""
import importlib.util
import json
import sqlite3
import contextlib
import tempfile
import threading
import time
import unittest
from pathlib import Path
from http.server import HTTPServer

spec = importlib.util.spec_from_file_location("v19", Path(__file__).with_name("aether-remote-monitor-v19.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
PLAYER = "5670207f-981f-4a60-9fea-06f0c1047c44"
NOW = 1800000000
DEVICE = "aether-lab-01"

def source(now, health="healthy", age=5):
    return {"receivedAt":m.stamp(now-age), "browser":{
        "schemaVersion":1, "engineVersion":"1.7", "playerId":PLAYER,
        "identityPersistent":True, "history":[{
            "timestamp":m.stamp(now-age-1), "health":health,
            "context":{"paused":False,"hidden":False,"environment":"ullswater"},
            "fps":60,"worstP95Ms":16.8}]},
        "host":{"timestamp":m.stamp(now-age), "temperatureC":38.4,
                "availableMemoryMiB":2900,"chromiumPssMiB":575,"throttled":"0x0"}}

class SourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
    def write(self, row, name="telemetry.ndjson", tail=""):
        (self.path/name).write_text(json.dumps(row)+"\n"+tail, encoding="utf-8")
    def sample(self):
        return m.snapshot(self.path, DEVICE, PLAYER, NOW)
    def test_healthy_summary_minimizes_data(self):
        self.write(source(NOW))
        d=self.sample()
        self.assertEqual(d["status"],"healthy")
        self.assertEqual(d["fps"],60)
        self.assertEqual(d["temperatureC"],38.4)
        self.assertEqual(set(d),m.FIELDS)
        self.assertNotIn(PLAYER,json.dumps(d))
        self.assertNotIn("ullswater",json.dumps(d))
        m.validate(d,NOW)
    def test_stale_not_healthy(self):
        self.write(source(NOW,age=90))
        d=self.sample()
        self.assertEqual(d["status"],"telemetry-stale")
        self.assertIsNone(d["fps"])
        m.validate(d,NOW)
    def test_absent_source(self):
        self.assertEqual(self.sample()["status"],"telemetry-missing")
    def test_wrong_identity(self):
        row=source(NOW)
        row["browser"]["playerId"]="wrong"
        self.write(row)
        self.assertEqual(self.sample()["status"],"telemetry-invalid")
    def test_rotated_and_partial(self):
        self.write(source(NOW,age=50),"telemetry.ndjson.1")
        self.write(source(NOW,health="degraded"),tail='{"partial"')
        self.assertEqual(self.sample()["status"],"degraded")
    def test_pause_hidden_override(self):
        for key in ("paused","hidden"):
            row=source(NOW)
            row["browser"]["history"][0]["context"][key]=True
            self.write(row)
            self.assertEqual(self.sample()["status"],key)
    def test_future_timestamp(self):
        self.write(source(NOW,age=-20))
        self.assertEqual(self.sample()["status"],"telemetry-invalid")
    def test_host_metrics_stale_independent(self):
        row=source(NOW)
        row["host"]["timestamp"]=m.stamp(NOW-100)
        self.write(row)
        self.assertEqual(self.sample()["status"],"healthy")
        self.assertIsNone(self.sample()["temperatureC"])

class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)
        self.db=self.path/"monitor.sqlite"
        self.r=m.Registry(self.db)
        self.addCleanup(self.r.close)
        self.admin=m.new_token()
        self.dev=m.new_token()
        self.other=m.new_token()
        self.r.initialize(self.admin)
        self.r.enroll(DEVICE,self.dev)
        self.r.enroll("other",self.other)
    def data(self, t=NOW):
        return m.snapshot(self.path,DEVICE,PLAYER,t)
    def test_hash_only_and_credential_isolation(self):
        self.assertTrue(self.r.authenticate(self.admin))
        self.assertFalse(self.r.authenticate(self.dev))
        self.assertFalse(self.r.authenticate(self.admin,DEVICE))
        self.assertFalse(self.r.authenticate(self.other,DEVICE))
        self.assertNotIn(self.dev.encode(),self.db.read_bytes())
        self.assertNotIn(self.admin.encode(),self.db.read_bytes())
    def test_ingest_requires_matching_device(self):
        self.assertEqual(self.r.ingest(self.data(),self.other,NOW),401)
        self.assertEqual(self.r.ingest(self.data(),self.dev,NOW),200)
    def test_replay_does_not_refresh(self):
        d=self.data()
        self.assertEqual(self.r.ingest(d,self.dev,NOW),200)
        self.assertEqual(self.r.ingest(d,self.dev,NOW+20),200)
        self.assertEqual(self.r.list(NOW+181)[0]["connection"],"offline")
        self.assertEqual(self.r.ingest(self.data(NOW-1),self.dev,NOW+20),409)
    def test_bounded_latest_record_persistence(self):
        for k in range(10):
            t=NOW+60*k
            self.assertEqual(self.r.ingest(self.data(t),self.dev,t),200)
        with contextlib.closing(sqlite3.connect(self.db)) as c:
            self.assertEqual(c.execute("SELECT count(*) FROM devices").fetchone()[0],2)
        reopened=m.Registry(self.db)
        try:
            self.assertEqual(reopened.list(NOW+540)[0]["lastSeen"],m.stamp(NOW+540))
            self.assertEqual(reopened.list(NOW+540)[1]["connection"],"never-seen")
        finally:
            reopened.close()
    def test_old_health_not_displayed_as_current(self):
        (self.path/"telemetry.ndjson").write_text(json.dumps(source(NOW))+"\n", encoding="utf-8")
        self.r.ingest(self.data(),self.dev,NOW)
        self.assertEqual(self.r.list(NOW+10)[0]["rendererState"],"healthy")
        self.assertEqual(self.r.list(NOW+70)[0]["rendererState"],"telemetry-stale")
        self.assertEqual(self.r.list(NOW+180)[0]["rendererState"],"unknown")
    def test_rate_limit(self):
        self.r.ingest(self.data(),self.dev,NOW)
        self.assertEqual(self.r.ingest(self.data(NOW+1),self.dev,NOW+1),429)
    def test_schema_clock_and_metrics(self):
        for edits in ({"unknown":"secret"},{"sentAt":m.stamp(NOW+31)},
                      {"sentAt":m.stamp(NOW-301)},{"fps":float("nan")},
                      {"schemaVersion":True},{"status":"healthy","sampleAgeSeconds":61}):
            d=self.data()
            d.update(edits)
            with self.assertRaises(ValueError):
                m.validate(d,NOW)
    def test_duplicate_enrollment_rejected(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.r.enroll(DEVICE,m.new_token())

class NetworkTests(unittest.TestCase):
    def test_https_required_and_loopback_only(self):
        for url in ("http://example.com","http://localhost","https://name:pass@example.com","https://example.com/path","https://example.com?secret=x"):
            with self.assertRaises(ValueError):
                m.target(url,"/v19/heartbeat",True)
        self.assertEqual(m.target("https://example.com","/v19/heartbeat"),"https://example.com/v19/heartbeat")
        with self.assertRaises(ValueError):
            m.target("http://127.0.0.1:8094","/v19/heartbeat")
    def test_offline_backoff_bounded(self):
        self.assertEqual([m.next_delay(i) for i in range(6)],[60,120,240,300,300,300])
    def test_no_redirect(self):
        self.assertIsNone(m.NoRedirect().redirect_request(None,None,302,None,None,"https://example.com"))
    def test_duplicate_json_rejected(self):
        with self.assertRaises(ValueError):
            m.json_load('{"a":1,"a":2}')
    def test_real_loopback_ingest_and_admin_read(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)
            admin,dev=m.new_token(),m.new_token()
            r=m.Registry(path/"monitor.sqlite")
            r.initialize(admin)
            r.enroll(DEVICE,dev)
            r.close()
            with HTTPServer(("127.0.0.1",0),m.Receiver) as s:
                ready=threading.Event()
                def serve():
                    s.registry=m.Registry(path/"monitor.sqlite")
                    ready.set()
                    try:
                        s.serve_forever(poll_interval=0.05)
                    finally:
                        s.registry.close()
                thread=threading.Thread(target=serve,daemon=True)
                thread.start()
                try:
                    self.assertTrue(ready.wait(5))
                    base=f"http://127.0.0.1:{s.server_port}"
                    payload=m.snapshot(path,DEVICE,PLAYER,time.time())
                    status,_=m.send(base,"/v19/heartbeat",admin,payload,True)
                    self.assertEqual(status,401)
                    status,body=m.send(base,"/v19/heartbeat",dev,payload,True)
                    self.assertEqual((status,body),(200,{"accepted":True}))
                    self.assertEqual(m.send(base,"/v19/devices",dev,allow_http=True)[0],401)
                    status,body=m.send(base,"/v19/devices",admin,allow_http=True)
                    self.assertEqual(status,200)
                    self.assertEqual(body["devices"][0]["connection"],"online")
                    self.assertEqual(body["devices"][0]["telemetry"]["status"],"telemetry-missing")
                finally:
                    s.shutdown()
                    thread.join(5)
            status,_=m.send(base,"/v19/devices",admin,allow_http=True)
            self.assertEqual(status,0)
    def test_no_real_control_endpoint(self):
        self.assertFalse(hasattr(m.Receiver,"do_PUT"))
        self.assertFalse(hasattr(m.Receiver,"do_DELETE"))

if __name__=="__main__":
    unittest.main(verbosity=2)
