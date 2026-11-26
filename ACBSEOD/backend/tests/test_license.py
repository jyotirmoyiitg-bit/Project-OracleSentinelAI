"""License gate in ACBS Sentinel: no key, an Oracle-only key, an ACBS-only key, a feature mix, installing, and mounting
inside another app whose license source is used instead."""

import json
from datetime import date, timedelta
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI
from fastapi.testclient import TestClient

from acbs_sentinel import license_keys
from acbs_sentinel.api import router
from acbs_sentinel.factory import create_app
from acbs_sentinel.license_keys import ACBS_SENTINEL, ALL, ORACLE_SENTINEL, LicenseSource, b64encode, signed_part
from acbs_sentinel.settings import Settings
from acbs_sentinel.store import Store
from acbs_sentinel.synthetic import SyntheticGateway

pytestmark = pytest.mark.real_license
PRIVATE = Ed25519PrivateKey.generate()
PUBLIC = {"t1": b64encode(PRIVATE.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw))}


def make_key(products, expires=None, trial=False):
    payload = {"id": "L-2", "customer": "Bank", "edition": "Test", "trial": trial, "issued": "2026-11-25",
               "expires": expires, "products": products}
    body = b64encode(json.dumps(payload).encode())
    return f"OSK1.t1.{body}.{b64encode(PRIVATE.sign(signed_part('t1', body)))}"


@pytest.fixture(autouse=True)
def known_signer(monkeypatch):
    monkeypatch.setattr(license_keys, "PUBLIC_KEYS", PUBLIC)


def client_with(tmp_path: Path, key: str | None = None) -> TestClient:
    path = tmp_path / "sentinel.license"
    if key:
        path.write_text(key, encoding="utf-8")
    settings = Settings(_env_file=None, database_url=f"sqlite:///{(tmp_path / 'acbs.db').as_posix()}", license_file=str(path))
    return TestClient(create_app(settings, SyntheticGateway(["ACBSDEMO"], today=date(2026, 11, 24))))


def register(client: TestClient) -> str:
    response = client.post("/api/v1/databases", json={"tns_alias": "ACBSDEMO", "display_name": "ACBS demo", "environment": "dev"})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_without_a_key_only_health_and_license_work(tmp_path):
    client = client_with(tmp_path)
    assert client.get("/api/v1/health").status_code == 200
    status = client.get("/api/v1/license").json()
    assert status["status"] == "missing" and status["can_install"] is True
    refused = client.get("/api/v1/databases")
    assert refused.status_code == 403 and refused.headers["x-sentinel-license"] == "product"


def test_oracle_only_key_keeps_acbs_sentinel_off(tmp_path):
    client = client_with(tmp_path, make_key({ORACLE_SENTINEL: [ALL]}))
    detail = client.get("/api/v1/databases").json()["detail"]
    assert detail == "Not licensed: The license key does not include ACBS Sentinel."
    assert client.get("/api/v1/license").json()["products"][ACBS_SENTINEL]["licensed"] is False


def test_acbs_only_key_runs_every_page(tmp_path):
    client = client_with(tmp_path, make_key({ACBS_SENTINEL: [ALL]}))
    database = register(client)
    assert client.get(f"/api/v1/databases/{database}/acbs/batches").status_code == 200
    export = client.get(f"/api/v1/databases/{database}/acbs/eod-run-history/export",
                        params={"batch": "ACBSSTDEOD", "run_date": "20261124", "format": "csv"})
    assert export.status_code != 403


def test_feature_mix_locks_the_rest(tmp_path):
    client = client_with(tmp_path, make_key({ACBS_SENTINEL: ["eod_batches"]}))
    database = register(client)
    assert client.get(f"/api/v1/databases/{database}/acbs/batches").status_code == 200
    export = client.get(f"/api/v1/databases/{database}/acbs/eod-run-history/export",
                        params={"batch": "ACBSSTDEOD", "run_date": "20261124", "format": "csv"})
    assert export.status_code == 403 and export.headers["x-sentinel-license"] == "exports"
    log = client.get(f"/api/v1/databases/{database}/acbs/step-error-log",
                     params={"batch": "ACBSSTDEOD", "run_date": "20261124", "seq": "001"})
    assert log.status_code == 403 and "LANSA error log" in log.json()["detail"]


def test_expired_trial_locks(tmp_path):
    ended = (date.today() - timedelta(days=1)).isoformat()
    client = client_with(tmp_path, make_key({ACBS_SENTINEL: [ALL]}, expires=ended, trial=True))
    assert client.get("/api/v1/license").json()["status"] == "expired"
    assert "trial ended" in client.get("/api/v1/databases").json()["detail"]


def test_install_unlocks_and_bad_key_is_refused(tmp_path):
    client = client_with(tmp_path)
    assert client.put("/api/v1/license", json={"key": "OSK1.t1.wrong.signature"}).status_code == 422
    installed = client.put("/api/v1/license", json={"key": make_key({ACBS_SENTINEL: [ALL]})})
    assert installed.status_code == 200 and installed.json()["valid"] is True
    assert client.get("/api/v1/databases").status_code == 200


def test_mounted_in_another_app_uses_that_apps_license(tmp_path):
    """As an Oracle Sentinel tab: the host's license source decides, and a key without acbs_sentinel keeps it off."""
    host = FastAPI()
    host.state.store = Store(f"sqlite:///{(tmp_path / 'host.db').as_posix()}")
    host.state.settings = Settings(_env_file=None)
    host.state.gateway = SyntheticGateway(["ACBSDEMO"])
    host.include_router(router)
    path = tmp_path / "host.license"
    host.state.license_source = LicenseSource("", path)
    path.write_text(make_key({ORACLE_SENTINEL: [ALL]}), encoding="utf-8")
    client = TestClient(host)
    assert client.get("/api/v1/databases").status_code == 403
    path.write_text(make_key({ORACLE_SENTINEL: [ALL], ACBS_SENTINEL: [ALL]}), encoding="utf-8")
    assert client.get("/api/v1/databases").status_code == 200
