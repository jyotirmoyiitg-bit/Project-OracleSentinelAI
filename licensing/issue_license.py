"""Make and inspect license keys for Oracle Sentinel and ACBS Sentinel. Keep this tool and the private key with the issuer.

  init      make the signing key pair (once). Prints the public key for PUBLIC_KEYS in both license_keys.py copies.
  issue     make a license key from a preset, with optional trial days, end date and feature lists.
  inspect   check a key with the public keys the apps hold, and show what it allows.

Presets:
  full     both products, every feature
  oracle   Oracle Sentinel, every feature. ACBS Sentinel stays off, also once it runs inside Oracle Sentinel
  acbs     ACBS Sentinel, every feature. Oracle Sentinel stays off
  trial    both products, every feature, 30 days

Examples (PowerShell, from the repository folder):
  .venv\\Scripts\\python.exe licensing\\issue_license.py issue --preset full --customer "Bank A" --out BankA.license
  .venv\\Scripts\\python.exe licensing\\issue_license.py issue --preset oracle --customer "Bank B" --days 365
  .venv\\Scripts\\python.exe licensing\\issue_license.py issue --preset trial --customer "Bank C"
  .venv\\Scripts\\python.exe licensing\\issue_license.py issue --preset full --customer "Bank D" --oracle-features graphdb,incidents
  .venv\\Scripts\\python.exe licensing\\issue_license.py inspect BankA.license
"""

from __future__ import annotations

import argparse
import getpass
import importlib.util
import json
import sys
import uuid
from datetime import date, timedelta
from pathlib import Path
from types import ModuleType

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

REPO = Path(__file__).resolve().parents[1]
DEFAULT_HOME = Path.home() / ".sentinel-licensing"
DEFAULT_PRIVATE_KEY = DEFAULT_HOME / "signing_key.pem"
COPIES = (
    REPO / "backend" / "src" / "sentinel" / "license_keys.py",
    REPO / "ACBSEOD" / "backend" / "src" / "acbs_sentinel" / "license_keys.py",
)


def load_keys_module() -> ModuleType:
    """The apps' own key checker, so a key is inspected exactly as the apps will check it."""
    for path in COPIES:
        if path.exists():
            spec = importlib.util.spec_from_file_location("license_keys", path)
            if spec and spec.loader:
                module = importlib.util.module_from_spec(spec)
                sys.modules["license_keys"] = module
                spec.loader.exec_module(module)
                return module
    raise SystemExit("license_keys.py was not found in either app.")


keys = load_keys_module()

PRESETS: dict[str, dict[str, object]] = {
    "full": {"edition": "Full", "products": {keys.ORACLE_SENTINEL: [keys.ALL], keys.ACBS_SENTINEL: [keys.ALL]}},
    "oracle": {"edition": "Oracle Sentinel", "products": {keys.ORACLE_SENTINEL: [keys.ALL]}},
    "acbs": {"edition": "ACBS Sentinel", "products": {keys.ACBS_SENTINEL: [keys.ALL]}},
    "trial": {"edition": "Trial", "products": {keys.ORACLE_SENTINEL: [keys.ALL], keys.ACBS_SENTINEL: [keys.ALL]}, "trial_days": 30},
}


def _feature_list(product: str, text: str) -> list[str]:
    names = [part.strip() for part in text.split(",") if part.strip()]
    if names == [keys.ALL]:
        return names
    unknown = sorted(set(names) - set(keys.FEATURES[product]))
    if unknown:
        raise SystemExit(f"Unknown {product} features: {', '.join(unknown)}. Known: {', '.join(keys.FEATURES[product])}, or *")
    return sorted(set(names))


def build_payload(args: argparse.Namespace, today: date) -> dict[str, object]:
    preset = PRESETS[args.preset]
    products = {name: list(granted) for name, granted in preset["products"].items()}  # type: ignore[union-attr]
    if args.oracle_features is not None:
        products[keys.ORACLE_SENTINEL] = _feature_list(keys.ORACLE_SENTINEL, args.oracle_features)
    if args.acbs_features is not None:
        products[keys.ACBS_SENTINEL] = _feature_list(keys.ACBS_SENTINEL, args.acbs_features)
    products = {name: granted for name, granted in products.items() if granted}
    if not products:
        raise SystemExit("The key would switch on nothing.")
    custom = args.oracle_features is not None or args.acbs_features is not None
    trial_days = args.trial_days if args.trial_days is not None else preset.get("trial_days")
    starts = date.fromisoformat(args.starts) if args.starts else today
    expires: date | None = None
    if args.expires:
        expires = date.fromisoformat(args.expires)
    elif trial_days:
        expires = starts + timedelta(days=int(trial_days) - 1)  # type: ignore[call-overload]
    elif args.days:
        expires = starts + timedelta(days=args.days - 1)
    if expires and expires < starts:
        raise SystemExit("The end date is before the start date.")
    edition = "Custom" if custom else str(preset["edition"])
    if trial_days and edition != "Trial":
        edition = f"{edition} trial"
    return {
        "id": str(uuid.uuid4()),
        "customer": args.customer,
        "edition": args.edition or edition,
        "trial": bool(trial_days),
        "issued": today.isoformat(),
        "starts": starts.isoformat(),
        "expires": expires.isoformat() if expires else None,
        "products": products,
    }


def sign(payload: dict[str, object], private_key: Ed25519PrivateKey, key_id: str) -> str:
    body = keys.b64encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signature = private_key.sign(keys.signed_part(key_id, body))
    return f"{keys.KEY_PREFIX}.{key_id}.{body}.{keys.b64encode(signature)}"


def load_private_key(path: Path) -> Ed25519PrivateKey:
    data = path.read_bytes()
    try:
        key = serialization.load_pem_private_key(data, password=None)
    except TypeError:
        key = serialization.load_pem_private_key(data, password=getpass.getpass("Signing key passphrase: ").encode("utf-8"))
    if not isinstance(key, Ed25519PrivateKey):
        raise SystemExit("The signing key is not an Ed25519 key.")
    return key


def public_text(key: Ed25519PrivateKey) -> str:
    raw = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return keys.b64encode(raw)


def cmd_init(args: argparse.Namespace) -> None:
    path = Path(args.private_key)
    if path.exists():
        raise SystemExit(f"{path} already exists. Move it away first; keys signed by it would stop working if it were replaced.")
    key = Ed25519PrivateKey.generate()
    if args.protect:
        first = getpass.getpass("New passphrase: ")
        if first != getpass.getpass("Repeat passphrase: ") or not first:
            raise SystemExit("The passphrases differ or are empty.")
        encryption: serialization.KeySerializationEncryption = serialization.BestAvailableEncryption(first.encode("utf-8"))
    else:
        encryption = serialization.NoEncryption()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, encryption))
    print(f"Signing key written to {path}. Back it up and keep it out of the repository.")
    print(f'Public key for PUBLIC_KEYS["{args.key_id}"] in both license_keys.py copies:')
    print(public_text(key))


def cmd_issue(args: argparse.Namespace) -> None:
    key = load_private_key(Path(args.private_key))
    if public_text(key) != keys.PUBLIC_KEYS.get(args.key_id):
        raise SystemExit(f'This signing key does not match PUBLIC_KEYS["{args.key_id}"] in license_keys.py, so the apps would refuse its keys.')
    payload = build_payload(args, date.today())
    text = sign(payload, key, args.key_id)
    state = keys.check_key(text)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
        print(f"License key written to {args.out}")
    else:
        print(text)
    describe(state, sys.stderr if not args.out else sys.stdout)


def describe(state: object, stream: object = sys.stdout) -> None:
    info = state.public()  # type: ignore[attr-defined]
    lines = [
        f"Status:   {info['status']} - {info['message']}",
        f"Customer: {info['customer'] or '-'}    Edition: {info['edition'] or '-'}    Id: {info['license_id'] or '-'}",
        f"Dates:    issued {info['issued'] or '-'}, starts {info['starts'] or '-'}, ends {info['expires'] or 'never'}"
        + (f" ({info['days_left']} days left)" if info["days_left"] is not None and info["valid"] else ""),
    ]
    for product in info["products"].values():
        on = [name for name, allowed in product["features"].items() if allowed]
        lines.append(f"{product['name']:16}{'ON ' if product['licensed'] else 'OFF'}  {'all features' if product['all_features'] else ', '.join(on) or '-'}")
    print("\n".join(lines), file=stream)  # type: ignore[call-overload]


def cmd_inspect(args: argparse.Namespace) -> None:
    source = Path(args.key)
    text = source.read_text(encoding="utf-8") if source.exists() else args.key
    describe(keys.check_key(text))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--private-key", default=str(DEFAULT_PRIVATE_KEY), help=f"signing key file (default {DEFAULT_PRIVATE_KEY})")
    parser.add_argument("--key-id", default="k1", help="id of the signing key in PUBLIC_KEYS (default k1)")
    commands = parser.add_subparsers(dest="command", required=True)

    init = commands.add_parser("init", help="make the signing key pair")
    init.add_argument("--protect", action="store_true", help="protect the private key with a passphrase")
    init.set_defaults(run=cmd_init)

    issue = commands.add_parser("issue", help="make a license key")
    issue.add_argument("--preset", choices=sorted(PRESETS), required=True)
    issue.add_argument("--customer", required=True)
    issue.add_argument("--edition", help="name shown on the License page (default from the preset)")
    issue.add_argument("--trial-days", type=int, help="make it a trial that ends after this many days (trial preset: 30)")
    issue.add_argument("--days", type=int, help="ends after this many days (not a trial)")
    issue.add_argument("--expires", help="last day the key works, YYYY-MM-DD")
    issue.add_argument("--starts", help="first day the key works, YYYY-MM-DD (default today)")
    issue.add_argument("--oracle-features", help=f"comma list or * ({', '.join(keys.FEATURES[keys.ORACLE_SENTINEL])})")
    issue.add_argument("--acbs-features", help=f"comma list or * ({', '.join(keys.FEATURES[keys.ACBS_SENTINEL])})")
    issue.add_argument("--out", help="write the key to this file instead of printing it")
    issue.set_defaults(run=cmd_issue)

    inspect = commands.add_parser("inspect", help="check a key file or key text")
    inspect.add_argument("key")
    inspect.set_defaults(run=cmd_inspect)

    args = parser.parse_args(argv)
    args.run(args)


if __name__ == "__main__":
    main()
