#!/usr/bin/env python3
"""Local-only V1.15A storage migration. No API, enrollment or cloud connection."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys

spec = importlib.util.spec_from_file_location("fleet_v114", Path(__file__).with_name("aether-fleet-v114.py"))
legacy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(legacy)
v, m, g = legacy.v, legacy.m, legacy.g
SCHEMA = Path(__file__).with_suffix(".sql")
VERSION = "1.15a"


def valid_id(value):
    if not m.valid_id(value):
        raise ValueError("Invalid legacy identifier")
    return value


def configuration(raw):
    return v.canonical(v.validate_config(m.json_load(raw)))


def read_snapshot(path):
    """Read only the permitted columns in one consistent SQLite snapshot."""
    uri = Path(path).resolve(strict=True).as_uri() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True)
    try:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        tenants = [(valid_id(t),) for (t,) in db.execute("SELECT id FROM tenants_v114 ORDER BY id")]
        tenant_ids = {t[0] for t in tenants}
        ids = {valid_id(d) for (d,) in db.execute("SELECT id FROM devices")}
        owners = {}
        for device, tenant in db.execute("SELECT device,tenant FROM ownership_v114"):
            if device not in ids or tenant not in tenant_ids or device in owners:
                raise ValueError("Invalid ownership mapping")
            owners[device] = tenant
        labels = {}
        for device, customer, site, display, rev in db.execute(
                "SELECT device,customer,site,display_name,revision FROM fleet_labels_v113"):
            if device not in ids or device in labels:
                raise ValueError("Invalid label mapping")
            customer, site, display = map(g.label, (customer, site, display))
            if site and not customer:
                raise ValueError("Site requires customer label")
            labels[device] = (customer, site, display, v.revision(rev))
        devices = [(d, owners.get(d), *labels.get(d, ("", "", "", 0))) for d in sorted(ids)]
        configs = []
        for device, rev, raw, prev in db.execute("SELECT device,rev,config,previous FROM config_v110 ORDER BY device"):
            if device not in ids:
                raise ValueError("Orphaned configuration")
            canonical = configuration(raw)
            configs.append((device, v.revision(rev, 1), canonical,
                            v.checksum(m.json_load(canonical)), configuration(prev) if prev is not None else None))
        return {"tenants": tenants, "devices": devices, "configs": configs}
    finally:
        db.close()


def summary(data):
    return {"tenantCount": len(data["tenants"]), "deviceCount": len(data["devices"]),
            "unboundDeviceCount": sum(d[1] is None for d in data["devices"]),
            "configurationCount": len(data["configs"]),
            "credentialsImported": 0, "telemetryImported": 0, "confirmationsImported": 0}


def connect_local(variable="AETHER_V115_DATABASE_URL"):
    import psycopg
    from psycopg.conninfo import conninfo_to_dict
    opts = conninfo_to_dict(os.environ.get(variable, ""))
    allowed = {"host", "port", "dbname", "user", "password", "sslmode"}
    if set(opts) - allowed or opts.get("host") != "127.0.0.1" or not opts.get("dbname", "").startswith("aether_v115_") or not opts.get("user"):
        raise ValueError("Use explicit loopback host 127.0.0.1, user and dedicated aether_v115_ database")
    # Explicit options override libpq environment for connection routing.
    # Reject extra libpq environment values instead of inheriting a service or hostaddr.
    if any(k.startswith("PG") for k in os.environ):
        raise ValueError("Clear PG* environment variables for the isolated migration")
    return psycopg.connect(**opts, hostaddr="127.0.0.1", connect_timeout=5, autocommit=True)


def import_snapshot(conn, data):
    """One transaction, one new schema, exact read-back before commit. Never overwrite."""
    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute("SET LOCAL lock_timeout = '5s'")
            cur.execute("SET LOCAL statement_timeout = '30s'")
            cur.execute("SELECT current_database()")
            if not cur.fetchone()[0].startswith("aether_v115_"):
                raise ValueError("Not a dedicated V1.15 database")
            cur.execute(SCHEMA.read_text(encoding="utf-8"))
            if data["tenants"]:
                cur.executemany("INSERT INTO aether_v115.tenants(id) VALUES (%s)", data["tenants"])
            if data["devices"]:
                cur.executemany("INSERT INTO aether_v115.devices(id,tenant_id,customer_label,site_label,display_name,metadata_revision) VALUES (%s,%s,%s,%s,%s,%s)", data["devices"])
            if data["configs"]:
                cur.executemany("INSERT INTO aether_v115.desired_configs(device_id,revision,canonical_config,digest,previous_config) VALUES (%s,%s,%s,%s,%s)", data["configs"])
            for key, query in (
                ("tenants", "SELECT id FROM aether_v115.tenants"),
                ("devices", "SELECT id,tenant_id,customer_label,site_label,display_name,metadata_revision FROM aether_v115.devices"),
                ("configs", "SELECT device_id,revision,canonical_config,digest,previous_config FROM aether_v115.desired_configs"),
            ):
                cur.execute(query)
                if sorted(cur.fetchall(), key=lambda r:r[0]) != sorted(data[key], key=lambda r:r[0]):
                    raise ValueError("Migration read-back mismatch")
            cur.execute("INSERT INTO aether_v115.migrations(version,tenant_count,device_count,config_count) VALUES (%s,%s,%s,%s)",
                        (VERSION, len(data["tenants"]), len(data["devices"]), len(data["configs"])))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("inspect", "import-local"))
    p.add_argument("--source", required=True, type=Path)
    args = p.parse_args()
    try:
        data = read_snapshot(args.source)
        if args.action == "import-local":
            with connect_local() as conn:
                import_snapshot(conn, data)
        print(json.dumps({"action": args.action, **summary(data)}, indent=2))
    except Exception as exc:
        # No DSN, database content or credential details in normal diagnostics.
        print("Failed safely (" + type(exc).__name__ + "). No migration success reported.", file=sys.stderr)
        if isinstance(exc, ModuleNotFoundError):
            print("Local PostgreSQL integration requires psycopg 3.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
