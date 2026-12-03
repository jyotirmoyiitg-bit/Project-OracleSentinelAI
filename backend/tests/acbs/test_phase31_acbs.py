"""Phase 31: the ACBS EOD database tab. GSYSTEM only, detection from BSDTADLS.J_SYSPF, readings, roles, license."""

import importlib
from datetime import date, timedelta
from unittest.mock import patch

import oracledb
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from sentinel.acbs import queries, service
from sentinel.acbs.reader import OracleReader, ReadingError
from sentinel.acbs.synthetic import SyntheticReader
from sentinel.license_keys import ACBS_SENTINEL, ALL, ORACLE_SENTINEL, LicenseSource, LicenseState
from sentinel.persistence.models import AcbsDatabase, AuditEvent

ADMIN = {"X-Sentinel-Role": "admin", "X-Sentinel-Principal": "sentinel"}
DBA = {"X-Sentinel-Role": "dba", "X-Sentinel-Principal": "dora"}
OPERATOR = {"X-Sentinel-Role": "operator", "X-Sentinel-Principal": "olga"}
VIEWER = {"X-Sentinel-Role": "viewer", "X-Sentinel-Principal": "vera"}
TODAY = date(2026, 11, 26)
LOG = """==========================================================================
Thu Nov 26 19:20:10 2026
Process   : ACBSPDU
Function  : PASTDUE
Statement : 120
Message   : Past due processing stopped: file FNPJCF is locked
Job Number: 004211 OS User: ACBSSVC
"""


def _client(settings, sessions, reader=None, **changes) -> tuple[TestClient, SyntheticReader]:
    settings = settings.model_copy(update=changes)
    with patch("sentinel.config.settings.get_settings", return_value=settings):
        main = importlib.import_module("sentinel.main")
    app = main.create_app(settings)
    client = TestClient(app)
    client.__enter__()
    app.state.session_factory = sessions
    reader = reader or SyntheticReader(today=TODAY)
    app.state.acbs_reader = reader
    return client, reader


def _license(monkeypatch, oracle=frozenset({ALL}), acbs=frozenset({ALL})):
    products = {name: features for name, features in ((ORACLE_SENTINEL, oracle), (ACBS_SENTINEL, acbs)) if features is not None}
    state = LicenseState("valid", "Test key.", license_id="t", edition="Test", products=products)
    monkeypatch.setattr(LicenseSource, "state", lambda self, today=None: state)


# ------------------------------------------------------------------ statements and detection


def test_every_statement_is_a_fixed_select_and_names_only_the_five_tables():
    for statement in queries.ALL_STATEMENTS:
        assert statement.sql.lstrip().upper().startswith(("SELECT", "--"))
    text = " ".join(statement.sql for statement in queries.ALL_STATEMENTS).upper()
    assert "LX_DTA" not in text and "ACBSUSER" not in text


def test_gsystem_is_the_only_account(settings):
    """The reader logs on with Oracle Sentinel's own monitoring account (since Phase 32, through the pool)."""
    from sentinel.adapters.oracle import pool

    calls = []

    def create_pool(**kwargs):
        calls.append((kwargs["dsn"], kwargs["user"]))
        raise oracledb.DatabaseError("stop")

    live = settings.model_copy(update={"oracle_pool_enabled": True})
    with patch.object(pool.oracledb, "create_pool", create_pool), patch.object(pool, "_password", lambda _s: "x"),             pytest.raises(ReadingError):
        OracleReader(live).read("ACBSPDB", [(queries.ACBS_VERSION, {})])
    assert calls == [("ACBSPDB", live.oracle_username)]


def test_detection_reads_the_version_from_j_syspf():
    found = service.detect(SyntheticReader(), "SYNTHETIC_PDB")
    assert found.status == service.HOSTS_ACBS
    assert found.version == "V8.00.00" and found.build == ""
    assert found.missing_tables == [] and found.message == "ACBS V8.00.00."


def test_a_database_without_bsdtadls_does_not_host_acbs():
    found = service.detect(SyntheticReader(), "SYNTHETIC_HEALTHY")
    assert found.status == service.NOT_ACBS and "no BSDTADLS schema" in found.message


def test_bsdtadls_without_the_grant_names_the_script():
    found = service.detect(SyntheticReader(), "ACBS_NOGRANT")
    assert found.status == service.NO_ACCESS
    assert "05_grant_acbs_gsystem.sql" in found.message and found.missing_tables == list(queries.ACBS_TABLES)


class Fixed:
    def __init__(self, schema, version, tables):
        self.results = [schema, version, tables]

    def read(self, alias, statements):
        return list(self.results)


@pytest.mark.parametrize(("schema", "version", "status"), [
    ([(1,)], [("V8", "00", "00", "0012")], service.HOSTS_ACBS),
    (None, [("V8", "01", "02", None)], service.HOSTS_ACBS),  # DBA_USERS not granted: the version is enough
    (None, None, service.NOT_ACBS),
    ([(1,)], [], service.NOT_ACBS),
    ([(1,)], [("  ", None, None, None)], service.NOT_ACBS),
])
def test_detection_outcomes(schema, version, status):
    found = service.detect(Fixed(schema, version, [("J_SYSPF",), ("J_SYRB",)]), "X")
    assert found.status == status
    if schema and version and version[0][3]:
        assert found.version == "V8.00.00 build 0012"
        assert "J_SYRL" in found.message  # three tables of Query03 are not granted yet


def test_batch_name_and_run_date_are_checked_before_binding():
    for bad in ("", " ", "A" * 41, "EOD\nX"):
        with pytest.raises(ValueError):
            queries.clean_batch_name(bad)
    assert queries.clean_batch_name("JILL'S EOD  ") == "JILL'S EOD"
    with pytest.raises(ValueError):
        queries.clean_run_date("2026-11-26")
    assert queries.batch_prefix("LX_FEED%") == "LX\\_FEED\\%%"
    assert queries.EOD_RUN_HISTORY.char_binds == ("batch_name", "run_date")


# ------------------------------------------------------------------ the tab's API


def test_status_is_checked_once_then_stored(settings, sessions, make_target):
    acbs = make_target("SYNTHETIC_PDB")
    other = make_target("SYNTHETIC_HEALTHY")
    client, reader = _client(settings, sessions)
    body = client.get(f"/api/v1/databases/{acbs}/acbs", headers=VIEWER).json()
    assert body["status"] == "acbs" and body["show_tab"] and body["version"] == "V8.00.00"
    assert body["detail"] is False and body["error_log"]["path"] is None
    calls = len(reader.calls)
    client.get(f"/api/v1/databases/{acbs}/acbs", headers=VIEWER)
    assert len(reader.calls) == calls  # stored, not read again
    assert client.get(f"/api/v1/databases/{other}/acbs", headers=VIEWER).json()["show_tab"] is False
    with sessions() as session:
        assert {row.status for row in session.scalars(select(AcbsDatabase))} == {"acbs", "not_acbs"}


def test_an_old_check_is_read_again_and_check_again_is_audited(settings, sessions, make_target):
    target = make_target("SYNTHETIC_PDB")
    client, reader = _client(settings, sessions, acbs_detect_hours=1)
    client.get(f"/api/v1/databases/{target}/acbs", headers=VIEWER)
    with sessions.begin() as session:
        session.get(AcbsDatabase, target).checked_at -= timedelta(hours=2)
    calls = len(reader.calls)
    client.get(f"/api/v1/databases/{target}/acbs", headers=VIEWER)
    assert len(reader.calls) == calls + 3
    assert client.post(f"/api/v1/databases/{target}/acbs/check", headers=OPERATOR).status_code == 200
    with sessions() as session:
        assert session.scalar(select(AuditEvent).where(AuditEvent.action == "acbs.check")).outcome == "acbs"


def test_an_unreachable_database_keeps_its_stored_check(settings, sessions, make_target):
    target = make_target("SYNTHETIC_PDB")
    reader = SyntheticReader(today=TODAY)
    client, _ = _client(settings, sessions, reader)
    client.get(f"/api/v1/databases/{target}/acbs", headers=VIEWER)
    reader.unreachable.add("SYNTHETIC_PDB")
    body = client.post(f"/api/v1/databases/{target}/acbs/check", headers=VIEWER).json()
    assert body["status"] == "acbs" and "ORA-12541" in body["check_error"]
    fresh = make_target("SYNTHETIC_ACBS2")
    reader.unreachable.add("SYNTHETIC_ACBS2")
    body = client.get(f"/api/v1/databases/{fresh}/acbs", headers=VIEWER).json()
    assert body["status"] == "unknown" and body["show_tab"] is False and body["check_error"]


def test_the_four_options_read_query01_to_query03(settings, sessions, make_target):
    target = make_target("SYNTHETIC_PDB")
    client, _ = _client(settings, sessions)
    base = f"/api/v1/databases/{target}/acbs"
    batches = client.get(f"{base}/batches", headers=VIEWER).json()
    assert "ACBSSTDEOD" in batches["batches"] and batches["capped"] is False
    dates = client.get(f"{base}/run-dates", params={"batch": "ACBSSTDEOD"}, headers=VIEWER).json()
    assert dates["total"] == 45 and dates["dates"][0]["value"] == "20261125"
    run = client.get(f"{base}/eod-run-history", params={"batch": "ACBSSTDEOD", "run_date": "20261125"}, headers=VIEWER).json()
    assert run["total"] == 10 and run["statuses"] == {"Completed": 9, "ABNORMAL COMPLETION": 1}
    current = client.get(f"{base}/current-eod", params={"batch": "ACBSSTDEOD"}, headers=VIEWER).json()
    assert current["current"] and current["run_date"] == "20261126" and current["running"] == 1


def test_bad_values_are_refused_before_oracle(settings, sessions, make_target):
    target = make_target("SYNTHETIC_PDB")
    client, reader = _client(settings, sessions)
    base = f"/api/v1/databases/{target}/acbs"
    assert client.get(f"{base}/run-dates", params={"batch": "EOD\x01"}, headers=VIEWER).status_code == 422
    assert client.get(f"{base}/eod-run-history", params={"batch": "ACBSSTDEOD", "run_date": "26-11-2026"}, headers=VIEWER).status_code == 422
    assert not reader.calls


def test_a_database_without_acbs_refuses_the_readings(settings, sessions, make_target):
    plain = make_target("SYNTHETIC_HEALTHY")
    nogrant = make_target("ACBS_NOGRANT")
    client, _ = _client(settings, sessions)
    refused = client.get(f"/api/v1/databases/{plain}/acbs/batches", headers=VIEWER)
    assert refused.status_code == 409 and "does not host ACBS" in refused.json()["detail"]
    denied = client.get(f"/api/v1/databases/{nogrant}/acbs/batches", headers=VIEWER)
    assert denied.status_code == 409 and "05_grant_acbs_gsystem.sql" in denied.json()["detail"]
    assert client.get(f"/api/v1/databases/{nogrant}/acbs", headers=VIEWER).json()["show_tab"] is True


def test_download_is_audited(settings, sessions, make_target):
    target = make_target("SYNTHETIC_PDB")
    client, _ = _client(settings, sessions)
    response = client.get(
        f"/api/v1/databases/{target}/acbs/eod-run-history/export",
        params={"batch": "ACBSSTDEOD", "run_date": "20261125", "format": "csv", "sort": "duration", "direction": "desc"},
        headers=VIEWER,
    )
    assert response.status_code == 200 and "EOD_run_ACBSSTDEOD_20261125.csv" in response.headers["content-disposition"]
    assert response.content.decode("utf-8-sig").splitlines()[0].startswith("Seq")
    with sessions() as session:
        event = session.scalar(select(AuditEvent).where(AuditEvent.action == "acbs.export"))
        assert event.principal == "vera" and event.detail["format"] == "csv"


def test_error_log_path_is_admin_only_and_entries_are_trimmed_for_others(settings, sessions, make_target, tmp_path):
    share = tmp_path / "ACBSFILES"
    share.mkdir()
    (share / "X_ERR.LOG").write_text(LOG, encoding="utf-8")
    target = make_target("SYNTHETIC_PDB")
    client, _ = _client(settings, sessions, acbs_error_log_roots=str(share))
    base = f"/api/v1/databases/{target}/acbs"
    path = str(share / "X_ERR.LOG")
    assert client.put(f"{base}/error-log", json={"path": path}, headers=DBA).status_code == 403
    assert client.put(f"{base}/error-log", json={"path": str(tmp_path / "other.log")}, headers=ADMIN).status_code == 422
    saved = client.put(f"{base}/error-log", json={"path": path}, headers=ADMIN).json()
    assert saved["error_log"]["configured"] and saved["error_log"]["path"] == path
    assert client.post(f"{base}/error-log/test", headers=DBA).status_code == 403
    assert client.post(f"{base}/error-log/test", headers=ADMIN).json()["entries_read"] == 1

    params = {"batch": "ACBSSTDEOD", "run_date": "20261125", "seq": "006", "scope": "day"}
    admin = client.get(f"{base}/step-error-log", params=params, headers=ADMIN).json()
    labels = {item["label"] for item in admin["entries"][0]["fields"]} if admin["entries"] else set()
    viewer = client.get(f"{base}/step-error-log", params=params, headers=VIEWER).json()
    assert viewer["log"]["path"] is None and viewer["detail"] is False
    if admin["entries"]:
        assert "OS User" in labels
        assert all(item["label"] not in {"OS User", "Job Number"} for item in viewer["entries"][0]["fields"])
        assert viewer["entries"][0]["text"] == ""
    assert client.get(f"{base}", headers=VIEWER).json()["error_log"] == {
        "configured": True, "path": None, "roots": None, "can_set": False, "changed_by": None,
    }


def test_step_error_log_finds_the_failed_step_by_time(settings, sessions, make_target, tmp_path):
    share = tmp_path / "share"
    share.mkdir()
    # Step 006 of the 20261125 run starts 19:00 plus the five steps before it; write an entry at that time.
    run = service.eod_run_history(SyntheticReader(today=TODAY), "SYNTHETIC_PDB", "ACBSSTDEOD", "20261125")
    failed = next(step for step in run["steps"] if step["runstat"] == "ABNORMAL COMPLETION")
    started = failed["started"]
    stamp = f"Wed Nov 25 {started[11:]} 2026"
    (share / "X_ERR.LOG").write_text(LOG.replace("Thu Nov 26 19:20:10 2026", stamp), encoding="utf-8")
    target = make_target("SYNTHETIC_PDB")
    client, _ = _client(settings, sessions, acbs_error_log_roots=str(share))
    base = f"/api/v1/databases/{target}/acbs"
    client.put(f"{base}/error-log", json={"path": str(share / "X_ERR.LOG")}, headers=ADMIN)
    body = client.get(f"{base}/step-error-log", params={"batch": "ACBSSTDEOD", "run_date": "20261125", "seq": failed["seq"]}, headers=ADMIN).json()
    assert body["total"] == 1 and body["entries"][0]["matches"] == ["ACBSPDU", "PASTDUE", "PAST DUE PROCESSING"]


# ------------------------------------------------------------------ license


def test_an_oracle_only_key_keeps_the_tab_off(settings, sessions, make_target, monkeypatch):
    target = make_target("SYNTHETIC_PDB")
    client, _ = _client(settings, sessions)
    _license(monkeypatch, acbs=None)
    refused = client.get(f"/api/v1/databases/{target}/acbs", headers=VIEWER)
    assert refused.status_code == 403 and "does not include ACBS Sentinel" in refused.json()["detail"]
    assert client.get("/api/v1/databases", headers=VIEWER).status_code == 200


def test_acbs_features_gate_downloads_and_the_error_log(settings, sessions, make_target, monkeypatch):
    target = make_target("SYNTHETIC_PDB")
    client, _ = _client(settings, sessions)
    _license(monkeypatch, acbs=frozenset({"eod_batches"}))
    base = f"/api/v1/databases/{target}/acbs"
    assert client.get(f"{base}/batches", headers=VIEWER).status_code == 200
    export = client.get(f"{base}/eod-run-history/export", params={"batch": "ACBSSTDEOD", "run_date": "20261125"}, headers=VIEWER)
    assert export.status_code == 403 and export.headers["x-sentinel-license"] == "acbs:exports"
    assert client.get(f"{base}/step-error-log", params={"batch": "A", "run_date": "20261125", "seq": "001"}, headers=VIEWER).status_code == 403


def test_an_acbs_only_key_does_not_open_oracle_sentinel(settings, sessions, make_target, monkeypatch):
    target = make_target("SYNTHETIC_PDB")
    client, _ = _client(settings, sessions)
    _license(monkeypatch, oracle=None, acbs=frozenset({ALL}))
    assert client.get(f"/api/v1/databases/{target}/acbs", headers=VIEWER).status_code == 403
