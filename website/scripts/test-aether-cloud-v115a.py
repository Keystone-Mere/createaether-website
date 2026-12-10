import importlib.util
import os
from pathlib import Path
from contextlib import closing
import sqlite3
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("cloud", Path(__file__).with_name("aether-cloud-v115a.py"))
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "snapshot.sqlite"
        r = c.legacy.Registry(self.path)
        self.secret = c.m.new_token()
        r.initialize(self.secret)
        for d in ("one", "two", "unbound"):
            r.enroll(d, c.m.new_token())
            r.assign({"deviceId":d, "expectedRevision":0, "customer":"Same", "site":"Same", "displayName":d})
        for t,d in (("hotel","one"),("spa","two")):
            r.create_tenant(t)
            r.bind(d,t)
        r.issue("viewer", "hotel", "viewer", c.m.new_token())
        r.publish("one",0,c.v.default_config())
        r.publish("one",1,{**c.v.default_config(),"environment":"hilbre-island"})
        r.publish("one",2,rollback=True)
        r.close()

    def tearDown(self):
        self.tmp.cleanup()

    def test_counts_and_owner_not_label(self):
        data=c.read_snapshot(self.path)
        self.assertEqual(c.summary(data), {"tenantCount":2,"deviceCount":3,"unboundDeviceCount":1,
            "configurationCount":1,"credentialsImported":0,"telemetryImported":0,"confirmationsImported":0})
        self.assertEqual({d[0]:d[1] for d in data["devices"]},{"one":"hotel","two":"spa","unbound":None})

    def test_exact_revision_and_previous(self):
        cfg=c.read_snapshot(self.path)["configs"][0]
        self.assertEqual(cfg[1],3)
        self.assertEqual(cfg[2],c.v.canonical(c.v.default_config()))
        self.assertEqual(cfg[3],c.v.checksum(c.v.default_config()))
        self.assertEqual(c.m.json_load(cfg[4])["environment"],"hilbre-island")

    def test_no_secrets_or_live_state(self):
        data=c.read_snapshot(self.path)
        self.assertEqual(set(data), {"tenants","devices","configs"})
        self.assertNotIn(self.secret,str(data))
        self.assertNotIn(c.m.digest(self.secret),str(data))
        self.assertNotIn("staged",str(data))
        self.assertNotIn("confirmed",str(data))
        self.assertTrue(all(len(row)==6 for row in data["devices"]))

    def test_read_only(self):
        before=self.path.read_bytes()
        c.read_snapshot(self.path)
        self.assertEqual(self.path.read_bytes(),before)

    def test_missing_source(self):
        missing=self.path.with_name("missing.sqlite")
        with self.assertRaises(FileNotFoundError):
            c.read_snapshot(missing)
        self.assertFalse(missing.exists())

    def test_invalid_owner_fails(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE ownership_v114 SET tenant='missing' WHERE device='one'")
        with self.assertRaises(ValueError):
            c.read_snapshot(self.path)

    def test_invalid_config_fails(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE config_v110 SET config='{}' WHERE device='one'")
        with self.assertRaises(ValueError):
            c.read_snapshot(self.path)

    def test_invalid_labels_fail(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE fleet_labels_v113 SET customer='' WHERE device='one'")
        with self.assertRaises(ValueError):
            c.read_snapshot(self.path)

    @unittest.skipUnless(os.environ.get("AETHER_V115_TEST_DATABASE_URL"),"Requires dedicated local PostgreSQL")
    def test_postgres_import_constraints_and_rollback(self):
        import psycopg
        with c.connect_local("AETHER_V115_TEST_DATABASE_URL") as conn:
            with conn.transaction(force_rollback=True):
                c.import_snapshot(conn,c.read_snapshot(self.path))
                with conn.cursor() as cur:
                    cur.execute("SELECT count(*) FROM aether_v115.devices WHERE tenant_id='hotel'")
                    self.assertEqual(cur.fetchone()[0],1)
                    cur.execute("SELECT count(*) FROM aether_v115.devices WHERE tenant_id IS NULL")
                    self.assertEqual(cur.fetchone()[0],1)
                    cur.execute("SELECT count(*) FROM aether_v115.migrations")
                    self.assertEqual(cur.fetchone()[0],1)
                with self.assertRaises(psycopg.errors.ForeignKeyViolation):
                    with conn.transaction():
                        conn.execute("INSERT INTO aether_v115.devices(id,tenant_id) VALUES ('bad','missing')")
                with self.assertRaises(psycopg.errors.DuplicateSchema):
                    c.import_snapshot(conn,c.read_snapshot(self.path))
            self.assertIsNone(conn.execute("SELECT to_regnamespace('aether_v115')").fetchone()[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
