# ACBS Sentinel

ACBS batch and end-of-day monitoring for Oracle. It is a separate app from Oracle Sentinel, with the same look, and it is built so it can later become a database-level tab next to SessionDB and WaitDB.

| | |
|---|---|
| Folder | `ACBSEOD/`: backend (FastAPI), frontend (React + Vite), Oracle scripts |
| Ports | API 8020, portal 5190. Oracle Sentinel keeps 8000 and 5173 |
| Store | SQLite at `ACBSEOD/data/acbs_sentinel.db`: registered databases and an action log |
| Databases | Registered by alias from `tnsnames.ora` (`TNS_ADMIN=../tns`, Oracle Sentinel's) |
| Sign-in | None in this first version. The API listens on 127.0.0.1 only |

## Two Oracle accounts

| Account | Used for | Access |
|---|---|---|
| `GSYSTEM` | Which database an alias reaches: name, container, instance, version, open mode | Oracle Sentinel's monitoring grants (`V$DATABASE`, `V$INSTANCE`) |
| `ACBSUSER` | List Batch, List Run Date | `READ` on the tables and views of `BSDTADLS` and `LX_DTA`, and `CREATE SESSION`. Nothing else |

Both passwords live in `ACBSEOD/.env` (plain or Fernet-encrypted with `SECRET_KEY`, as in Oracle Sentinel). The browser never sees a password. Every session runs `SET TRANSACTION READ ONLY` before it reads anything, so it cannot change data even if the account were given more grants. The connection check also counts any grant beyond reading and shows a warning when it finds one.

## Pages

The left side shows the database the app is connected to and the state of both accounts. Under it are **Connection** and **EOD Batches**. Click **EOD Batches** to open or close its four options:

| Option | What it shows | Statement (run as ACBSUSER) |
|---|---|---|
| Connection | Database identity from GSYSTEM; ACBSUSER status, visible tables, and write-grant check; Check again; Remove | Identity: `V$DATABASE`, `V$INSTANCE` |
| 1. List Batch Job History | Every batch name, with a filter and a Run dates button on each row | Query01: `SELECT DISTINCT J_RRGI FROM bsdtadls.J_SYRB` |
| 2. List Run Date History for Batches | A drop-down filled from Query01; the dates the chosen batch ran, newest first, with the weekday, the days since the previous run, and an **EOD run** button on each date | Query02: `SELECT DISTINCT J_DYA8 FROM bsdtadls.J_SYRB WHERE J_RRGI LIKE :batch_prefix` |
| 3. List EOD Run History | A batch drop-down (Query01), then a run-date drop-down (Query02). Every step of that run: sequence, step, step name, process, function, status, start, end, duration, running elapsed. Figures for steps, first start, last end, start to end, elapsed, and a count per status. Filters by status and text. Click the **Seq** or **Duration** heading to sort: Duration starts longest first, then shortest first; Seq returns to run order and clears the Duration sort, and a second click reverses it. The Duration cell has a bar behind the text, sized against the longest step of the run: red at half of it or more, amber at a fifth or more, blue below. A Longest step figure names it. Failed or abnormal steps are shown in red. **Download** CSV, Excel (.xlsx), or PDF: every step of the run, in the order shown (filters are not applied) | Query03, with `:batch_name` and `:run_date` in place of `'ACBSEOD'` and `'20210710'` |
| 4. Current EOD | An EOD job drop-down (Query01, names holding EOD listed first, then the other batches). Today's run of that job in the same grid as option 3, with a state (In progress / Finished at / No run today yet) and Read again every 15, 30 (default), or 60 seconds, or off | Query03, with today's date from the database (`TO_CHAR(SYSDATE, 'YYYYMMDD')`) as `:run_date` |

How the queries differ from the ones you gave:

- **Ordered and capped.** Query01 sorts by name and stops at 2,000 names. Query02 sorts newest first and stops at 5,000 dates. The page says when a cap is reached.
- **The batch name is bound, not written into the SQL.** `'ACBSSTDEOD%'` becomes the bind `:batch_prefix = 'ACBSSTDEOD%'`. Any `%` or `_` inside the name is escaped, so it matches only literally.
- **Query03's batch name and run date are bound as CHAR.** `J_RRGI` is `CHAR(10)` and `J_DYA8` is `CHAR(8)`, so they compare blank-padded, exactly as the quoted literals did. Query03 also stops at 5,000 steps.
- **Values are checked first.** A batch name must be 1 to 40 printable characters (names such as `JILL'S EOD` and `6.0PLLEOD` are fine, because the value is always bound). A run date must be 8 digits, `YYYYMMDD`. Anything else is refused before Oracle is contacted.
- **CHAR padding is trimmed.** `J_RRGI` values are shown without trailing spaces.
- **Dates are shown as stored.** A `DATE` value shows as `YYYY-MM-DD`, and a `YYYYMMDD` value is also read as a date for the weekday. Any other format is shown as text.

## Run

1. Create ACBSUSER in each ACBS PDB, as SYSDBA, in SQL*Plus or SQLcl:

   ```sql
   @ACBSEOD/scripts/oracle/01_create_acbsuser.sql
   ```

   Then connect as ACBSUSER and run `03_verify_acbsuser.sql`. `02_grant_acbsuser_readonly.sql` reruns the grants after new tables are added to either schema, and `04_revoke_acbsuser.sql` locks the account and removes them.

2. Set `ACBS_PASSWORD` in `ACBSEOD/.env`. For local development, this `.env` was created with the GSYSTEM settings copied from Oracle Sentinel's `.env`.

3. Start both servers:

   ```powershell
   .\ACBSEOD\Start-AcbsSentinel.ps1
   ```

   To run without Oracle, on made-up data:

   ```powershell
   .\ACBSEOD\Start-AcbsSentinel.ps1 -Synthetic
   ```

4. Open http://localhost:5190, choose **Add database**, pick the alias, choose **Test connection**, and then **Register database**. A database can be registered when GSYSTEM connects. Until ACBSUSER connects, the EOD Batches pages show the Oracle error.

## Downloads

`GET /api/v1/databases/{id}/acbs/eod-run-history/export?batch=&run_date=&format=csv|xlsx|pdf&sort=seq|duration&direction=asc|desc` reads Query03 again and returns the whole grid as a file named `EOD_run_<batch>_<date>.<ext>`:

| Format | Contents |
|---|---|
| CSV | UTF-8 with a byte-order mark, so Excel opens it correctly; a heading row and one row per step |
| Excel | One sheet: title, run summary, then the grid with a bold, frozen heading row and a filter. Written without an extra library |
| PDF | Landscape A4: title, run summary, then the grid with the heading on every page, duration bars, and page numbers. Drawn with PyMuPDF (`pymupdf`, already in the shared `.venv`) |

## LANSA error log (x_Err.log)

Details of a failed step are written by the LANSA app on the ACBS app server to `x_Err.log`, not to Oracle. ACBS Sentinel reads that file over a Windows share, read only.

1. In `ACBSEOD/.env`, list the share folder(s) that may be read: `ERROR_LOG_ROOTS=\\gryffindor\ACBSFILES\Temp` (separate several with `;`). Only `.log` files under these folders can be read. Restart after changing `.env`.
2. On the database's **Connection** page, under **LANSA error log**, enter the file, for example `\\gryffindor\ACBSFILES\Temp\X_ERR.LOG`, choose **Save**, then **Test read**.
3. In List EOD Run History and Current EOD, every step whose status is not a normal completion has an **Error log** button. It reads Query03 again for that step, reads the end of the log (last `ERROR_LOG_READ_MB`, default 10 MB), and shows the entries of the step's time window:

   | Step | Window |
   |---|---|
   | Has an end | Its start to its end, 0 to 60 minutes either side (default 5) |
   | No end, a later step of the run started | Its start to the next step's start |
   | No end, nothing after it (failed or still running last step) | Its start to midnight of that day |
   | **Whole day of the run** (choice in the dialog) | 00:00:00 to 23:59:59 of the day the step started |

   **Only entries naming …** keeps the entries that name the step's run process, run function or step name (any one of them). LANSA may log the controlling process (J$BATCHCTL) rather than the step's (J$CLBATCH), so the function is usually the name that matches.

Entries are split at LANSA's `=====` lines; the time is the line after (`Tue Nov 24 12:31:56 2026`), on the app server's clock. Process, Function, Statement, Message, Routine, Job Number and OS User are shown as fields; the build lines and the job settings line stay in **Whole entry as written**. Entries naming the step's run process, run function or step name are marked. Logs without `=====` lines are split at timestamps instead; `ERROR_LOG_DATE_ORDER` (mdy or dmy) settles dates such as 07/10/2026.

The Windows account that runs ACBS Sentinel needs read access to the share. To use another account for that server only: `cmdkey /add:gryffindor /user:DOMAIN\account /pass` (it asks for the password).

## License

ACBS Sentinel runs only with a license key that includes it. It is the same signed key as Oracle Sentinel's; see [licensing/README.md](../licensing/README.md) for making keys.

| Key | ACBS Sentinel |
|---|---|
| Full, ACBS, or trial (until it ends) | Works, with the features the key lists: `eod_batches`, `exports`, `error_log` |
| Oracle only | Off: only health and the License page answer. Also off once it runs inside Oracle Sentinel |
| None, ended, or not valid | Off, the same way |

`ACBSEOD/.env` has `LICENSE_FILE=..\sentinel.license`, so it reads Oracle Sentinel's key file. Install or replace the key with **License** in the top bar. Downloads, the Error log button and the error log panel are hidden when their feature is not in the key, and EOD Batches shows as locked.

## Tests

```powershell
cd ACBSEOD\backend; ..\..\.venv\Scripts\python.exe -m pytest -q
```

```powershell
cd ACBSEOD\frontend; npm test
```

## Moving into Oracle Sentinel later

| Part | How it moves |
|---|---|
| API | Paths are already `/api/v1/databases/{id}/acbs/batches` and `/acbs/run-dates`. `service.py` and `queries.py` take any gateway, so Oracle Sentinel can mount the same router over its own registered databases |
| Accounts | GSYSTEM is already Oracle Sentinel's monitoring account. Only the ACBSUSER credentials are added |
| Portal | The pages take a database and an API module. They become an **ACBS EOD** tab after SessionDB, with the four EOD Batches options as sub-tabs |
| Roles | Oracle Sentinel's sign-in and roles apply once it is a tab there |
| License | The router's checks are on the product `acbs_sentinel` and read `app.state.license_source`, so mounted in Oracle Sentinel they use its key, and an Oracle-only key keeps the tab off |

## Files

- `backend/src/acbs_sentinel/`: `queries.py` (every statement), `oracle.py` (connections), `service.py` (readings), `exports.py` (CSV, Excel, PDF), `api.py`, `store.py`, `synthetic.py`, `settings.py`, `secrets.py`, `factory.py`, `main.py`
- `backend/tests/test_acbs.py`
- `frontend/src/`: `App.tsx`, `api.ts`, `types.ts`, `pages/` (Home, Registration, Connection, BatchList, RunDate, EodRunHistory, CurrentEod), `components/` (AcbsSidebar, DatabaseFrame, EodRunGrid, StorageCylinder, StatePanel, MetricCard), `styles.css` (Oracle Sentinel's, unchanged), `acbs.css`
- `scripts/oracle/`: `01_create_acbsuser.sql`, `02_grant_acbsuser_readonly.sql`, `03_verify_acbsuser.sql`, `04_revoke_acbsuser.sql`
