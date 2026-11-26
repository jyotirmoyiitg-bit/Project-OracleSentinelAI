"""ACBS Sentinel's side of the license: the endpoint dependencies and the License API.

The key itself is checked in license_keys.py, which is the same file as Oracle Sentinel's. The check is always on the
product acbs_sentinel, so a key without it keeps these pages off also when this router is mounted inside Oracle Sentinel.
There, Oracle Sentinel's own license source on app.state is used, read from the same key.
"""

import logging
from pathlib import Path
from typing import Any, Protocol

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.params import Depends as DependsParam

from acbs_sentinel.license_keys import ACBS_SENTINEL, FEATURES, PRODUCT_NAMES, LicenseSource, LicenseState
from acbs_sentinel.settings import APP_ROOT, Settings

logger = logging.getLogger(__name__)


class StateSource(Protocol):
    from_setting: bool

    def state(self) -> LicenseState: ...


def source_for(settings: Settings) -> LicenseSource:
    path = Path(settings.license_file or "sentinel.license")
    if not path.is_absolute():
        path = (APP_ROOT / path).resolve()
    return LicenseSource(settings.license_key, path)


def configure(app: FastAPI, settings: Settings) -> LicenseSource:
    source = source_for(settings)
    app.state.license_source = source
    logger.info("License: %s (%s)", source.state().message, source.state().source)
    return source


def state_of(request: Request) -> Any:
    source = getattr(request.app.state, "license_source", None)
    if source is None or not callable(getattr(source, "state", None)):
        return LicenseState("missing", "No license key is installed.")
    return source.state()


def refusal(state: Any, feature: str | None) -> str:
    if not state.allows(ACBS_SENTINEL):
        reason = state.message if not state.valid else f"The license key does not include {PRODUCT_NAMES[ACBS_SENTINEL]}."
        return f"Not licensed: {reason}"
    return f"Not licensed: the license key does not include {FEATURES[ACBS_SENTINEL].get(feature or '', feature)}."


def licensed(feature: str | None = None) -> DependsParam:
    """An endpoint dependency: ACBS Sentinel itself (feature None) or one of its features must be licensed."""
    if feature is not None and feature not in FEATURES[ACBS_SENTINEL]:
        raise ValueError(f"Unknown ACBS Sentinel feature {feature}")

    def check(request: Request) -> None:
        state = state_of(request)
        if not state.allows(ACBS_SENTINEL, feature):
            raise HTTPException(status_code=403, detail=refusal(state, feature), headers={"X-Sentinel-License": feature or "product"})

    return Depends(check)


def payload(request: Request) -> dict[str, Any]:
    source = getattr(request.app.state, "license_source", None)
    from_setting = bool(getattr(source, "from_setting", False))
    return {**state_of(request).public(), "product": ACBS_SENTINEL, "can_install": source is not None and not from_setting,
            "set_in_env": from_setting}
