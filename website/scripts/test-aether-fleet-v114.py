import importlib.util
import json
import tempfile
import threading
import time
import unittest
import urllib.request
import urllib.error
from pathlib import Path
from http.server import HTTPServer

spec=importlib.util.spec_from_file_location("fleet_v114",Path(__file__).with_name("aether-fleet-v114.py"))
g=importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
v,m=g.v,g.m

def populate(r,t):
    r.initialize(t["admin"])
    for name in ("one","two","unbound"):
        r.enroll(name,t[name])
    for tenant,device in (("hotel","one"),("spa","two")):
        r.create_tenant(tenant)
        r.bind(device,tenant)
    for key,tenant,role in (("hotel-view","hotel","viewer"),("hotel-op","hotel","operator"),("spa-op","spa","operator")):
        r.issue(key,tenant,role,t[key])

def tokens():
    return {s:m.new_token() for s in ("admin","one","two","unbound","hotel-view","hotel-op","spa-op")}

def publish(name="one",rev=0):
    return {"deviceId":name,"expectedRevision":rev,"config":{**v.default_config(),"environment":"hilbre-island"}}

class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"db.sqlite"
        self.r=g.Registry(self.path)
        self.t=tokens()
        populate(self.r,self.t)
    def tearDown(self):
        self.r.close()
        self.tmp.cleanup()
    def test_explicit_ownership_not_labels(self):
        self.r.assign({"deviceId":"one","expectedRevision":0,"customer":"Same","site":"Same","displayName":"One"})
        self.r.assign({"deviceId":"two","expectedRevision":0,"customer":"Same","site":"Same","displayName":"Two"})
        for k,want in (("hotel-view",["one"]),("hotel-op",["one"]),("spa-op",["two"]),("admin",["one","two","unbound"])):
            data=self.r.scoped_fleet(self.t[k],time.time())
            self.assertEqual([d["deviceId"] for d in data["devices"]],want)
    def test_no_rebind_or_unknown(self):
        for device,tenant in (("one","spa"),("nope","hotel"),("unbound","nope")):
            with self.assertRaises(Exception) as error:
                self.r.bind(device,tenant)
            self.assertIsInstance(error.exception,g.sqlite3.IntegrityError)
        self.assertEqual(self.r.owner("one"),"hotel")
        self.assertIsNone(self.r.owner("unbound"))
    def test_revoke_persistence_and_hash(self):
        token=self.t["hotel-op"]
        self.assertNotIn(token,str(self.r.db.execute("SELECT * FROM credentials_v114").fetchall()))
        self.r.revoke("hotel-op")
        self.r.close()
        self.r=g.Registry(self.path)
        with self.assertRaises(g.Denied):
            self.r.scoped_fleet(token,time.time())
        self.assertEqual(self.r.owner("one"),"hotel")
        self.assertEqual(self.r.principal(self.t["hotel-view"])["role"],"viewer")
    def test_token_collision_rejected(self):
        for key in ("admin","one","hotel-op"):
            with self.assertRaises((ValueError,g.sqlite3.IntegrityError)):
                self.r.issue("duplicate","hotel","viewer",self.t[key])
    def test_upgrade_legacy_unassigned(self):
        self.r.close()
        old=g.g.Registry(self.path)
        old.enroll("legacy",m.new_token())
        old.publish("legacy",0,v.default_config())
        old.assign({"deviceId":"legacy","expectedRevision":0,"customer":"hotel","site":"Liverpool","displayName":"Legacy"})
        old.close()
        self.r=g.Registry(self.path)
        self.assertIsNone(self.r.owner("legacy"))
        self.assertEqual(self.r.status("legacy")["desiredRevision"],1)
        self.assertNotIn("legacy",[d["deviceId"] for d in self.r.scoped_fleet(self.t["hotel-op"],time.time())["devices"]])
        self.assertIn("legacy",[d["deviceId"] for d in self.r.scoped_fleet(self.t["admin"],time.time())["devices"]])
    def test_fleet_status_parity(self):
        for name in ("one","two"):
            self.r.publish(name,0,v.default_config())
        now=time.time()
        old={d["deviceId"]:d for d in self.r.fleet(now)}
        new=self.r.scoped_fleet(self.t["admin"],now)["devices"]
        for d in new:
            d.pop("tenantId")
            self.assertEqual(d,old[d["deviceId"]])

class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"db.sqlite"
        self.t=tokens()
        ready=threading.Event()
        def run():
            r=g.Registry(self.path)
            try:
                populate(r,self.t)
                with HTTPServer(("127.0.0.1",0),g.Receiver) as server:
                    server.registry=r
                    self.server=server
                    ready.set()
                    server.serve_forever(poll_interval=.02)
            finally:r.close()
        self.thread=threading.Thread(target=run,daemon=True)
        self.thread.start()
        self.assertTrue(ready.wait(5))
        self.base=f"http://127.0.0.1:{self.server.server_port}"
    def tearDown(self):
        self.server.shutdown()
        self.thread.join(5)
        self.tmp.cleanup()
    def call(self,route,key="admin",body=None,origin="local",headers=None):
        h={"Authorization":"Bearer "+self.t.get(key,key),"Content-Type":"application/json"}
        if origin is not None:h["Origin"]=self.base if origin=="local" else origin
        if headers:h.update(headers)
        req=urllib.request.Request(self.base+route,data=json.dumps(body).encode() if body is not None else None,headers=h)
        try:
            with urllib.request.urlopen(req,timeout=5) as res:return res.status,json.load(res)
        except urllib.error.HTTPError as e:
            return e.code,json.load(e)
    def assert_status(self,code,*args,**kwargs):
        actual,payload=self.call(*args,**kwargs)
        self.assertEqual(actual,code,(args,payload))
        return payload
    def test_fleet_scope(self):
        for key,want in (("hotel-view",["one"]),("hotel-op",["one"]),("spa-op",["two"]),("admin",["one","two","unbound"])):
            data=self.assert_status(200,"/v114/fleet",key)
            self.assertEqual([x["deviceId"] for x in data["devices"]],want)
        for key in ("one","two","bad",""):
            self.assert_status(401,"/v114/fleet",key)
    def test_viewer_read_only(self):
        for route,body in (("/v114/publish",publish()),("/v114/rollback",{"deviceId":"one","expectedRevision":0}),("/v114/metadata",{"deviceId":"one","expectedRevision":0,"customer":"X","site":"X","displayName":"X"})):
            self.assert_status(403,route,"hotel-view",body)
        self.assertEqual(self.assert_status(200,"/v114/fleet","hotel-view")["devices"][0]["desiredRevision"],0)
    def test_operator_scope_and_restore(self):
        for name in ("two","unbound","unknown"):
            self.assert_status(404,"/v114/publish","hotel-op",publish(name))
            self.assert_status(404,"/v114/rollback","hotel-op",{"deviceId":name,"expectedRevision":0})
        self.assert_status(200,"/v114/publish","hotel-op",publish())
        self.assert_status(409,"/v114/publish","hotel-op",publish())
        self.assert_status(200,"/v114/rollback","hotel-op",{"deviceId":"one","expectedRevision":1})
        data=self.assert_status(200,"/v114/fleet")["devices"]
        self.assertEqual([d["desiredRevision"] for d in data],[2,0,0])
        self.assertEqual(data[0]["configuration"],v.default_config())
    def test_metadata_admin_only(self):
        body={"deviceId":"one","expectedRevision":0,"customer":"spa","site":"Chester","displayName":"Reception"}
        self.assert_status(403,"/v114/metadata","hotel-op",body)
        self.assert_status(200,"/v114/metadata","admin",body)
        self.assertEqual(self.assert_status(200,"/v114/fleet","spa-op")["devices"][0]["deviceId"],"two")
        self.assertEqual(self.assert_status(200,"/v114/fleet","hotel-op")["devices"][0]["tenantId"],"hotel")
        self.assert_status(409,"/v114/metadata","admin",body)
    def test_legacy_routes_blocked(self):
        for key in ("admin","hotel-op","one"):
            for route in ("/v19/devices","/v112/fleet","/v113/fleet","/v114/fleet?tenant=spa"):
                self.assert_status(404,route,key)
            for route in ("/v110/publish","/v110/rollback","/v110/status","/v113/metadata","/v19/heartbeat","/v114/ownership"):
                self.assert_status(404,route,key,publish("two"))
        self.assertEqual(self.assert_status(200,"/v114/fleet","spa-op")["devices"][0]["desiredRevision"],0)
    def test_device_routes_preserved_and_separate(self):
        self.assert_status(200,"/v114/publish","hotel-op",publish())
        desired=self.assert_status(200,"/v110/poll","one",{"deviceId":"one"},origin=None)["desired"]
        ack={"deviceId":"one","revision":desired["revision"],"digest":desired["digest"]}
        self.assert_status(200,"/v110/ack","one",ack,origin=None)
        report=g.g.f.blank("one","12345678-1234-1234-1234-1234567890ab",time.time())
        self.assert_status(200,"/v112/heartbeat","one",report,origin=None)
        for key in ("two","hotel-op","hotel-view","admin"):
            self.assert_status(401,"/v110/poll",key,{"deviceId":"one"},origin=None)
            self.assert_status(401,"/v110/ack",key,ack,origin=None)
            self.assert_status(401,"/v112/heartbeat",key,report,origin=None)
        self.assert_status(401,"/v114/publish","one",publish(rev=1))
        item=self.assert_status(200,"/v114/fleet","hotel-view")["devices"][0]
        self.assertEqual(item["stagedRevision"],1)
        self.assertEqual(item["connection"],"online")
    def test_origin_and_host(self):
        self.assert_status(403,"/v114/publish","admin",publish(),origin=None)
        self.assert_status(403,"/v114/publish","admin",publish(),origin="https://foreign.example")
        self.assert_status(403,"/v110/poll","one",{"deviceId":"one"},origin="https://foreign.example")
        self.assert_status(403,"/v114/fleet","admin",headers={"Host":"evil.example"})
        self.assert_status(403,"/v114/fleet","admin",headers={"Sec-Fetch-Site":"cross-site"})
    def test_revocation_immediate(self):
        r=g.Registry(self.path)
        try:r.revoke("hotel-op")
        finally:r.close()
        self.assert_status(401,"/v114/fleet","hotel-op")
        self.assert_status(401,"/v114/publish","hotel-op",publish())
        self.assert_status(200,"/v114/fleet","hotel-view")
    def test_invalid_and_admin_unbound(self):
        self.assert_status(400,"/v114/publish","admin",{**publish(),"expectedRevision":True})
        self.assert_status(400,"/v114/publish","admin",{**publish(),"tenantId":"spa"})
        self.assert_status(200,"/v114/publish","admin",publish("unbound"))
        self.assert_status(404,"/v114/publish","spa-op",publish("unbound",1))
    def test_html_security_headers(self):
        with urllib.request.urlopen(self.base+"/",timeout=5) as res:
            self.assertEqual(res.status,200)
            self.assertIn("frame-ancestors 'none'",res.headers["Content-Security-Policy"])
            self.assertIn(b"V1.14",res.read())
            self.assertEqual(res.headers["Cache-Control"],"no-store")

if __name__=="__main__":
    unittest.main(verbosity=2)
