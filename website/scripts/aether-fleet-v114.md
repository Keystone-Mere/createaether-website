# Aether V1.14: local tenant access control

## Scope and boundaries

V1.14 adds local server-enforced tenant ownership and roles to the existing
V1.13 control plane. It does not change the Astro/Vite runtime, player, Pi
watchdog, device agent, asset delivery, or existing source files.

| Role | Fleet data | Publish / restore | Edit presentation labels |
| --- | --- | --- | --- |
| Platform administrator | All devices, including unbound | All devices | All devices |
| Tenant operator | Only devices bound to its tenant | Own tenant only | No |
| Tenant viewer | Only devices bound to its tenant | No | No |
| Device credential | Own device poll, ack and heartbeat only | No | No |

Ownership uses an explicit tenant ID and a separate device-to-tenant mapping.
Customer, site and display labels do not determine ownership. Equal labels
across tenants do not grant access. A device can be bound once; transfer,
deletion and history migration are intentionally not implemented. Existing
devices migrate as unbound, visible only to the platform administrator.
Credentials are independent, random bearer tokens, stored as SHA-256 digests.
Revocation is checked on each request. Operator authorization and revision
writes share a database transaction. Cross-tenant and nonexistent target
requests from an operator receive the same 404 response. Viewer writes receive
403. Older administrative routes are blocked, including for platform admins.
Only the V1.12 device agent routes are retained: /v110/poll, /v110/ack and
/v112/heartbeat. The UI only displays authorized counts, records and actions.
After a save or conflict, the editor disables edits until reopened.

This is a single-process, loopback-only development prototype, not a public
cloud deployment or a completed security assessment. No TLS, hosted customer
login, MFA, tenant self-service, rate limiting, granular audit trail, secret
rotation workflow or deployment hardening is provided. Never expose the Python
HTTP server to the public internet or run an older fleet server against a
database containing real tenant data. Do not deploy this to the Pi.

## Installation

Run the standalone installer from the repository root. It creates four
V1.14 files and refuses to overwrite different contents. No database is
modified and no credentials or services are created.

Run:
```powershell
py -3 website/scripts/test-aether-fleet-v114.py
py -3 website/scripts/test-aether-fleet-v113.py
py -3 website/scripts/test-aether-fleet-v112.py
```

## Isolated manual lab (Windows PowerShell)

Keep the existing V1.13 server running on 8098. Use a consistent SQLite
snapshot in a fresh directory, with a distinct port, without redirecting
any real agent. The copied device secrets and database are sensitive. Do
not commit the lab directory or paste token contents into chat.

```powershell
$lab = Join-Path $HOME "aether-v111-lab"
$trial = Join-Path $HOME ("aether-v114-lab-" + (Get-Date -Format yyyyMMdd-HHmmss))
New-Item -ItemType Directory -Path $trial -ErrorAction Stop | Out-Null
$db = Join-Path $trial "monitor.sqlite"
$admin = Join-Path $lab "admin.token"
py -3 -c "import sqlite3,sys; a=sqlite3.connect(sys.argv[1]); b=sqlite3.connect(sys.argv[2]); a.backup(b); b.close(); a.close()" "$lab/monitor.sqlite" "$db"
if ($LASTEXITCODE -ne 0) { throw "Snapshot failed" }
$s = "website/scripts/aether-fleet-v114.py"
py -3 $s create-tenant --database "$db" --admin-token "$admin" --tenant pilot-hotel
py -3 $s create-tenant --database "$db" --admin-token "$admin" --tenant pilot-spa
py -3 $s bind --database "$db" --admin-token "$admin" --tenant pilot-hotel --device desktop-v111
py -3 $s bind --database "$db" --admin-token "$admin" --tenant pilot-spa --device desktop-second
py -3 $s issue --database "$db" --admin-token "$admin" --tenant pilot-hotel --credential hotel-operator --role operator --token-file "$trial/hotel-operator.token"
py -3 $s issue --database "$db" --admin-token "$admin" --tenant pilot-hotel --credential hotel-viewer --role viewer --token-file "$trial/hotel-viewer.token"
py -3 $s issue --database "$db" --admin-token "$admin" --tenant pilot-spa --credential spa-operator --role operator --token-file "$trial/spa-operator.token"
py -3 $s serve --database "$db" --port 8100
```

Stop if any provisioning command fails. Type http://127.0.0.1:8100/ into the
browser address bar directly. Use the token files privately, one at a time.
Confirm the platform admin sees both devices; hotel operator and viewer see
only Reception; spa operator sees only Relaxation Lounge. Viewer has no
Configure or Assign actions; operator has Configure but no Assign. Publish
and restore in the snapshot only; a new desired revision should be created
each time. Close and reopen the editor after publishing. As no live agents
are connected to the trial database, expect offline state and no new staged
or confirmed revision. The original V1.13 display configurations are unaffected.

To revoke, run in a separate terminal against the trial database using the
same values for the variables above:
```powershell
py -3 $s revoke --database "$db" --admin-token "$admin" --credential hotel-viewer
```
The next request with that token should be denied. Do not reuse the trial
database for a later cutover: its configuration revisions may diverge from
the live fleet. A deliberate migration requires a fresh consistent backup.

## Cloud path

Model future customer, site, device and operator identity as server-enforced
resources. Before a real hosted pilot, replace local bearer-token operator
login with managed identities and MFA, use TLS, design tenant-scoped storage
and migrations, record authenticated mutations in append-only auditing,
limit request rates, manage token lifecycle and test backup/restore. Keep the
renderer and assets local so connectivity loss does not interrupt signage.
A separate threat model, cross-tenant access tests and hosted deployment
review are required before external customers are admitted.
