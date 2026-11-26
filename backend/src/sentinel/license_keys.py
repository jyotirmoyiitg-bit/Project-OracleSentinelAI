"""Signed license keys shared by Oracle Sentinel and ACBS Sentinel.

This file is kept identical in both apps:
  backend/src/sentinel/license_keys.py
  ACBSEOD/backend/src/acbs_sentinel/license_keys.py
It imports nothing from either app, so either copy can check a key on its own.

A key is one line:  OSK1.<key id>.<payload>.<signature>
  payload    base64url of a JSON object (see LicenseState)
  signature  base64url Ed25519 signature of "OSK1.<key id>.<payload>"
The apps hold only public keys, so they can check a key but cannot make one. Keys are made with
licensing/issue_license.py and the private key kept by the issuer.
"""

from __future__ import annotations

import base64
import binascii
import json
import os
import threading
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

KEY_PREFIX = "OSK1"
ALL = "*"
KEY_TEXT_CAP = 8192

ORACLE_SENTINEL = "oracle_sentinel"
ACBS_SENTINEL = "acbs_sentinel"

# Feature groups a key can switch on, per product. The product alone gives its core: for Oracle Sentinel the fleet,
# database overview and events, admin and audit; for ACBS Sentinel the database registration and Connection page.
# "*" in a key means every feature, including ones added later.
FEATURES: dict[str, dict[str, str]] = {
    ORACLE_SENTINEL: {
        "graphdb": "GraphDB, WaitDB, SessionDB, MemoryDB, StorageDB, ParameterDB, AlertDB and graph history",
        "incidents": "Alert evaluation, incidents and notifications",
        "compliance": "Compliance checks and forecasting",
        "knowledge": "Knowledge library and search",
        "copilot": "Copilot chat (fleet, database and incident)",
        "agents": "Agents, evidence snapshots and findings",
        "operations": "Proposals and privileged operations",
    },
    ACBS_SENTINEL: {
        "eod_batches": "EOD Batches: batch list, run dates, EOD run history and Current EOD",
        "exports": "CSV, Excel and PDF downloads of an EOD run",
        "error_log": "LANSA error log (x_Err.log) for a step",
    },
}
PRODUCT_NAMES = {ORACLE_SENTINEL: "Oracle Sentinel", ACBS_SENTINEL: "ACBS Sentinel"}

# Public keys that sign license keys, by key id. Replace or add a key here (in both copies) to rotate the signer.
PUBLIC_KEYS: dict[str, str] = {
    "k1": "XuZGVpitMAGe2B5ixphtWTpHZccIS7qDPaS6_trHxZg",
}


def _b64decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def signed_part(key_id: str, payload: str) -> bytes:
    return f"{KEY_PREFIX}.{key_id}.{payload}".encode("ascii")


@dataclass(frozen=True)
class LicenseState:
    """What a key allows today. status is valid, expired, not_yet_valid, missing or invalid."""

    status: str
    message: str
    key_id: str = ""
    license_id: str = ""
    customer: str = ""
    edition: str = ""
    trial: bool = False
    issued: str = ""
    starts: str = ""
    expires: str = ""
    days_left: int | None = None
    products: dict[str, frozenset[str]] = field(default_factory=dict)
    source: str = ""

    @property
    def valid(self) -> bool:
        return self.status == "valid"

    def allows(self, product: str, feature: str | None = None) -> bool:
        if not self.valid or product not in self.products:
            return False
        if feature is None:
            return True
        granted = self.products[product]
        return ALL in granted or feature in granted

    def features(self, product: str) -> list[str]:
        """The feature names this key switches on for a product, with "*" spelled out."""
        if not self.allows(product):
            return []
        granted = self.products[product]
        return sorted(FEATURES.get(product, {})) if ALL in granted else sorted(granted & set(FEATURES.get(product, {})))

    def public(self) -> dict[str, Any]:
        """The state as the portals show it. The key text itself is never returned."""
        return {
            "status": self.status,
            "valid": self.valid,
            "message": self.message,
            "license_id": self.license_id,
            "customer": self.customer,
            "edition": self.edition,
            "trial": self.trial,
            "issued": self.issued,
            "starts": self.starts,
            "expires": self.expires or None,
            "days_left": self.days_left,
            "source": self.source,
            "products": {
                product: {
                    "name": PRODUCT_NAMES[product],
                    "licensed": self.allows(product),
                    "all_features": self.allows(product) and ALL in self.products.get(product, frozenset()),
                    "features": {name: self.allows(product, name) for name in FEATURES[product]},
                    "feature_labels": FEATURES[product],
                }
                for product in FEATURES
            },
        }


def _date(value: Any, label: str) -> date | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise TypeError(f"{label} is not a date")
    return date.fromisoformat(value)


def check_key(text: str, today: date | None = None, public_keys: dict[str, str] | None = None) -> LicenseState:
    """Check a key's signature and dates. Never raises: a bad key comes back as status invalid."""
    keys = PUBLIC_KEYS if public_keys is None else public_keys
    compact = "".join((text or "").split())
    if not compact:
        return LicenseState("missing", "No license key is installed.")
    if len(compact) > KEY_TEXT_CAP:
        return LicenseState("invalid", "The license key is too long.")
    parts = compact.split(".")
    if len(parts) != 4 or parts[0] != KEY_PREFIX:
        return LicenseState("invalid", "This is not an Oracle Sentinel license key.")
    _prefix, key_id, payload_text, signature_text = parts
    public = keys.get(key_id)
    if not public:
        return LicenseState("invalid", "The license key was signed by a key this version does not know.", key_id=key_id)
    try:
        verifier = Ed25519PublicKey.from_public_bytes(_b64decode(public))
        verifier.verify(_b64decode(signature_text), signed_part(key_id, payload_text))
    except (InvalidSignature, ValueError, binascii.Error):
        return LicenseState("invalid", "The license key's signature does not match. It may have been changed or mistyped.", key_id=key_id)
    try:
        payload = json.loads(_b64decode(payload_text))
        if not isinstance(payload, dict):
            raise TypeError("payload")
        raw_products = payload.get("products")
        if not isinstance(raw_products, dict):
            raise TypeError("products")
        products = {
            name: frozenset(str(item) for item in granted)
            for name, granted in raw_products.items()
            if name in FEATURES and isinstance(granted, list)
        }
        issued = _date(payload.get("issued"), "issued")
        starts = _date(payload.get("starts"), "starts")
        expires = _date(payload.get("expires"), "expires")
    except (ValueError, TypeError, binascii.Error, UnicodeDecodeError):
        return LicenseState("invalid", "The license key is signed but its contents cannot be read.", key_id=key_id)

    today = today or date.today()
    days_left = (expires - today).days + 1 if expires else None
    base = LicenseState(
        "valid", "",
        key_id=key_id,
        license_id=str(payload.get("id") or ""),
        customer=str(payload.get("customer") or ""),
        edition=str(payload.get("edition") or ""),
        trial=payload.get("trial") is True,
        issued=issued.isoformat() if issued else "",
        starts=starts.isoformat() if starts else "",
        expires=expires.isoformat() if expires else "",
        days_left=days_left,
        products=products,
    )
    if starts and today < starts:
        return replace(base, status="not_yet_valid", message=f"The license starts on {starts.isoformat()}.")
    if expires and today > expires:
        kind = "trial" if base.trial else "license"
        return replace(base, status="expired", message=f"The {kind} ended on {expires.isoformat()}.", days_left=0)
    if not products:
        return replace(base, status="invalid", message="The license key does not include Oracle Sentinel or ACBS Sentinel.")
    names = " and ".join(PRODUCT_NAMES[name] for name in FEATURES if name in products)
    until = f" until {expires.isoformat()}" if expires else ", with no end date"
    return replace(base, message=f"{'Trial of' if base.trial else 'Licensed for'} {names}{until}.")


class LicenseSource:
    """Where an app reads its key: the LICENSE_KEY setting if given, else the license file.

    The file is read again when it changes, and the dates are checked on every call, so an installed key or an
    expiry takes effect without a restart.
    """

    def __init__(self, key_text: str = "", path: str | Path | None = None, public_keys: dict[str, str] | None = None) -> None:
        self.key_text = (key_text or "").strip()
        self.path = Path(path) if path else None
        self.public_keys = public_keys
        self._lock = threading.Lock()
        self._cached: tuple[tuple[str, date], LicenseState] | None = None

    @property
    def from_setting(self) -> bool:
        return bool(self.key_text)

    def _file_text(self) -> str:
        # The file is a few hundred bytes, so it is read on every call; only the signature check is cached.
        if self.path is None:
            return ""
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                return handle.read(KEY_TEXT_CAP * 2)
        except (OSError, UnicodeDecodeError):
            return ""

    def state(self, today: date | None = None) -> LicenseState:
        today = today or date.today()
        with self._lock:
            if self.from_setting:
                text, source = self.key_text, "LICENSE_KEY setting"
            else:
                text, source = self._file_text(), str(self.path) if self.path else ""
            if self._cached is None or self._cached[0] != (text, today):
                self._cached = ((text, today), replace(check_key(text, today, self.public_keys), source=source))
            return self._cached[1]

    def install(self, text: str, today: date | None = None) -> LicenseState:
        """Check a key and, if it is valid, write it to the license file. A bad key leaves the file as it was."""
        if self.from_setting:
            raise PermissionError("The key is set by LICENSE_KEY in .env. Change it there.")
        if self.path is None:
            raise PermissionError("No license file is configured.")
        compact = "".join((text or "").split())
        state = check_key(compact, today, self.public_keys)
        if not state.valid:
            return state
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(self.path.name + ".tmp")
        temporary.write_text(compact + "\n", encoding="utf-8")
        os.replace(temporary, self.path)
        return self.state(today)
