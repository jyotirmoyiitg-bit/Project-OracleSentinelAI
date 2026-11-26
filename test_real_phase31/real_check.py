"""Phase 31 live check: the ACBS EOD readings against one real database, as GSYSTEM, read only.

Run through Verify_Phase31_Real.ps1. It uses the root .env (ORACLE_USERNAME, ORACLE_PASSWORD, SECRET_KEY, TNS_ADMIN)
exactly as Oracle Sentinel does. Every statement is a fixed SELECT on a read-only session; nothing in Oracle changes.
Only states, the ACBS version, counts and step statuses are printed: no password, no batch data beyond counts.
"""

import argparse
import sys

from sentinel.acbs import queries, service
from sentinel.acbs.reader import OracleReader, ReadingError
from sentinel.config.secrets import init_resolver
from sentinel.config.settings import Settings


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--alias", required=True)
    parser.add_argument("--batch", default="")
    parser.add_argument("--expect", choices=("acbs", "no_access", "not_acbs", "any"), default="any")
    args = parser.parse_args()

    settings = Settings()
    init_resolver(settings.secret_key)
    reader = OracleReader(settings)
    failures: list[str] = []

    print(f"[1] ACBS check on {args.alias} as {settings.oracle_username}")
    try:
        found = service.detect(reader, args.alias)
    except ReadingError as exc:
        print(f"    FAIL the database could not be read: {exc}")
        return 1
    print(f"    status   {found.status}")
    print(f"    version  {found.version or '-'}")
    print(f"    readable {', '.join(found.readable_tables) or 'none'}")
    print(f"    missing  {', '.join(found.missing_tables) or 'none'}")
    print(f"    message  {found.message}")
    if args.expect != "any" and found.status != args.expect:
        failures.append(f"expected {args.expect}, found {found.status}")
    if found.status != service.HOSTS_ACBS:
        print("    The EOD readings are skipped: this database does not host ACBS, or GSYSTEM cannot read J_SYSPF.")
        return 1 if failures else 0
    if "J_SYRB" in found.missing_tables:
        print("    The EOD readings are skipped: GSYSTEM cannot read BSDTADLS.J_SYRB. Run scripts/oracle/05_grant_acbs_gsystem.sql.")
        return 1 if failures else 0

    try:
        print("[2] Query01 batch list")
        batches = service.list_batches(reader, args.alias)
        print(f"    {batches['total']} batch names{' (capped)' if batches['capped'] else ''}")
        batch = args.batch or next((name for name in batches["batches"] if "EOD" in name.upper()), batches["batches"][0] if batches["batches"] else "")
        if not batch:
            failures.append("BSDTADLS.J_SYRB has no batch names")
        else:
            print(f"[3] Query02 run dates of the chosen batch ({'given' if args.batch else 'first name holding EOD'})")
            dates = service.list_run_dates(reader, args.alias, batch)
            print(f"    {dates['total']} run dates, latest {dates['latest'] or '-'}")
            if dates["latest"] and not set(queries.TABLES_FOR["eod_run"]) & set(found.missing_tables):
                print("[4] Query03 steps of the latest run")
                run = service.eod_run_history(reader, args.alias, batch, str(dates["latest"]))
                print(f"    {run['total']} steps, statuses {run['statuses']}, without an end {run['running']}")
                print("[5] Current EOD (today from the database clock)")
                today = service.current_eod(reader, args.alias, batch)
                print(f"    run date {today['run_date']}, {today['total']} steps so far, without an end {today['running']}")
            elif dates["latest"]:
                print("    Query03 is skipped: GSYSTEM cannot read every table it joins. Run scripts/oracle/05_grant_acbs_gsystem.sql.")
    except ReadingError as exc:
        failures.append(str(exc))

    for failure in failures:
        print(f"FAIL {failure}")
    print("PASS" if not failures else "FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
