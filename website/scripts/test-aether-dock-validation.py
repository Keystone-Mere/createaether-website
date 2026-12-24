import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
import time

spec=importlib.util.spec_from_file_location("dock_validation",Path(__file__).with_name("aether-dock-validation.py"))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

def sample(sequence=1,session="session-a"):
    return {"schema":1,"scene":"royal-albert-dock","version":"1.5","sessionId":session,"sequence":sequence,
            "timestamp":"2026-12-24T20:00:00.000Z","windowMs":5000,"frames":300,"completedFrames":300*sequence,
            "fps":60.0,"frameP95Ms":17.0,"worstGapMs":17.2,"drawMeanMs":0.9,"drawP95Ms":1.2,"heapMiB":42.1,
            "canvasWidth":847,"canvasHeight":480,"rain":100,"rainStrokes":380,"ripples":24,"rippleIntensity":100,
            "vapour":0,"vapourIntensity":0,"time":100,"overcast":78,"wind":20,"lights":30,"reflections":6,
            "visibility":"visible","showcase":True,"cycle":1,"phase":75,"label":"Rainy night","inspection":False}

class Tests(unittest.TestCase):
    def test_schema(self):
        m.valid_sample(sample())
        for key,val in [("fps",float("nan")),("canvasWidth",1920),("lights",31),("sequence",True),("sessionId","../bad"),("phase",90),("timestamp","2026-12-24"),("showcase","true")]:
            s=sample();s[key]=val
            with self.assertRaises(ValueError,msg=key):m.valid_sample(s)
    def test_persistence_and_gap(self):
        with tempfile.TemporaryDirectory() as td:
            rec=m.Recorder(Path(td),30)
            self.assertIsNone(rec.remaining())
            self.assertEqual(rec.add(sample(),0),"accepted")
            self.assertEqual(rec.add(sample(),0),"duplicate")
            with self.assertRaises(ValueError):rec.add(dict(sample(),fps=59.0),0)
            self.assertEqual(rec.add(sample(3),0),"accepted")
            self.assertEqual(rec.add(sample(1,"session-b"),1),"accepted")
            rec.finished=True
            with self.assertRaises(RuntimeError):rec.add(sample(4),0)
            result=m.summarize(rec,"interrupted")
            self.assertEqual(result["accepted"],3);self.assertEqual(result["duplicates"],1)
            self.assertEqual(result["sessions"],2);self.assertEqual(result["sequenceGaps"],1)
            self.assertEqual(result["clientDrops"],1);self.assertFalse(result["recordingCoverageGate"])
            self.assertEqual(len(rec.browser_file.read_text().splitlines()),3)
            self.assertEqual(result["fpsMedian"],60.0)
    def test_deadline(self):
        with tempfile.TemporaryDirectory() as td:
            rec=m.Recorder(Path(td),30);rec.add(sample(),0);rec.start=time.monotonic()-31
            self.assertEqual(rec.remaining(),0)
            with self.assertRaises(RuntimeError):rec.add(sample(2),0)
    def test_http(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);dist=root/"dist";dist.mkdir();(dist/"asset.txt").write_text("static")
            out=root/"evidence";out.mkdir();rec=m.Recorder(out,30)
            with m.Server(0,dist,rec) as server:
                worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
                try:
                    origin=server.origin
                    self.assertIn(b"validation",urllib.request.urlopen(origin+"/").read())
                    self.assertEqual(urllib.request.urlopen(origin+"/asset.txt").read(),b"static")
                    self.assertIn(b"showcase=1",urllib.request.urlopen(origin+"/__aether_recorder.js").read())
                    payload=json.dumps({"sample":sample(),"dropped":0}).encode()
                    def post(h):
                        req=urllib.request.Request(origin+"/__aether_sample",data=payload,headers=h)
                        return urllib.request.urlopen(req)
                    headers={"Origin":origin,"X-Aether-Token":rec.token,"Content-Type":"application/json"}
                    self.assertEqual(json.load(post(headers))["disposition"],"accepted")
                    self.assertEqual(json.load(post(headers))["disposition"],"duplicate")
                    for bad in ({"Origin":"http://other.invalid"},{"X-Aether-Token":"wrong"},{"Host":"other.invalid"}):
                        with self.assertRaises(urllib.error.HTTPError) as e:post(headers|bad)
                        self.assertEqual(e.exception.code,403)
                    with self.assertRaises(urllib.error.HTTPError) as e:post(headers|{"Content-Type":"text/plain"})
                    self.assertEqual(e.exception.code,400)
                    self.assertEqual(rec.accepted,1)
                    rec.finished=True
                    with self.assertRaises(urllib.error.HTTPError) as e:post(headers)
                    self.assertEqual(e.exception.code,410)
                finally:
                    server.shutdown();worker.join()
    def test_system_snapshot(self):
        with tempfile.TemporaryDirectory() as td:
            result=m.system_sample(Path(td));self.assertIn("diskFreeBytes",result);self.assertGreater(result["diskFreeBytes"],0)
            self.assertIn("tempC",result);self.assertIn("throttled",result)

if __name__=="__main__":unittest.main(verbosity=2)
