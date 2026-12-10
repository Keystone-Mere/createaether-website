# Aether V1.15A: PostgreSQL storage migration foundation

Scope: local rehearsal only, from V1.14 (6359277). This does not replace the fleet server,
create a live API, grant tenant access, create cloud credentials or deploy to any device.
The Pi endurance run is independent and must not be interrupted.

## Stage 1: offline validation

From the repository root:
```powershell
py -3 website/scripts/test-aether-cloud-v115a.py
py -3 website/scripts/aether-cloud-v115a.py inspect --source "$HOME/aether-v114-lab/monitor.sqlite"
```

The inspect command reads the copied V1.14 lab database in a read-only transaction and prints counts only.
It does not create or update a source database and does not require PostgreSQL.
The migration test involving PostgreSQL skips until the explicitly configured local server is available.

## Data contract

- Tenants, explicit device-to-tenant ownership, customer/site/display labels and assignment revisions.
- Unbound devices remain unbound, with NULL tenant ID. Labels do not establish ownership.
- Current desired configuration, canonical SHA-256 digest, revision and previous rollback configuration.
- No device tokens, user tokens, token hashes, platform-admin hash, telemetry, session IDs, staged
  acknowledgements or renderer confirmation events are imported. Devices will need fresh enrollment.
- Customer and site strings remain labels, not authorization entities.
- SQL foreign keys protect ownership references, not read/write authorization. No public API or
  runtime database role is supplied. Tenant authorization remains to be implemented and tested in V1.15B.

## Stage 2: PostgreSQL integration rehearsal (only after setup)

Install PostgreSQL 16 or 17 locally and psycopg 3 in a dedicated virtual environment. Create an
empty disposable database named aether_v115_test and a separate database user with permissions to
create this schema in that database. Use a separate credential from every existing Aether token.
The following examples assume the database and user already exist. Keep connection strings private;
set the environment variables locally, do not paste their values into chat or commit them.

```powershell
py -3 -m venv "$HOME/aether-v115-venv"
& "$HOME/aether-v115-venv/Scripts/python.exe" -m pip install "psycopg[binary]>=3.2,<4"
# Set AETHER_V115_TEST_DATABASE_URL in this shell using local connection details.
# Required explicit host=127.0.0.1, dbname=aether_v115_test and user.
& "$HOME/aether-v115-venv/Scripts/python.exe" website/scripts/test-aether-cloud-v115a.py
```

The PostgreSQL test performs a real import, checks tenant references and rejects re-import.
It rolls back its entire outer transaction, leaving no test schema after success.
Do not run against production or a database shared with an application.

For an explicit import rehearsal, independently create a fresh dedicated database named
aether_v115_rehearsal, configure AETHER_V115_DATABASE_URL with the same loopback constraints,
then run:

```powershell
& "$HOME/aether-v115-venv/Scripts/python.exe" website/scripts/aether-cloud-v115a.py import-local --source "$HOME/aether-v114-lab/monitor.sqlite"
```

The importer creates a new schema and inserts the data in a single transaction. It verifies
read-back before commit and refuses to overwrite an existing schema. All names must begin
aether_v115_. Only explicit 127.0.0.1 connections are allowed; no PG* environment overrides.
Never substitute a cloud connection string. No rollback requires touching the legacy database.

## Acceptance gates

A: all offline tests pass, inspect returns expected counts, no credential/state import.
B: local PostgreSQL test must pass without skips before accepting storage integration.
C: production-grade API and independently tested tenant access, device enrollment, identity,
   audit, rate limits and HTTPS before any public staging deployment.

No hosting charges are incurred by this package; later managed database, backups and monitoring
will have recurring costs. Do not move rendering to cloud servers or stream canvas output.
