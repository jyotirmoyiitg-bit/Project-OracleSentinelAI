"""Phase 33: the portal default look is a stored setting, saved from the portal and sent with the session."""

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from sentinel.api.v1.auth import _session_payload
from sentinel.config.settings import Settings
from sentinel.config.store import CONFIG_SECTIONS, LOCKED_KEYS
from sentinel.persistence.models import AppConfig, AuditEvent
from tests.api.test_config import _client

ADMIN = {"X-Sentinel-Role": "admin", "X-Sentinel-Principal": "sentinel"}


def test_the_default_look_is_sentinel_light_and_only_two_looks_exist() -> None:
    assert Settings().portal_look == "sentinel_light"
    assert Settings(portal_look="operator_console").portal_look == "operator_console"
    with pytest.raises(ValidationError):
        Settings(portal_look="control_room")


def test_the_look_is_an_editable_portal_setting() -> None:
    assert ("Portal", ("portal_look",)) in CONFIG_SECTIONS
    assert "portal_look" not in LOCKED_KEYS


def test_the_session_carries_the_look_before_and_after_sign_in() -> None:
    settings = Settings(portal_look="operator_console", auth_required=True)
    assert _session_payload(settings, None)["look"] == "operator_console"


def test_an_administrator_saves_the_look_and_every_session_sees_it(settings, sessions) -> None:
    client = _client(settings, sessions)
    try:
        before = client.get("/api/v1/auth/session").json()
        denied = client.put(
            "/api/v1/admin/config/portal_look", json={"value": "operator_console"},
            headers={"X-Sentinel-Role": "operator", "X-Sentinel-Principal": "olga"},
        )
        unknown = client.put("/api/v1/admin/config/portal_look", json={"value": "control_room"}, headers=ADMIN)
        saved = client.put("/api/v1/admin/config/portal_look", json={"value": "operator_console"}, headers=ADMIN)
        after = client.get("/api/v1/auth/session").json()
        listed = client.get("/api/v1/admin/config", headers=ADMIN).json()["items"]
    finally:
        client.__exit__(None, None, None)
    assert before["look"] == "sentinel_light"
    assert denied.status_code == 403
    assert unknown.status_code == 400
    assert saved.status_code == 200 and saved.json()["value"] == "operator_console"
    assert after["look"] == "operator_console"
    row = next(item for item in listed if item["key"] == "portal_look")
    assert row["section"] == "Portal" and row["editable"] is True
    with sessions.begin() as session:
        stored = session.get(AppConfig, "portal_look")
        audit = session.scalar(select(AuditEvent).where(AuditEvent.action == "config.update", AuditEvent.target == "portal_look", AuditEvent.outcome == "updated"))
    assert stored is not None and stored.value == "operator_console"
    assert audit is not None and audit.principal == "sentinel"
