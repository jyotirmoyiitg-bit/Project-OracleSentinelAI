"""Oracle Sentinel's side of the license: the router dependencies, the background-job check and the License API.

The key itself is checked in license_keys.py, which ACBS Sentinel shares unchanged.
"""

import logging
import uuid
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.params import Depends as DependsParam
from pydantic import BaseModel, Field

from sentinel.auth.rbac import PermissionDenied, require
from sentinel.config.settings import Settings
from sentinel.knowledge.acl import Caller, caller_from_headers
from sentinel.license_keys import ACBS_SENTINEL, FEATURES, ORACLE_SENTINEL, PRODUCT_NAMES, LicenseSource, LicenseState
from sentinel.observability.audit import record_action

logger = logging.getLogger(__name__)
REPO_ROOT = Path(__file__).resolve().parents[3]

# The source the background jobs read. The app sets it at start; until then nothing is licensed.
_current: LicenseSource | None = None


def source_for(settings: Settings) -> LicenseSource:
    path = Path(settings.license_file or "sentinel.license")
    if not path.is_absolute():
        path = (REPO_ROOT / path).resolve()
    return LicenseSource(settings.license_key, path)


def configure(app: FastAPI, settings: Settings) -> LicenseSource:
    global _current
    source = source_for(settings)
    app.state.license_source = source
    _current = source
    return source


def current_state() -> LicenseState:
    if _current is None:
        return LicenseState("missing", "No license key is installed.")
    return _current.state()


def allows(feature: str | None = None) -> bool:
    """For background jobs: does the installed key allow Oracle Sentinel, or one of its features, today?"""
    return current_state().allows(ORACLE_SENTINEL, feature)


def _state(request: Request) -> LicenseState:
    source = getattr(request.app.state, "license_source", None)
    return source.state() if isinstance(source, LicenseSource) else LicenseState("missing", "No license key is installed.")


def refusal(state: LicenseState, feature: str | None) -> str:
    if not state.allows(ORACLE_SENTINEL):
        reason = state.message if not state.valid else f"The license key does not include {PRODUCT_NAMES[ORACLE_SENTINEL]}."
        return f"Not licensed: {reason}"
    label = FEATURES[ORACLE_SENTINEL].get(feature or "", feature or "")
    return f"Not licensed: the license key does not include {label}."


def licensed(feature: str | None = None) -> DependsParam:
    """A router dependency: Oracle Sentinel itself (feature None) or one feature must be licensed."""
    if feature is not None and feature not in FEATURES[ORACLE_SENTINEL]:
        raise ValueError(f"Unknown Oracle Sentinel feature {feature}")

    def check(request: Request) -> None:
        state = _state(request)
        if not state.allows(ORACLE_SENTINEL, feature):
            raise HTTPException(status_code=403, detail=refusal(state, feature), headers={"X-Sentinel-License": feature or "product"})

    dependency: DependsParam = Depends(check)
    return dependency


def acbs_refusal(state: LicenseState, feature: str | None) -> str:
    if not state.allows(ACBS_SENTINEL):
        reason = state.message if not state.valid else f"The license key does not include {PRODUCT_NAMES[ACBS_SENTINEL]}."
        return f"Not licensed: {reason}"
    label = FEATURES[ACBS_SENTINEL].get(feature or "", feature or "")
    return f"Not licensed: the license key does not include {label}."


def acbs_licensed(feature: str | None = None) -> DependsParam:
    """The ACBS EOD tab (Phase 31): ACBS Sentinel (feature None) or one of its features must be licensed too.

    An Oracle-only key keeps the tab off, so ACBS stays disabled even though it now runs inside Oracle Sentinel.
    """
    if feature is not None and feature not in FEATURES[ACBS_SENTINEL]:
        raise ValueError(f"Unknown ACBS Sentinel feature {feature}")

    def check(request: Request) -> None:
        state = _state(request)
        if not state.allows(ACBS_SENTINEL, feature):
            raise HTTPException(
                status_code=403, detail=acbs_refusal(state, feature), headers={"X-Sentinel-License": f"acbs:{feature or 'product'}"},
            )

    dependency: DependsParam = Depends(check)
    return dependency


router = APIRouter(prefix="/api/v1/license", tags=["license"])


class LicenseKeyBody(BaseModel):
    key: str = Field(min_length=10, max_length=8192)


def _caller(request: Request) -> Caller:
    existing = getattr(request.state, "caller", None)
    if isinstance(existing, Caller):
        return existing
    try:
        return caller_from_headers(request.headers.get("X-Sentinel-Role"), request.headers.get("X-Sentinel-Principal"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _can_install(caller: Caller) -> bool:
    try:
        require(caller, "config.write")
    except PermissionDenied:
        return False
    return True


def _payload(request: Request, caller: Caller) -> dict[str, Any]:
    source = request.app.state.license_source
    return {
        **_state(request).public(),
        "product": ORACLE_SENTINEL,
        "can_install": _can_install(caller) and not source.from_setting,
        "set_in_env": source.from_setting,
    }


@router.get("")
def license_status(request: Request, caller: Annotated[Caller, Depends(_caller)]) -> dict[str, Any]:
    """Every signed-in role may read what is licensed, so the portal can show or lock its sections."""
    return _payload(request, caller)


@router.put("")
def install_license(body: LicenseKeyBody, request: Request, caller: Annotated[Caller, Depends(_caller)]) -> dict[str, Any]:
    try:
        require(caller, "config.write")
    except PermissionDenied as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    source: LicenseSource = request.app.state.license_source
    try:
        state = source.install(body.key)
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    factory = getattr(request.app.state, "session_factory", None)
    if factory is not None:
        try:
            with factory.begin() as session:
                record_action(
                    session, caller.principal, "license.install", "license", "success" if state.valid else "refused",
                    {"license_id": state.license_id, "status": state.status, "edition": state.edition,
                     "expires": state.expires or None, "products": sorted(state.products)},
                    str(uuid.uuid4()),
                )
        except Exception:  # the key is already checked; a failed audit write is logged, not fatal
            logger.exception("license audit write failed")
    if not state.valid:
        raise HTTPException(status_code=422, detail=state.message)
    logger.info("license installed: %s", state.message)
    return _payload(request, caller)
