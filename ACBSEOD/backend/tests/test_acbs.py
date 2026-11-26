import sqlite3
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from acbs_sentinel import errorlog, exports, queries, service
from acbs_sentinel.factory import create_app
from acbs_sentinel.oracle import OracleGateway, ReadingError
from acbs_sentinel.secrets import encrypt_password, resolve_password
from acbs_sentinel.settings import Settings
from acbs_sentinel.store import Store
from acbs_sentinel.synthetic import SyntheticGateway


@pytest.fixture
def gateway() -> SyntheticGateway:
    return SyntheticGateway(["ACBSDEMO", "MY19C"], today=date(2026, 11, 24))


@pytest.fixture
def client(tmp_path: Path, gateway: SyntheticGateway) -> TestClient:
    settings = Settings(_env_file=None, database_url=f"sqlite:///{(tmp_path / 'acbs.db').as_posix()}")
    return TestClient(create_app(settings, gateway))


def register(client: TestClient, alias: str = "ACBSDEMO") -> dict:
    response = client.post("/api/v1/databases", json={"tns_alias": alias, "display_name": "ACBS demo", "environment": "dev"})
    assert response.status_code == 201, response.text
    return response.json()


# Statements


def test_every_statement_is_a_single_select() -> None:
    for statement in queries.ALL_STATEMENTS:
        code = queries._code(statement.sql)
        assert code.startswith("SELECT")
        assert ";" not in code


def test_query01_and_query02_keep_the_given_shape() -> None:
    assert "SELECT DISTINCT J_RRGI FROM BSDTADLS.J_SYRB" in queries._code(queries.LIST_BATCHES.sql)
    code = queries._code(queries.LIST_RUN_DATES.sql)
    assert "SELECT DISTINCT J_DYA8 FROM BSDTADLS.J_SYRB WHERE J_RRGI LIKE :BATCH_PREFIX" in code
    assert queries.LIST_RUN_DATES.binds == ("batch_prefix",)
    assert queries.LIST_BATCHES.account == queries.LIST_RUN_DATES.account == "acbs"
    assert queries.DATABASE_IDENTITY.account == "monitor"


def test_batch_name_is_bound_with_like_characters_taken_literally() -> None:
    assert queries.batch_prefix("ACBSSTDEOD") == "ACBSSTDEOD%"
    assert queries.batch_prefix("LX_FEED") == "LX\\_FEED%"
    assert queries.clean_batch_name("ACBSSTDEOD   ") == "ACBSSTDEOD"
    assert queries.clean_batch_name("JILL'S EOD") == "JILL'S EOD"
    assert queries.batch_prefix("JILL'S EOD") == "JILL'S EOD%"
    for bad in ["", "   ", "A\nB", "A\x00B", "ÉOD", "x" * 41]:
        with pytest.raises(ValueError):
            queries.clean_batch_name(bad)


def test_oracle_gateway_refuses_wrong_account_or_binds() -> None:
    oracle = OracleGateway(Settings(_env_file=None, acbs_password="x"))
    with pytest.raises(ReadingError, match="runs as the acbs account"):
        oracle.read("MY19C", "monitor", [(queries.LIST_BATCHES, {})])
    with pytest.raises(ReadingError, match="takes the binds"):
        oracle.read("MY19C", "acbs", [(queries.LIST_RUN_DATES, {})])


def test_missing_password_is_named_without_connecting() -> None:
    oracle = OracleGateway(Settings(_env_file=None, acbs_password=""))
    with pytest.raises(ReadingError, match="ACBS_PASSWORD is not set"):
        oracle.read("MY19C", "acbs", [(queries.LIST_BATCHES, {})])


def test_encrypted_password_is_resolved() -> None:
    from cryptography.fernet import Fernet

    key = Fernet.generate_key().decode()
    token = encrypt_password("s3cret-pass", key)
    assert resolve_password(token, key, "ACBS_PASSWORD") == "s3cret-pass"
    assert resolve_password("plain", "", "ACBS_PASSWORD") == "plain"


# Readings


def test_batches_are_trimmed_and_sorted(gateway: SyntheticGateway) -> None:
    result = service.list_batches(gateway, "ACBSDEMO")
    assert result["batches"][:2] == ["ACBSINTACR", "ACBSMTHEND"]
    assert all(name == name.rstrip() for name in result["batches"])
    assert result["capped"] is False


def test_run_dates_for_one_batch_newest_first(gateway: SyntheticGateway) -> None:
    result = service.list_run_dates(gateway, "ACBSDEMO", "ACBSSTDEOD")
    assert gateway.calls[-1][3] == {"batch_prefix": "ACBSSTDEOD%"}
    assert result["total"] == 45
    assert result["latest"] == "20261123"
    assert result["dates"][0]["date"] == "2026-11-23"
    values = [item["value"] for item in result["dates"]]
    assert values == sorted(values, reverse=True)


def test_run_date_values_of_each_type() -> None:
    assert service.run_date_value(datetime(2026, 11, 21)) == {"value": "2026-11-21", "date": "2026-11-21"}
    assert service.run_date_value(datetime(2026, 11, 21, 18, 30)) == {"value": "2026-11-21 18:30:00", "date": "2026-11-21"}
    assert service.run_date_value(Decimal(20261121)) == {"value": "20261121", "date": "2026-11-21"}
    assert service.run_date_value("21-NOV-26 ") == {"value": "21-NOV-26", "date": None}


def test_connection_check_reports_both_accounts(gateway: SyntheticGateway) -> None:
    check = service.check_connection(gateway, "ACBSDEMO", "GSYSTEM", "ACBSUSER")
    assert check.monitor.status == check.acbs.status == "connected"
    assert check.identity["container"] == "ACBSPDB"
    assert check.acbs.details["write_grants"] == 0
    gateway.failing = {"acbs"}
    check = service.check_connection(gateway, "ACBSDEMO", "GSYSTEM", "ACBSUSER")
    assert check.can_register and check.acbs.status == "failed"


# API


def test_register_list_and_read(client: TestClient) -> None:
    aliases = client.get("/api/v1/databases/tns-aliases").json()["items"]
    assert {"name": "ACBSDEMO", "registered": False} in aliases
    database = register(client)
    assert database["container"] == "ACBSPDB" and database["acbs_status"] == "connected"
    assert client.get("/api/v1/databases").json()["total"] == 1
    assert client.post("/api/v1/databases", json={"tns_alias": "acbsdemo", "display_name": "x"}).status_code == 409

    batches = client.get(f"/api/v1/databases/{database['id']}/acbs/batches").json()
    assert "ACBSSTDEOD" in batches["batches"]
    dates = client.get(f"/api/v1/databases/{database['id']}/acbs/run-dates", params={"batch": "ACBSSTDEOD"}).json()
    assert dates["batch"] == "ACBSSTDEOD" and dates["total"] == 45


def test_bad_batch_name_is_refused_before_oracle(client: TestClient, gateway: SyntheticGateway) -> None:
    database = register(client)
    calls = len(gateway.calls)
    response = client.get(f"/api/v1/databases/{database['id']}/acbs/run-dates", params={"batch": "A\nB"})
    assert response.status_code == 422
    assert len(gateway.calls) == calls


def test_alias_must_come_from_tnsnames(client: TestClient) -> None:
    response = client.post("/api/v1/databases", json={"tns_alias": "NOT_THERE", "display_name": "x"})
    assert response.status_code == 422


def test_registration_needs_the_monitoring_account(client: TestClient, gateway: SyntheticGateway) -> None:
    gateway.failing = {"monitor"}
    response = client.post("/api/v1/databases", json={"tns_alias": "ACBSDEMO", "display_name": "x"})
    assert response.status_code == 422
    assert "monitoring account could not connect" in response.json()["detail"]


def test_failed_acbs_reading_is_a_502_with_the_oracle_message(client: TestClient, gateway: SyntheticGateway) -> None:
    database = register(client)
    gateway.failing = {"acbs"}
    response = client.get(f"/api/v1/databases/{database['id']}/acbs/batches")
    assert response.status_code == 502
    assert "ORA-01017" in response.json()["detail"]


def test_recheck_and_delete(client: TestClient) -> None:
    database = register(client)
    assert client.post(f"/api/v1/databases/{database['id']}/check").json()["check"]["can_register"] is True
    assert client.delete(f"/api/v1/databases/{database['id']}").status_code == 204
    assert client.get(f"/api/v1/databases/{database['id']}").status_code == 404


# Query03


def test_query03_keeps_the_given_shape_with_both_values_bound_as_char() -> None:
    code = queries._code(queries.EOD_RUN_HISTORY.sql)
    assert "WHERE J_RRGI = :BATCH_NAME AND J_DYA8 = :RUN_DATE" in code
    assert "'ACBSEOD'" not in code and "'20210710'" not in code
    assert queries.EOD_RUN_HISTORY.char_binds == ("batch_name", "run_date")
    assert "C.J_NADI = 'T0590'" in code


def test_run_date_must_be_yyyymmdd() -> None:
    assert queries.clean_run_date(" 20210710 ") == "20210710"
    for bad in ["", "2021-07-10", "2021071", "20210710'", "abcdefgh"]:
        with pytest.raises(ValueError):
            queries.clean_run_date(bad)


def test_eod_run_history_for_a_batch_and_date(gateway: SyntheticGateway) -> None:
    result = service.eod_run_history(gateway, "ACBSDEMO", "ACBSSTDEOD", "20261123")
    assert gateway.calls[-1][3] == {"batch_name": "ACBSSTDEOD", "run_date": "20261123"}
    assert result["total"] == 10
    first = result["steps"][0]
    assert first["seq"] == "001" and first["stepname"] == "PRE-EOD CHECKS" and first["runstat"] == "Completed"
    assert result["statuses"] == {"Completed": 10}
    assert result["first_started"].startswith("2026-11-23 19:00")
    assert result["elapsed"] == result["steps"][-1]["elapsed"]
    assert result["span"] is not None and result["running"] == 0


def test_eod_run_history_for_a_date_the_batch_did_not_run(gateway: SyntheticGateway) -> None:
    assert service.eod_run_history(gateway, "ACBSDEMO", "ACBSSTDEOD", "20200101")["total"] == 0


def test_eod_run_history_api(client: TestClient, gateway: SyntheticGateway) -> None:
    database = register(client)
    url = f"/api/v1/databases/{database['id']}/acbs/eod-run-history"
    body = client.get(url, params={"batch": "ACBSSTDEOD", "run_date": "20261123"}).json()
    assert body["total"] == 10 and body["batch"] == "ACBSSTDEOD"
    calls = len(gateway.calls)
    assert client.get(url, params={"batch": "ACBSSTDEOD", "run_date": "2026-11-23"}).status_code == 422
    assert len(gateway.calls) == calls


# Downloads


def _export(client: TestClient, database_id: str, fmt: str, **extra: str):
    params = {"batch": "ACBSSTDEOD", "run_date": "20261123", "format": fmt, **extra}
    return client.get(f"/api/v1/databases/{database_id}/acbs/eod-run-history/export", params=params)


def test_csv_download_has_every_column_and_step(client: TestClient) -> None:
    database = register(client)
    response = _export(client, database["id"], "csv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert 'filename="EOD_run_ACBSSTDEOD_20261123.csv"' in response.headers["content-disposition"]
    text = response.content.decode("utf-8-sig")
    lines = text.strip().splitlines()
    assert lines[0] == "Seq,Step,Seq no.,Step name,Run process,Run function,Status,Started,Ended,Duration,Elapsed"
    assert len(lines) == 11 and lines[1].startswith("001,000000010,4001,PRE-EOD CHECKS")


def test_downloads_follow_the_order_on_the_page(client: TestClient) -> None:
    database = register(client)
    run_order = _export(client, database["id"], "csv").content.decode("utf-8-sig").splitlines()[1:]
    longest = _export(client, database["id"], "csv", sort="duration", direction="desc").content.decode("utf-8-sig").splitlines()[1:]
    durations = [exports.duration_seconds(line.split(",")[9]) for line in longest]
    assert durations == sorted(durations, reverse=True)
    assert sorted(run_order) == sorted(longest)


def test_excel_download_is_a_workbook_with_the_grid(client: TestClient) -> None:
    import io
    import zipfile

    database = register(client)
    response = _export(client, database["id"], "xlsx")
    assert response.headers["content-type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert {"[Content_Types].xml", "xl/workbook.xml", "xl/worksheets/sheet1.xml", "xl/styles.xml"} <= set(archive.namelist())
        sheet = archive.read("xl/worksheets/sheet1.xml").decode()
    assert "PRE-EOD CHECKS" in sheet and "ROLL BUSINESS DATE" in sheet and "Step name" in sheet
    assert 'state="frozen"' in sheet and "<autoFilter" in sheet


def test_pdf_download_opens_with_the_steps(client: TestClient) -> None:
    import pymupdf

    database = register(client)
    response = _export(client, database["id"], "pdf")
    assert response.content.startswith(b"%PDF")
    with pymupdf.open(stream=response.content, filetype="pdf") as document:
        text = "".join(page.get_text() for page in document)
        assert document[0].rect.width > document[0].rect.height  # landscape
    assert "List EOD Run History" in text and "PRE-EOD CHECKS" in text and "ROLL BUSINESS DATE" in text
    assert "Page 1 of 1" in text


def test_pdf_repeats_the_heading_on_every_page() -> None:
    import pymupdf

    step = {"seq": "001", "step": "000000010", "sequence_number": 1, "stepname": "A STEP", "runprocess": "P", "runfunction": "F",
            "runstat": "COMPLETED NORMALLY", "started": "2026-11-23 19:00:00", "ended": "2026-11-23 19:00:05",
            "duration": "00:00:05", "elapsed": "00:00:05"}
    data = exports.to_pdf([dict(step, seq=f"{n:03d}") for n in range(1, 120)], "List EOD Run History", "X on 20261123", [("Steps", "119")])
    with pymupdf.open(stream=data, filetype="pdf") as document:
        assert document.page_count >= 3
        assert all("STEP NAME" in page.get_text() for page in document)


def test_bad_download_format_is_refused(client: TestClient) -> None:
    database = register(client)
    assert _export(client, database["id"], "docx").status_code == 422
    assert _export(client, database["id"], "csv", sort="name").status_code == 422


# Current EOD


def test_current_eod_uses_the_database_date(gateway: SyntheticGateway) -> None:
    result = service.current_eod(gateway, "ACBSDEMO", "ACBSSTDEOD")
    today_call, run_call = gateway.calls[-2:]
    assert today_call[2] == "database_today"
    assert run_call[2] == "query03_eod_run_history"
    assert run_call[3] == {"batch_name": "ACBSSTDEOD", "run_date": "20261124"}
    assert result["run_date"] == "20261124" and result["current"] is True
    assert result["database_time"] == "2026-11-24 19:30:00"
    assert result["total"] == 8 and result["running"] == 1
    assert result["steps"][-1]["ended"] is None and result["steps"][-1]["runstat"] == "RUNNING"


def test_current_eod_with_no_run_today(gateway: SyntheticGateway) -> None:
    result = service.current_eod(gateway, "ACBSDEMO", "LXGLPOST")
    assert result["total"] == 0 and result["run_date"] == "20261124"


def test_current_eod_api(client: TestClient, gateway: SyntheticGateway) -> None:
    database = register(client)
    body = client.get(f"/api/v1/databases/{database['id']}/acbs/current-eod", params={"batch": "ACBSSTDEOD"}).json()
    assert body["run_date"] == "20261124" and body["running"] == 1
    calls = len(gateway.calls)
    assert client.get(f"/api/v1/databases/{database['id']}/acbs/current-eod", params={"batch": "A\nB"}).status_code == 422
    assert len(gateway.calls) == calls


# The LANSA error log on the app server


LOG = """\
2026/11/24 18:58:10 ACBSPRE  CHKOPEN  Online sessions closed
2026/11/24 19:20:03 LXGLPST  GLPOST   *** Fatal error in GL POSTING
    Message : Record lock on LX_GL_HDR
    Program : LXGLPST
2026/11/24 19:21:40 ACBSFEE  FEEACR   Warning: fee table cached
2026/11/24 20:01:15 LXGLPST  GLPOST   Waiting on lock LX_GL_HDR
2026/11/24 23:59:00 ACBSRPT  RPTGEN   Report run finished
"""


def log_client(tmp_path: Path, gateway: SyntheticGateway) -> tuple[TestClient, Path]:
    share = tmp_path / "share"
    share.mkdir()
    log = share / "x_Err.log"
    log.write_text(LOG, encoding="utf-8")
    settings = Settings(
        _env_file=None, database_url=f"sqlite:///{(tmp_path / 'acbs.db').as_posix()}", error_log_roots=str(share),
    )
    return TestClient(create_app(settings, gateway)), log


def test_error_log_path_must_be_a_log_file_under_an_allowed_folder() -> None:
    roots = errorlog.parse_roots(r"\\APPSRV01\ACBSLogs; D:\LANSA\Logs\ ")
    assert roots == [r"\\APPSRV01\ACBSLogs", r"D:\LANSA\Logs"]
    assert errorlog.clean_path(r"\\appsrv01\acbslogs\x_Err.log", roots) == r"\\appsrv01\acbslogs\x_Err.log"
    assert errorlog.clean_path(r"D:\LANSA\Logs\run\x_err.LOG", roots) == r"D:\LANSA\Logs\run\x_err.LOG"
    assert errorlog.clean_path("  ", roots) == ""
    for bad in [
        r"D:\LANSA\Logs\..\Secret\a.log",  # climbs out of the folder
        r"\\APPSRV01\ACBSLogsX\x_Err.log",  # a folder that only starts the same
        r"\\APPSRV01\ACBSLogs\x_Err.txt",
        r"x_Err.log",
        r"\\APPSRV01\ACBSLogs" + "\\a\nb.log",
        r"\\APPSRV02\ACBSLogs\x_Err.log",
    ]:
        with pytest.raises(ValueError):
            errorlog.clean_path(bad, roots)
    with pytest.raises(ValueError, match="ERROR_LOG_ROOTS"):
        errorlog.clean_path(r"\\APPSRV01\ACBSLogs\x_Err.log", [])


def test_timestamps_of_common_shapes() -> None:
    def at(line: str, order: str = "dmy") -> str | None:
        stamp = errorlog.find_stamp(line)
        value = errorlog.stamp_time(stamp, order) if stamp else None
        return value.isoformat(sep=" ") if value else None

    assert at("2021-07-10 21:15:03.123 error") == "2021-07-10 21:15:03"
    assert at("[2021/07/10 21:15] x") == "2021-07-10 21:15:00"
    assert at("Date: 10/07/2021 Time: 21:15:03 x") == "2021-07-10 21:15:03"
    assert at("10/07/2021 21:15:03", "mdy") == "2021-10-07 21:15:03"
    assert at("7/10/2021 9:15:03 PM", "mdy") == "2021-07-10 21:15:03"
    assert at("20210710 211503 job") == "2021-07-10 21:15:03"
    assert at("    Message : posting date 2021-07-10 00:00:00 in a message, far from the start of the line") is None
    assert at("no time here") is None


def test_day_and_month_order_is_read_from_the_log() -> None:
    entries, order, _ = errorlog.split_entries("05/07/2021 10:00:00 a\n25/07/2021 10:00:00 b\n", "mdy")
    assert order == "dmy" and entries[0].at == datetime(2021, 7, 5, 10, 0)
    entries, order, _ = errorlog.split_entries("07/05/2021 10:00:00 a\n07/25/2021 10:00:00 b\n", "dmy")
    assert order == "mdy" and entries[0].at == datetime(2021, 7, 5, 10, 0)


def test_entries_of_a_step_are_those_written_while_it_ran(tmp_path: Path) -> None:
    log = tmp_path / "x_Err.log"
    log.write_text(LOG, encoding="utf-8")
    tail = errorlog.read_tail(str(log), 10 * 1024 * 1024)
    step = {"runprocess": "LXGLPST", "runfunction": "GLPOST", "stepname": "GL POSTING",
            "started": "2026-11-24 19:05:00", "ended": "2026-11-24 19:20:30"}
    result = errorlog.entries_for_step(tail, step, 5, "dmy")
    assert [entry["at"] for entry in result["entries"]] == ["2026-11-24 19:20:03", "2026-11-24 19:21:40"]
    first = result["entries"][0]
    assert first["matches"] == ["LXGLPST", "GLPOST", "GL POSTING"] and "Record lock" in first["text"]
    assert result["entries"][1]["matches"] == []
    assert result["window"] == {
        "from": "2026-11-24 19:00:00", "to": "2026-11-24 19:25:30", "margin_minutes": 5, "whole_day": False, "step_ended": True,
        "ends_at": "step end",
    }
    # A step without an end gave way to the next step of the run: the window ends at that start.
    failed = {**step, "ended": None}
    following = errorlog.next_start(failed, [failed, {"started": "2026-11-24 19:21:00"}, {"started": "2026-11-24 19:50:00"}])
    stopped = errorlog.entries_for_step(tail, failed, 0, "dmy", following=following)
    assert stopped["window"]["to"] == "2026-11-24 19:21:00" and stopped["window"]["ends_at"] == "next step start"
    assert [entry["at"] for entry in stopped["entries"]] == ["2026-11-24 19:20:03"]
    # The last step of the run, without an end: up to midnight of its day.
    last = errorlog.entries_for_step(tail, failed, 0, "dmy")
    assert last["window"]["to"] == "2026-11-24 23:59:59" and last["window"]["ends_at"] == "end of day" and last["total"] == 4
    # Whole day: every entry of the day the step started, the morning ones too.
    day = errorlog.entries_for_step(tail, step, 5, "dmy", whole_day=True)
    assert day["window"]["from"] == "2026-11-24 00:00:00" and day["total"] == 5 and day["window"]["margin_minutes"] == 0


def test_only_the_end_of_a_large_log_is_read(tmp_path: Path) -> None:
    log = tmp_path / "x_Err.log"
    log.write_bytes(("2026/11/24 10:00:00 old line\n" * 2000 + LOG).encode("utf-8"))
    tail = errorlog.read_tail(str(log), 400)
    assert tail.start > 0 and tail.text.startswith("2026/")  # the line cut in half is dropped
    assert "23:59:00" in tail.text
    step = {"started": "2026-11-24 09:00:00", "ended": "2026-11-24 19:30:00", "stepname": "X"}
    assert errorlog.entries_for_step(tail, step, 0, "dmy")["window_before_part_read"] is True


def test_log_in_utf16_or_windows_1252_is_read(tmp_path: Path) -> None:
    wide = tmp_path / "a.log"
    wide.write_bytes(b"\xff\xfe" + "2026/11/24 19:20:03 Fatal\n".encode("utf-16-le"))
    assert errorlog.read_tail(str(wide), 1000).text.startswith("2026/11/24 19:20:03 Fatal")
    ansi = tmp_path / "b.log"
    ansi.write_bytes("2026/11/24 19:20:03 \u00e9chec \u00a3\n".encode("cp1252"))
    assert errorlog.read_tail(str(ansi), 1000).encoding == "windows-1252"


def test_missing_log_is_a_clear_error(tmp_path: Path) -> None:
    with pytest.raises(errorlog.ErrorLogError, match="was not found"):
        errorlog.read_tail(str(tmp_path / "none.log"), 100)


def test_error_log_api(tmp_path: Path, gateway: SyntheticGateway) -> None:
    client, log = log_client(tmp_path, gateway)
    database = register(client)
    base = f"/api/v1/databases/{database['id']}"
    assert client.get("/api/v1/health").json()["error_log"]["roots"] == [str(log.parent)]
    params = {"batch": "ACBSSTDEOD", "run_date": "20261124", "seq": "008"}
    assert client.get(f"{base}/acbs/step-error-log", params=params).status_code == 409  # not set yet
    assert client.put(f"{base}/error-log", json={"path": str(tmp_path / "x_Err.log")}).status_code == 422  # outside the share
    saved = client.put(f"{base}/error-log", json={"path": str(log)}).json()
    assert saved["error_log_path"] == str(log)
    test = client.post(f"{base}/error-log/test").json()
    assert test["entries_read"] == 5 and test["whole_file"] is True and test["last_entry_at"] == "2026-11-24 23:59:00"

    # Today's run: step 8, GL POSTING, has started and has no end.
    body = client.get(f"{base}/acbs/step-error-log", params=params).json()
    assert body["step"]["stepname"] == "GL POSTING" and body["window"]["ends_at"] == "end of day"
    whole = client.get(f"{base}/acbs/step-error-log", params={**params, "scope": "day"}).json()
    assert whole["window"]["whole_day"] is True and whole["total"] == 5
    assert client.get(f"{base}/acbs/step-error-log", params={**params, "scope": "week"}).status_code == 422
    assert any("LXGLPST" in entry["matches"] for entry in body["entries"])
    assert body["log"]["path"] == str(log)
    assert client.get(f"{base}/acbs/step-error-log", params={**params, "seq": "099"}).status_code == 404
    assert client.get(f"{base}/acbs/step-error-log", params={**params, "seq": "0\n8"}).status_code == 422

    log.unlink()
    assert client.post(f"{base}/error-log/test").status_code == 502
    assert client.put(f"{base}/error-log", json={"path": ""}).json()["error_log_path"] == ""


def test_saved_path_is_refused_once_its_folder_is_no_longer_allowed(tmp_path: Path, gateway: SyntheticGateway) -> None:
    client, log = log_client(tmp_path, gateway)
    database = register(client)
    client.put(f"/api/v1/databases/{database['id']}/error-log", json={"path": str(log)})
    settings = Settings(_env_file=None, database_url=f"sqlite:///{(tmp_path / 'acbs.db').as_posix()}", error_log_roots=r"\\OTHER\share")
    other = TestClient(create_app(settings, gateway))
    response = other.post(f"/api/v1/databases/{database['id']}/error-log/test")
    assert response.status_code == 409 and "no longer allowed" in response.json()["detail"]


def test_store_made_before_the_error_log_gets_the_column(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE acbs_databases (id VARCHAR(36) PRIMARY KEY, display_name VARCHAR(255))")
    Store(f"sqlite:///{path.as_posix()}")
    with sqlite3.connect(path) as connection:
        assert "error_log_path" in {row[1] for row in connection.execute("PRAGMA table_info(acbs_databases)")}


LANSA_LOG = """\
==============================================================================
Thu Nov 19 23:54:18 2026
Version 15.0.0 Build 4403 Windows 10 Professional Edition Release 2009 (10.0.0.0 Build 26200)
---LANSA Installation/Upgrade 15.0.0 Build: 4403 (11/19/2026 11:28:07 PM)
---EPC (19-11-2026 23:41:00)
Message : [Oracle][ODBC][Ora]ORA-12514: TNS:listener does not currently know of service requested in connect descriptor

SQL Error Code : 12514
Routine : sSetDriverConnectReturnCodes
Job Number:  OS User : batchuser
ODBA=N MODE=B PART=DLS DBID=DEMO TPTH=F:\\Temp\\
ROOT=F:\\LANSA\\x_win95
==============================================================================
Tue Nov 24 12:31:56 2026
Version 15.0.0 Build 4403
---EPC (19-11-2026 23:41:00)
Process : J$BATCHCTL
   Batch Processing Control System
Function : J$C0073
   Index Rate Change Processing
Statement : 197
Message : (0042) - Unable to load/locate OBJECT ACCESS MODULE (OAM) FNPJCF.
OS Error Message : not connected
Routine : pfnLoadObject
Job Number: 032324 OS User : batchuser
ODBA=N PROC=J$BATCHCTL FUNC=J$C0351 MODE=B
ROOT=F:\\LANSA\\x_win95
"""


def test_lansa_entries_split_at_the_separator_lines(tmp_path: Path) -> None:
    entries, order, _ = errorlog.split_entries(LANSA_LOG, "dmy")
    # The build dates inside an entry do not start new entries.
    assert [entry.at for entry in entries] == [datetime(2026, 11, 19, 23, 54, 18), datetime(2026, 11, 24, 12, 31, 56)]
    assert order == "ymd"
    fields = {field["label"]: field for field in errorlog.entry_fields(entries[1].text)}
    assert fields["Process"]["value"] == "J$BATCHCTL" and fields["Process"]["note"] == "Batch Processing Control System"
    assert fields["Function"]["value"] == "J$C0073" and fields["Function"]["note"] == "Index Rate Change Processing"
    assert fields["Message"]["value"].startswith("(0042) - Unable to load/locate")
    assert fields["Job Number"]["value"] == "032324" and fields["OS User"]["value"] == "batchuser"
    assert "ROOT" not in fields and "ODBA=N PROC" not in fields and "Version 15.0.0 Build 4403" not in str(fields)
    first = {field["label"]: field["value"] for field in errorlog.entry_fields(entries[0].text)}
    assert first["SQL Error Code"] == "12514" and first["Job Number"] == ""

    log = tmp_path / "X_ERR.LOG"
    log.write_text(LANSA_LOG, encoding="ascii")
    tail = errorlog.read_tail(str(log), 1024 * 1024)
    step = {"runprocess": "J$BATCHCTL", "runfunction": "J$C0073", "stepname": "INDEX RATE CHANGE",
            "started": "2026-11-24 12:30:00", "ended": "2026-11-24 12:31:58"}
    result = errorlog.entries_for_step(tail, step, 2, "dmy")
    assert result["total"] == 1 and result["entries"][0]["matches"] == ["J$BATCHCTL", "J$C0073", "INDEX RATE CHANGE"]
