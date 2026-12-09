import importlib.util
from functools import partial
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
import uuid
from datetime import datetime, timezone

spec = importlib.util.spec_from_file_location("live", Path(__file__).with_name("aether-player-server-v111.py"))
live = importlib.util.module_from_spec(spec)
spec.loader.exec_module(live)

class ServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.path = root / "config.json"
        self.item = live.remote.envelope("desktop-lab", 1, live.remote.default_config())
        live.remote.write_local(self.path, self.item)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), partial(live.Handler, directory=str(root)))
        self.server.config_path = self.path
        self.server.device_id = "desktop-lab"
        self.server.telemetry_log = live.player.BoundedLog(root / "logs")
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.thread.join(3)
        self.server.server_close()
        self.tmp.cleanup()

    def request(self, route, data=None, headers=None):
        h = headers or {}
        if data is not None:
            h = {"Origin": self.base, "Content-Type": "application/json", **h}
        req = urllib.request.Request(self.base + route, data=None if data is None else json.dumps(data).encode(), headers=h)
        try:
            with urllib.request.urlopen(req, timeout=5) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            with error:
                return error.code, None

    def test_verified_config(self):
        self.assertEqual(self.request("/__aether/live-config"), (200, self.item))

    def test_corrupt_config(self):
        d = json.loads(self.path.read_text())
        d["state"]["mist"] = .99
        self.path.write_text(json.dumps(d))
        self.assertEqual(self.request("/__aether/live-config")[0], 503)

    def test_wrong_device(self):
        live.remote.write_local(self.path, live.remote.envelope("other-device", 2, live.remote.default_config()))
        self.assertEqual(self.request("/__aether/live-config")[0], 503)

    def test_origin(self):
        self.assertEqual(self.request("/__aether/live-config", headers={"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.request("/__aether/live-config", headers={"Host": "evil.example"})[0], 403)

    def test_telemetry(self):
        ts = datetime.now(timezone.utc).isoformat()
        batch = {"schemaVersion":1,"engineVersion":"1.11","playerId":str(uuid.uuid4()),"sessionId":str(uuid.uuid4()),
                 "identityPersistent":True,"sentAt":ts,"presentation":"viewport","viewport":{"width":1920,"height":1080},
                 "history":[],"events":[{"timestamp":ts,"kind":"config-rendered","detail":"desktop-lab revision 1 "+self.item["digest"]}]}
        code, body = self.request("/__aether/telemetry", batch)
        self.assertEqual(code,200)
        self.assertTrue(body["accepted"])
        record = json.loads(self.server.telemetry_log.path.read_text())
        self.assertEqual(record["browser"], batch)
        batch["engineVersion"]="1.7"
        self.assertEqual(self.request("/__aether/telemetry", batch)[0],400)

if __name__ == "__main__":
    unittest.main(verbosity=2)
