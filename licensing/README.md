# License keys

One signed key decides what runs in Oracle Sentinel and in ACBS Sentinel, whether they run apart or ACBS Sentinel later runs inside Oracle Sentinel.

| | |
|---|---|
| Format | One line: `OSK1.<key id>.<payload>.<signature>`. The payload lists products, features, start and end dates |
| Signature | Ed25519. The apps hold only the public key (`PUBLIC_KEYS` in `license_keys.py`), so they can check a key but cannot make one |
| Private key | `%USERPROFILE%\.sentinel-licensing\signing_key.pem`, outside the repository. Back it up. If it is lost, no new keys can be made; if it leaks, anyone can make keys |
| Machine | Not tied to a machine. The end date is inside the key, so reinstalling does not reset a trial |
| Checked | On every request and by every background job, so an installed key or an expiry takes effect without a restart |

## Presets

| Preset | Oracle Sentinel | ACBS Sentinel | Ends |
|---|---|---|---|
| `full` | All features | All features | `--days`, `--expires`, or never |
| `oracle` | All features | Off, also once it runs inside Oracle Sentinel | as above |
| `acbs` | Off | All features, running on its own | as above |
| `trial` | All features | All features | 30 days (change with `--trial-days`) |

`--trial-days N` turns any preset into a trial. `--oracle-features` and `--acbs-features` replace a product's features with a list (or `*`), which makes a custom key.

| Product | Feature | What it switches on |
|---|---|---|
| Oracle Sentinel | (product alone) | Fleet, database overview and events, admin, audit, background collection |
| | `graphdb` | GraphDB, WaitDB, SessionDB, MemoryDB, StorageDB, ParameterDB, AlertDB, graph history |
| | `incidents` | Alert evaluation, incidents, notifications |
| | `compliance` | Compliance checks and forecasting |
| | `knowledge` | Knowledge library, search, folder scans |
| | `copilot` | Copilot chat (fleet, database, incident) |
| | `agents` | Agents, evidence snapshots, findings, the incident sweep |
| | `operations` | Proposals and privileged operations |
| ACBS Sentinel | (product alone) | Database registration and the Connection page; in Oracle Sentinel, the ACBS EOD database tab and its Overview (Phase 31) |
| | `eod_batches` | The four EOD Batches options |
| | `exports` | CSV, Excel and PDF downloads |
| | `error_log` | LANSA error log (x_Err.log) |

## Make a key

From the repository folder:

```powershell
.\.venv\Scripts\python.exe licensing\issue_license.py issue --preset full --customer "Bank A" --days 365 --out BankA.license
```

```powershell
.\.venv\Scripts\python.exe licensing\issue_license.py issue --preset oracle --customer "Bank B" --expires 2027-12-31 --out BankB.license
```

```powershell
.\.venv\Scripts\python.exe licensing\issue_license.py issue --preset acbs --customer "Bank C" --days 365 --out BankC.license
```

```powershell
.\.venv\Scripts\python.exe licensing\issue_license.py issue --preset trial --customer "Bank D" --out BankD.license
```

```powershell
.\.venv\Scripts\python.exe licensing\issue_license.py issue --preset full --customer "Bank E" --oracle-features graphdb,incidents --acbs-features eod_batches --days 90 --out BankE.license
```

Check a key exactly as the apps will:

```powershell
.\.venv\Scripts\python.exe licensing\issue_license.py inspect BankA.license
```

## Install a key

| Where | How |
|---|---|
| Oracle Sentinel | **License** in the top bar. An administrator pastes the key and chooses **Install key**. It is written to `sentinel.license` in the repository folder (`LICENSE_FILE`) |
| ACBS Sentinel | **License** in the top bar, the same way. `ACBSEOD/.env` has `LICENSE_FILE=..\sentinel.license`, so both apps read one file. Installed alone, it uses `ACBSEOD\sentinel.license` |
| Either, fixed | `LICENSE_KEY=<key>` in `.env`. It wins over the file, and the License page then cannot replace it |

A key is checked before it replaces the installed one, so a mistyped key changes nothing. Key files are in `.gitignore`.

## Without a valid key

Sign-in, health and the License page still work. Every other API call returns 403 `Not licensed: …`, background collection, alert evaluation, agents, graph history and knowledge scans stop, and stored data is kept. A feature that is not in the key is hidden in the portal and refused by the API. While a trial runs, or in a license's last 14 days, a banner counts the days down.

## Rotate the signing key

1. Run `issue_license.py --key-id k2 --private-key <new path> init`. It prints a public key.
2. Add it as `"k2"` to `PUBLIC_KEYS` in both `license_keys.py` copies, which must stay identical (a test checks this). Keep `"k1"` until every `k1` key has been replaced.
3. Issue new keys with `--key-id k2 --private-key <new path>`.

## Files

- `licensing/issue_license.py`: the issuer (init, issue, inspect). Keep it with the private key; it is not part of either app.
- `backend/src/sentinel/license_keys.py` and `ACBSEOD/backend/src/acbs_sentinel/license_keys.py`: the key checker, identical in both apps.
- `backend/src/sentinel/licensing.py`, `ACBSEOD/backend/src/acbs_sentinel/licensing.py`: each app's gate and License API.
- `frontend/src/license.tsx` and `license.css`, identical in `ACBSEOD/frontend/src/`: the License page, the banner, and `useFeature`.
