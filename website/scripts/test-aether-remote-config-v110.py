"""Cross-platform V1.10 acceptance: temporary databases and loopback only."""
import copy
import importlib.util
import json
import tempfile
import threading
import urllib.request
from functools import partial
import unittest
from http.server import HTTPServer
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location("v110",Path(__file__).with_name("aether-remote-config-v110.py"))
v=importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)
m=v.m
DEVICE="desktop-lab"

def config(mist=.35):
    c=v.default_config()
    c["state"]["mist"]=mist
    return c

class SchemaTests(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(v.validate_config(config()),config())
    def test_known_environments(self):
        for env in v.ENVIRONMENTS:
            c=config()
            c["environment"]=env
            v.validate_config(c)
    def test_reject_extra_and_unknown_fields(self):
        for k,x in (("url","https://example.com"),("environment","custom"),("profile","ultra"),("schemaVersion",True),("mode","shell")):
            c=config()
            c[k]=x
            with self.assertRaises(ValueError): v.validate_config(c)
    def test_intensity_bounds(self):
        for k,x in (("mist",1.1),("rain",-1),("wind",-1.1),("mist",True),("rain",float("nan")),("lighting","unknown")):
            c=config()
            c["state"][k]=x
            with self.assertRaises(ValueError): v.validate_config(c)
    def test_schedule_order_and_types(self):
        for x in (360,100,1440,720.5,True):
            c=config()
            c["schedule"]["afternoon"]=x
            with self.assertRaises(ValueError): v.validate_config(c)
    def test_digest_tamper_and_device(self):
        e=v.envelope(DEVICE,1,config())
        with self.assertRaises(ValueError): v.validate_envelope(e,"other")
        e["config"]["state"]["mist"]=.7
        with self.assertRaises(ValueError): v.validate_envelope(e,DEVICE)
    def test_revision_bounds(self):
        for n in (-1,True,1.5,2**31):
            with self.assertRaises(ValueError): v.envelope(DEVICE,n,config())

class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/"monitor.sqlite"
        self.r=v.Registry(self.db)
        self.addCleanup(self.r.close)
        self.r.initialize(m.new_token())
        self.r.enroll(DEVICE,m.new_token())
        self.r.enroll("other",m.new_token())
    def test_publish_version_and_conflict(self):
        self.assertEqual(self.r.publish(DEVICE,0,config())["revision"],1)
        with self.assertRaises(v.Conflict): self.r.publish(DEVICE,0,config(.8))
        self.assertEqual(self.r.desired(DEVICE)["config"],config())
    def test_invalid_does_not_change_revision(self):
        self.r.publish(DEVICE,0,config())
        with self.assertRaises(ValueError): self.r.publish(DEVICE,1,config(8))
        self.assertEqual(self.r.desired(DEVICE)["revision"],1)
    def test_rollback_new_revision(self):
        self.r.publish(DEVICE,0,config(.4))
        self.r.publish(DEVICE,1,config(.8))
        out=self.r.publish(DEVICE,2,rollback=True)
        self.assertEqual(out["revision"],3)
        self.assertEqual(out["config"],config(.4))
    def test_ack_only_exact_desired(self):
        a=self.r.publish(DEVICE,0,config())
        self.assertEqual(self.r.status(DEVICE)["state"],"pending")
        with self.assertRaises(v.Conflict): self.r.acknowledge(DEVICE,1,"wrong")
        self.r.acknowledge(DEVICE,1,a["digest"])
        before=self.r.status(DEVICE)
        self.r.acknowledge(DEVICE,1,a["digest"])
        self.assertEqual(self.r.status(DEVICE),before)
        self.assertEqual(before["rendererApplied"],"not-verified")
        self.r.publish(DEVICE,1,config(.7))
        self.assertEqual(self.r.status(DEVICE)["state"],"pending")
        with self.assertRaises(v.Conflict): self.r.acknowledge(DEVICE,1,a["digest"])
    def test_device_isolation_and_reopen(self):
        self.r.publish(DEVICE,0,config(.5))
        self.assertIsNone(self.r.desired("other"))
        r=v.Registry(self.db)
        try: self.assertEqual(r.desired(DEVICE)["revision"],1)
        finally: r.close()
    def test_unknown_device_and_missing_rollback(self):
        with self.assertRaises(ValueError): self.r.publish("unknown",0,config())
        with self.assertRaises(v.Conflict): self.r.publish(DEVICE,0,rollback=True)

class LocalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"player-config.json"
        v.write_local(self.path,v.envelope(DEVICE,0,config()))
    def test_plain_v17_config_and_metadata(self):
        e=v.envelope(DEVICE,1,config(.8))
        self.assertTrue(v.stage(self.path,DEVICE,e))
        plain=json.loads(self.path.read_text())
        plain.pop("_aetherRemote")
        self.assertEqual(plain,config(.8))
        self.assertEqual(v.load_local(self.path,DEVICE),e)
    def test_duplicate_and_older_revision(self):
        e=v.envelope(DEVICE,2,config(.8))
        v.stage(self.path,DEVICE,e)
        self.assertFalse(v.stage(self.path,DEVICE,e))
        with self.assertRaises(v.Conflict): v.stage(self.path,DEVICE,v.envelope(DEVICE,1,config()))
        with self.assertRaises(v.Conflict): v.stage(self.path,DEVICE,v.envelope(DEVICE,2,config()))
        self.assertEqual(v.load_local(self.path,DEVICE),e)
    def test_failed_write_retains_old(self):
        before=self.path.read_bytes()
        with patch.object(v.os,"replace",side_effect=OSError("simulated disk failure")):
            with self.assertRaises(OSError): v.stage(self.path,DEVICE,v.envelope(DEVICE,1,config(.8)))
        self.assertEqual(self.path.read_bytes(),before)
        self.assertFalse(list(self.path.parent.glob(".config-*.tmp")))
    def test_corrupt_local_refuses_update(self):
        self.path.write_text("broken")
        with self.assertRaises(ValueError): v.stage(self.path,DEVICE,v.envelope(DEVICE,1,config()))
        self.assertEqual(self.path.read_text(),"broken")
    def test_offline_preserves_file(self):
        before=self.path.read_bytes()
        with patch.object(v,"call",return_value=(0,None)):
            self.assertEqual(v.sync_once("unused","token",DEVICE,self.path,True),"offline-retained")
        self.assertEqual(self.path.read_bytes(),before)
    def test_invalid_payload_no_ack(self):
        before=self.path.read_bytes()
        e=v.envelope(DEVICE,1,config())
        e["digest"]="bad"
        with patch.object(v,"call",return_value=(200,{"desired":e})) as call:
            with self.assertRaises(ValueError): v.sync_once("unused","token",DEVICE,self.path,True)
            self.assertEqual(call.call_count,1)
        self.assertEqual(self.path.read_bytes(),before)
    def test_ack_retry_idempotent(self):
        e=v.envelope(DEVICE,1,config(.7))
        with patch.object(v,"call",side_effect=[(200,{"desired":e}),(0,None)]):
            self.assertEqual(v.sync_once("unused","token",DEVICE,self.path,True),"staged-ack-pending")
        before=self.path.read_bytes()
        with patch.object(v,"call",side_effect=[(200,{"desired":e}),(200,{"staged":True,"revision":1})]):
            self.assertEqual(v.sync_once("unused","token",DEVICE,self.path,True),"staged-acknowledged")
        self.assertEqual(self.path.read_bytes(),before)

class NetworkTests(unittest.TestCase):
    def test_unchanged_v17_server_reads_staged_config(self):
        spec=importlib.util.spec_from_file_location("player_v17",Path(__file__).with_name("aether-player-server-v17.py"))
        player=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(player)
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)
            root=path/"dist"
            root.mkdir()
            local=path/"player-config.json"
            e=v.envelope(DEVICE,1,config(.67))
            v.write_local(local,e)
            with HTTPServer(("127.0.0.1",0),partial(player.Handler,directory=str(root))) as srv:
                srv.config_path=local
                th=threading.Thread(target=lambda:srv.serve_forever(poll_interval=.05),daemon=True)
                th.start()
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{srv.server_port}/__aether/config",timeout=5) as response:
                        body=json.loads(response.read())
                    self.assertEqual(body.pop("_aetherRemote")["revision"],1)
                    self.assertEqual(body,e["config"])
                finally:
                    srv.shutdown()
                    th.join(5)
    def test_end_to_end_authorized_publish_poll_ack_rollback(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)
            db=path/"monitor.sqlite"
            local=path/"player-config.json"
            v.write_local(local,v.envelope(DEVICE,0,config()))
            admin,device,other=m.new_token(),m.new_token(),m.new_token()
            r=v.Registry(db)
            r.initialize(admin)
            r.enroll(DEVICE,device)
            r.enroll("other",other)
            r.close()
            with HTTPServer(("127.0.0.1",0),v.Receiver) as server:
                ready=threading.Event()
                def serve():
                    server.registry=v.Registry(db)
                    ready.set()
                    try: server.serve_forever(poll_interval=.05)
                    finally: server.registry.close()
                th=threading.Thread(target=serve,daemon=True)
                th.start()
                try:
                    self.assertTrue(ready.wait(5))
                    base=f"http://127.0.0.1:{server.server_port}"
                    def call(token,route,**kw):
                        return v.call(base,token,route,{"deviceId":DEVICE,**kw},True)
                    self.assertEqual(call(device,"publish",expectedRevision=0,config=config(.7))[0],401)
                    self.assertEqual(call(other,"poll")[0],401)
                    self.assertEqual(call(admin,"poll")[0],401)
                    self.assertEqual(call(admin,"publish",expectedRevision=0,config=config(.7))[0],200)
                    self.assertEqual(v.sync_once(base,device,DEVICE,local,True),"staged-acknowledged")
                    self.assertEqual(call(admin,"status")[1]["stagedRevision"],1)
                    self.assertEqual(call(admin,"rollback",expectedRevision=1)[0],200)
                    self.assertEqual(v.sync_once(base,device,DEVICE,local,True),"staged-acknowledged")
                    self.assertEqual(v.load_local(local,DEVICE)["config"],config())
                    self.assertEqual(call(admin,"status")[1]["rendererApplied"],"not-verified")
                    self.assertEqual(m.send(base,"/v19/devices",admin,allow_http=True)[0],200)
                finally:
                    server.shutdown()
                    th.join(5)
            self.assertEqual(v.sync_once(base,device,DEVICE,local,True),"offline-retained")
if __name__=="__main__":
    unittest.main(verbosity=2)
