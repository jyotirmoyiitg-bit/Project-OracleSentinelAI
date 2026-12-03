"""Phase 33: give every colour in the portal stylesheets a look token, keeping the colour as its fallback.

    color: #536176;   ->   color: var(--c-text, #536176);

Look A (Sentinel light) defines no --c-* token, so every fallback applies and nothing changes.
Other looks (frontend/src/looks.css) define every token. The token is chosen from the colour's
family (hue and chroma) and its HSL lightness band; see Phase_33_Portal_Looks.md, section 4.2.

Run from the repository root:  python frontend/scripts/tokenize_colours.py [--check]
--check changes nothing and exits 1 when a stylesheet still has a colour without a token.
The script is idempotent: colours already inside var(--c-..., <colour>) are left alone.
"""

from __future__ import annotations

import colorsys
import re
import sys
from collections import Counter
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent / "src"
# license.css is not here: it must stay byte-identical to the ACBS Sentinel copy (tests/test_license.py).
# looks.css gives its classes their console colours instead.
STYLESHEETS = (SOURCE / "styles.css", SOURCE / "acbs" / "acbs.css")
COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}\b|rgba?\([^)]*\)")
WRAPPED = re.compile(r"var\(--c-[a-z0-9-]+,\s*(?:rgba?\([^)]*\)|#[0-9a-fA-F]{3,8})\s*\)")
FONT = re.compile(r"(font-family\s*:\s*)([^;}]+)")
TEXT_PROPERTIES = frozenset({"color", "fill", "caret-color", "-webkit-text-fill-color"})

SLATE_BANDS = (
    (0.995, "panel"), (0.975, "raised"), (0.955, "bg"), (0.935, "fill"), (0.90, "line"),
    (0.84, "line-strong"), (0.70, "faint"), (0.61, "subtle"), (0.53, "muted"), (0.445, "soft"),
    (0.36, "text"), (0.26, "strong"), (0.0, "ink"),
)
FAMILY_BANDS = ((0.945, "wash"), (0.85, "tint"), (0.70, "line"), (0.55, "main"), (0.40, "strong"), (0.0, "ink"))


def channels(text: str) -> tuple[float, float, float, float]:
    if text.startswith("#"):
        digits = text[1:]
        if len(digits) in (3, 4):
            digits = "".join(c * 2 for c in digits)
        alpha = int(digits[6:8], 16) / 255 if len(digits) == 8 else 1.0
        return int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16), alpha
    parts = [part.strip() for part in text[text.index("(") + 1:-1].split(",")]
    alpha = float(parts[3]) if len(parts) > 3 else 1.0
    return float(parts[0]), float(parts[1]), float(parts[2]), alpha


def family(red: float, green: float, blue: float) -> str:
    chroma = max(red, green, blue) - min(red, green, blue)
    hue = colorsys.rgb_to_hls(red / 255, green / 255, blue / 255)[0] * 360
    if chroma < 10:
        return "slate"
    if 200 <= hue < 260:
        accent = 225 <= hue < 260 and chroma >= 14
        return "accent" if accent or chroma >= 40 else "slate"
    if 70 <= hue < 200:
        return "good"
    if 15 <= hue < 70:
        return "warn"
    if 260 <= hue < 300:
        return "violet"
    return "bad"


def token(prop: str, literal: str) -> str:
    red, green, blue, alpha = channels(literal)
    kind = family(red, green, blue)
    lightness = colorsys.rgb_to_hls(red / 255, green / 255, blue / 255)[1]
    if alpha < 1:
        # Navy shadows have some chroma too; only a saturated indigo is a focus ring or glow.
        if kind == "accent" and max(red, green, blue) - min(red, green, blue) >= 100:
            return "glow"
        if kind == "slate" and lightness > 0.9:
            return "highlight"
        return "backdrop" if alpha > 0.2 else "shadow"
    if kind == "slate":
        if prop in TEXT_PROPERTIES and lightness >= 0.995:
            return "on-strong"
        return next(name for floor, name in SLATE_BANDS if lightness >= floor)
    band = next(name for floor, name in FAMILY_BANDS if lightness >= floor)
    return f"{kind}-{band}"


def property_at(text: str, index: int) -> str | None:
    """The CSS property a colour at index belongs to, or None when it is not in a declaration."""
    start = max(text.rfind("{", 0, index), text.rfind(";", 0, index), text.rfind("}", 0, index))
    if start < 0 or text[start] == "}":
        return None
    segment = text[start + 1:index]
    if ":" not in segment:
        return None
    return segment.split(":", 1)[0].strip().lower()


def tokenize(text: str, used: Counter[str]) -> tuple[str, int]:
    masked: list[str] = []

    def mask(match: re.Match[str]) -> str:
        masked.append(match.group(0))
        return f"\x00{len(masked) - 1}\x00"

    work = WRAPPED.sub(mask, text)
    out: list[str] = []
    cursor = 0
    changed = 0
    for match in COLOUR.finditer(work):
        prop = property_at(work, match.start())
        if prop is None:
            continue
        name = token(prop, match.group(0))
        used[name] += 1
        out.append(work[cursor:match.start()])
        out.append(f"var(--c-{name}, {match.group(0)})")
        cursor = match.end()
        changed += 1
    out.append(work[cursor:])
    result = "".join(out)

    def font(match: re.Match[str]) -> str:
        value = match.group(2).strip()
        lowered = value.lower()
        if lowered.startswith(("var(", "inherit")) or any(m in lowered for m in ("mono", "consolas", "courier")):
            return match.group(0)
        name = "font-head" if lowered.startswith("manrope") else "font"
        used[name] += 1
        return f"{match.group(1)}var(--c-{name}, {value})"

    result = FONT.sub(font, result)
    result = re.sub("\x00(\\d+)\x00", lambda m: masked[int(m.group(1))], result)
    return result, changed


def bare_colours(text: str) -> list[str]:
    """Colours in declarations that are not inside a var(--c-...) fallback."""
    work = WRAPPED.sub("", text)
    return [m.group(0) for m in COLOUR.finditer(work) if property_at(work, m.start()) is not None]


def main() -> int:
    check = "--check" in sys.argv
    used: Counter[str] = Counter()
    missing = 0
    for path in STYLESHEETS:
        text = path.read_bytes().decode("utf-8")  # keeps CRLF files as they are
        if check:
            bare = bare_colours(text)
            missing += len(bare)
            if bare:
                print(f"{path.name}: {len(bare)} colours without a token, first {bare[:5]}")
            continue
        result, changed = tokenize(text, used)
        if result != text:
            path.write_text(result, encoding="utf-8", newline="\n")
        print(f"{path.name}: {changed} colours given a token")
    if not check:
        for name, count in sorted(used.items()):
            print(f"  --c-{name}: {count}")
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
