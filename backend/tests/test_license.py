"""License keys: signature and dates, the router gate per feature, the License API, background jobs, and the shared copy."""

import json
from datetime import date
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from sentinel import license_keys, licensing
from sentinel.license_keys import ACBS_SENTINEL, ALL, ORACLE_SENTINEL, LicenseSource, b64encode, check_key, signed_part
from sentinel.main import create_app

pytestmark = pytest.mark.real_license
REPO = Path(__file__).resolve().parents[2]
PRIVATE = Ed25519PrivateKey.generate()
PUBLIC = {"t1": b64encode(PRIVATE.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw))}
TODAY = date(2026, 11, 25)
ADMIN = {"X-Sentinel-Role": "admin", "X-Sentinel-Principal": "tester"}


def make_key(products, expires=None, trial=False, starts=None, key_id="t1", signer=PRIVATE):
    payload = {"id": "L-1", "customer": "Bank", "edition": "Test", "trial": trial, "issued": "2026-11-25",
               "starts": starts, "expires": expires, "products": products}
    body = b64encode(json.dumps(payload).encode())
    return f"OSK1.{key_id}.{body}.{b64encode(signer.sign(signed_part(key_id, body)))}"


FULL = {ORACLE_SENTINEL: [ALL], ACBS_SENTINEL: [ALL]}
ORACLE_ONLY = {ORACLE_SENTINEL: [ALL]}
ACBS_ONLY = {ACBS_SENTINEL: [ALL]}


@pytest.fixture
def known_signer(monkeypatch):
    monkeypatch.setattr(license_keys, "PUBLIC_KEYS", PUBLIC)


def test_full_key_allows_both_products_and_every_feature():
    state = check_key(make_key(FULL), TODAY, PUBLIC)
    assert state.valid and state.allows(ORACLE_SENTINEL, "copilot") and state.allows(ACBS_SENTINEL, "error_log")
    assert state.features(ORACLE_SENTINEL) == sorted(license_keys.FEATURES[ORACLE_SENTINEL])
    assert state.days_left is None


def test_oracle_only_key_keeps_acbs_off_and_acbs_only_keeps_oracle_off():
    oracle = check_key(make_key(ORACLE_ONLY), TODAY, PUBLIC)
    assert oracle.allows(ORACLE_SENTINEL, "graphdb") and not oracle.allows(ACBS_SENTINEL)
    assert not oracle.allows(ACBS_SENTINEL, "eod_batches")
    acbs = check_key(make_key(ACBS_ONLY), TODAY, PUBLIC)
    assert acbs.allows(ACBS_SENTINEL, "eod_batches") and not acbs.allows(ORACLE_SENTINEL)


def test_feature_list_limits_a_product():
    state = check_key(make_key({ORACLE_SENTINEL: ["graphdb", "incidents"]}), TODAY, PUBLIC)
    assert state.allows(ORACLE_SENTINEL) and state.allows(ORACLE_SENTINEL, "graphdb")
    assert not state.allows(ORACLE_SENTINEL, "copilot")
    assert state.public()["products"][ORACLE_SENTINEL]["features"]["agents"] is False


def test_trial_counts_down_and_ends():
    key = make_key(FULL, expires="2026-12-24", trial=True)
    first = check_key(key, TODAY, PUBLIC)
    assert first.valid and first.trial and first.days_left == 30
    assert check_key(key, date(2026, 12, 24), PUBLIC).days_left == 1
    ended = check_key(key, date(2026, 12, 25), PUBLIC)
    assert ended.status == "expired" and not ended.allows(ORACLE_SENTINEL) and "trial ended" in ended.message


def test_not_yet_started():
    assert check_key(make_key(FULL, starts="2026-12-01"), TODAY, PUBLIC).status == "not_yet_valid"


@pytest.mark.parametrize("change", ["payload", "signer", "key id", "shape", "empty"])
def test_changed_or_foreign_keys_are_refused(change):
    key = make_key(ORACLE_ONLY)
    if change == "payload":
        parts = key.split(".")
        parts[2] = b64encode(json.dumps({"products": FULL, "expires": None}).encode())
        key = ".".join(parts)
    elif change == "signer":
        key = make_key(FULL, signer=Ed25519PrivateKey.generate())
    elif change == "key id":
        key = make_key(FULL, key_id="zz")
    elif change == "shape":
        key = "hello.world"
    else:
        key = "  "
    state = check_key(key, TODAY, PUBLIC)
    assert not state.valid and not state.allows(ORACLE_SENTINEL)
    assert state.status == ("missing" if change == "empty" else "invalid")


def test_key_pasted_with_line_breaks_still_checks():
    key = make_key(FULL)
    wrapped = "\n".join(key[index:index + 60] for index in range(0, len(key), 60))
    assert check_key(f"  {wrapped}\r\n", TODAY, PUBLIC).valid


def test_source_reads_file_again_after_change_and_install_refuses_bad_keys(tmp_path):
    path = tmp_path / "sentinel.license"
    source = LicenseSource("", path, PUBLIC)
    assert source.state(TODAY).status == "missing"
    assert source.install("OSK1.t1.bad.key", TODAY).status == "invalid"
    assert not path.exists()
    assert source.install(make_key(ORACLE_ONLY), TODAY).allows(ORACLE_SENTINEL)
    path.write_text(make_key(ACBS_ONLY) + "\n\n", encoding="utf-8")
    assert source.state(TODAY).allows(ACBS_SENTINEL) and not source.state(TODAY).allows(ORACLE_SENTINEL)


def test_key_from_setting_wins_and_cannot_be_replaced(tmp_path):
    source = LicenseSource(make_key(FULL), tmp_path / "x.license", PUBLIC)
    assert source.state(TODAY).source == "LICENSE_KEY setting"
    with pytest.raises(PermissionError):
        source.install(make_key(ORACLE_ONLY), TODAY)


def client_with(settings, tmp_path, key=None):
    path = tmp_path / "sentinel.license"
    if key:
        path.write_text(key, encoding="utf-8")
    app = create_app(settings.model_copy(update={"license_file": str(path), "license_key": ""}))
    return TestClient(app)


def test_api_locks_everything_but_license_without_a_key(settings, sessions, tmp_path, known_signer):
    with client_with(settings, tmp_path) as client:
        refused = client.get("/api/v1/databases")
        assert refused.status_code == 403 and refused.json()["detail"].startswith("Not licensed")
        assert refused.headers["x-sentinel-license"] == "product"
        status = client.get("/api/v1/license").json()
        assert status["status"] == "missing" and status["products"][ORACLE_SENTINEL]["licensed"] is False
        assert client.get("/health/live").status_code == 200


def test_acbs_only_key_keeps_oracle_sentinel_locked(settings, sessions, tmp_path, known_signer):
    with client_with(settings, tmp_path, make_key(ACBS_ONLY)) as client:
        detail = client.get("/api/v1/databases").json()["detail"]
        assert "does not include Oracle Sentinel" in detail


def test_feature_gate_per_router(settings, sessions, tmp_path, known_signer):
    with client_with(settings, tmp_path, make_key({ORACLE_SENTINEL: ["graphdb"]})) as client:
        assert client.get("/api/v1/databases").status_code == 200
        assert client.get("/api/v1/graph").status_code != 403
        for path in ("/api/v1/incidents", "/api/v1/knowledge/documents", "/api/v1/agents/runs", "/api/v1/operations/proposals"):
            response = client.get(path)
            assert response.status_code == 403, path
            assert response.headers["x-sentinel-license"] != "product"


def test_install_through_api_unlocks_without_restart(settings, sessions, tmp_path, known_signer):
    with client_with(settings, tmp_path) as client:
        bad = client.put("/api/v1/license", json={"key": "OSK1.t1.not.signed"}, headers=ADMIN)
        assert bad.status_code == 422
        good = client.put("/api/v1/license", json={"key": make_key(ORACLE_ONLY)}, headers=ADMIN)
        assert good.status_code == 200 and good.json()["products"][ORACLE_SENTINEL]["licensed"] is True
        assert client.get("/api/v1/databases").status_code == 200
        assert (tmp_path / "sentinel.license").exists()


def test_background_jobs_follow_the_license(tmp_path, known_signer, monkeypatch):
    source = LicenseSource("", tmp_path / "sentinel.license", PUBLIC)
    monkeypatch.setattr(licensing, "_current", source)
    assert not licensing.allows()
    source.install(make_key({ORACLE_SENTINEL: ["graphdb"]}))
    assert licensing.allows() and licensing.allows("graphdb") and not licensing.allows("agents")


def test_both_apps_hold_the_same_key_checker():
    oracle_copy = REPO / "backend" / "src" / "sentinel" / "license_keys.py"
    acbs_copy = REPO / "ACBSEOD" / "backend" / "src" / "acbs_sentinel" / "license_keys.py"
    if not acbs_copy.exists():
        pytest.skip("ACBS Sentinel is not in this checkout")
    assert oracle_copy.read_bytes() == acbs_copy.read_bytes()
    for name in ("license.tsx", "license.css"):
        assert (REPO / "frontend" / "src" / name).read_bytes() == (REPO / "ACBSEOD" / "frontend" / "src" / name).read_bytes(), name


def test_viewer_cannot_install(settings, sessions, tmp_path, known_signer):
    with client_with(settings, tmp_path) as client:
        refused = client.put("/api/v1/license", json={"key": make_key(FULL)}, headers={"X-Sentinel-Role": "viewer"})
        assert refused.status_code == 403
        assert client.get("/api/v1/license", headers={"X-Sentinel-Role": "viewer"}).json()["can_install"] is False