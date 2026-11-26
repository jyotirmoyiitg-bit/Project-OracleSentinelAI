"""The LANSA error log (x_Err.log) on the ACBS app server, read over a Windows share (UNC path).

Read only: the file is opened for reading, the end of it is read (up to a cap), and the entries written while a step
ran are picked out by their time. Only files under the folders listed in ERROR_LOG_ROOTS in .env can be read, so the
path saved for a database cannot point anywhere else on this machine or the network.
"""

import ntpath
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

ENTRY_CAP = 300
ENTRY_TEXT_CAP = 8000
TAIL_LINE_CAP = 200
PATH_CAP = 1024
# A timestamp counts when it starts within this many characters of the line, so dates inside a message do not split it.
STAMP_REACH = 24


class ErrorLogError(Exception):
    """The log could not be read, or the path is not allowed. The message is shown to the user."""


def _normal(path: str) -> str:
    return ntpath.normcase(ntpath.normpath(path.strip()))


def parse_roots(text: str) -> list[str]:
    """ERROR_LOG_ROOTS: folders separated by semicolons, for example \\\\APPSRV01\\ACBSLogs;\\\\APPSRV02\\ACBSLogs."""
    return [root.strip().rstrip("\\/") for root in text.split(";") if root.strip()]


def clean_path(path: str, roots: list[str]) -> str:
    """The path as saved: a .log file under one of the allowed folders. Raises ValueError otherwise."""
    text = path.strip()
    if not text:
        return ""
    if len(text) > PATH_CAP or any(ord(ch) < 32 for ch in text):
        raise ValueError("The path is too long or holds control characters")
    if not (text.startswith("\\\\") or re.match(r"^[A-Za-z]:[\\/]", text)):
        raise ValueError(r"Give a full path, such as \\APPSRV01\ACBSLogs\x_Err.log")
    if not text.lower().endswith(".log"):
        raise ValueError("Only a .log file can be read")
    if not roots:
        raise ValueError("No folder is allowed yet: an administrator lists the share in ERROR_LOG_ROOTS in ACBSEOD/.env")
    wanted = _normal(text)
    for root in roots:
        base = _normal(root)
        if wanted.startswith(base + "\\"):
            return ntpath.normpath(text)
    raise ValueError(f"The file must be under one of the allowed folders: {'; '.join(roots)}")


# Timestamps, most specific first. Each gives year, month, day, hour, minute, second and an optional AM/PM.
_SEP = r"[^\d\r\n]{1,12}"  # between date and time: a space, a T, ", ", " Time: "
_TIME = r"(\d{1,2}):(\d{2})(?::(\d{2}))?(?:[.,]\d+)?(?:\s*([AaPp][Mm]))?"
_YMD = re.compile(rf"(\d{{4}})[-/.](\d{{1,2}})[-/.](\d{{1,2}}){_SEP}{_TIME}")
_XXY = re.compile(rf"(\d{{1,2}})[-/.](\d{{1,2}})[-/.](\d{{4}}){_SEP}{_TIME}")
_COMPACT = re.compile(r"^\s*(\d{4})(\d{2})(\d{2})[ T-]?(\d{2})(\d{2})(\d{2})\b")
# LANSA x_Err.log: the line after each ===== separator, such as "Tue Nov 24 12:31:56 2026".
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_CTIME = re.compile(
    rf"^\s*(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\w*,?\s+({'|'.join(_MONTHS)})\w*\s+(\d{{1,2}}),?\s+(\d{{1,2}}):(\d{{2}}):(\d{{2}})\s+(\d{{4}})",
    re.IGNORECASE,
)
# A line of = signs starts each LANSA entry.
_SEPARATOR = re.compile(r"^\s*={10,}\s*$")


@dataclass
class Stamp:
    position: int
    first: int  # day or month for d/m/y, month for ISO-like
    second: int
    year: int
    hour: int
    minute: int
    secs: int
    order: str  # ymd, or xxy when the day and month order is still to be decided


def _hour(hour: int, half: str | None) -> int:
    if not half:
        return hour
    half = half.upper()
    if half == "PM" and hour < 12:
        return hour + 12
    if half == "AM" and hour == 12:
        return 0
    return hour


def find_stamp(line: str) -> Stamp | None:
    head = line[: STAMP_REACH + 40]
    candidates: list[Stamp] = []
    ctime = _CTIME.match(head)
    if ctime:
        month_name, d, h, mi, s, y = ctime.groups()
        month = _MONTHS.index(month_name[:3].title()) + 1
        candidates.append(Stamp(ctime.start(1), month, int(d), int(y), int(h), int(mi), int(s), "ymd"))
    match = _COMPACT.match(head)
    if match:
        y, mo, d, h, mi, s = (int(value) for value in match.groups())
        candidates.append(Stamp(match.start(1), mo, d, y, h, mi, s, "ymd"))
    for pattern, order in ((_YMD, "ymd"), (_XXY, "xxy")):
        found = pattern.search(head)
        if not found or found.start() > STAMP_REACH:
            continue
        a, b, c, h, mi, s, half = found.groups()
        hour = _hour(int(h), half)
        if order == "ymd":
            candidates.append(Stamp(found.start(), int(b), int(c), int(a), hour, int(mi), int(s or 0), "ymd"))
        else:
            candidates.append(Stamp(found.start(), int(a), int(b), int(c), hour, int(mi), int(s or 0), "xxy"))
    candidates = [stamp for stamp in candidates if 1990 <= stamp.year <= 2100 and stamp.hour < 24 and stamp.minute < 60 and stamp.secs < 62]
    return min(candidates, key=lambda stamp: stamp.position) if candidates else None


def date_order(stamps: list[Stamp], preferred: str) -> str:
    """dmy or mdy for day/month/year stamps: read from the stamps when a part is over 12, else the preferred order."""
    loose = [stamp for stamp in stamps if stamp.order == "xxy"]
    if any(stamp.first > 12 for stamp in loose):
        return "dmy"
    if any(stamp.second > 12 for stamp in loose):
        return "mdy"
    return preferred


def stamp_time(stamp: Stamp, order: str) -> datetime | None:
    if stamp.order == "ymd":
        month, day = stamp.first, stamp.second
    elif order == "dmy":
        day, month = stamp.first, stamp.second
    else:
        month, day = stamp.first, stamp.second
    try:
        return datetime(stamp.year, month, day, stamp.hour, stamp.minute, min(stamp.secs, 59))
    except ValueError:
        return None


@dataclass
class Tail:
    text: str
    size: int
    modified: datetime
    start: int  # byte offset the text starts at; 0 when the whole file was read
    encoding: str


def read_tail(path: str, cap_bytes: int) -> Tail:
    """The last cap_bytes of the file, read only. A first line cut in half is dropped."""
    try:
        with open(path, "rb") as handle:
            info = os.fstat(handle.fileno())
            head = handle.read(4)
            encoding = "utf-16-le" if head[:2] == b"\xff\xfe" else "utf-16-be" if head[:2] == b"\xfe\xff" else ""
            start = max(0, info.st_size - cap_bytes)
            if encoding and start % 2:
                start += 1
            handle.seek(start)
            data = handle.read(cap_bytes)
    except FileNotFoundError as exc:
        raise ErrorLogError(f"{path} was not found. Check the path, and that the share is reachable from this machine") from exc
    except PermissionError as exc:
        raise ErrorLogError(
            f"{path} could not be opened: access denied, or the file is locked. The Windows account running ACBS Sentinel needs read access to the share",
        ) from exc
    except OSError as exc:
        raise ErrorLogError(f"{path} could not be read: {exc.strerror or exc}") from exc
    if encoding:
        text = data.decode(encoding, errors="replace").lstrip("\ufeff")
    else:
        if data.startswith(b"\xef\xbb\xbf"):
            data = data[3:]
        try:
            text, encoding = data.decode("utf-8"), "utf-8"
        except UnicodeDecodeError:
            text, encoding = data.decode("cp1252", errors="replace"), "windows-1252"
    if start > 0:
        newline = text.find("\n")
        text = text[newline + 1:] if newline >= 0 else ""
    return Tail(text, info.st_size, datetime.fromtimestamp(info.st_mtime), start, encoding)


@dataclass
class Entry:
    at: datetime | None
    line: int  # line number within the part read, from 1
    text: str


def _blocks(lines: list[str], preferred_order: str) -> tuple[list[Entry], str | None]:
    """LANSA's layout: a ===== line, the time on the next line, then the entry. Dates inside an entry (build dates,
    such as ---EPC (19-11-2026 23:41:00)) do not start a new one."""
    entries: list[Entry] = []
    loose: list[Stamp] = []
    pending: list[tuple[int, list[str], Stamp | None]] = []
    start, block = 0, []
    for index, line in enumerate([*lines, "=" * 10]):
        if _SEPARATOR.match(line):
            while block and not block[0].strip():
                block.pop(0)
                start += 1
            if block:
                stamp = next((found for found in map(find_stamp, block[:3]) if found), None)
                if stamp and stamp.order == "xxy":
                    loose.append(stamp)
                pending.append((start, block, stamp))
            start, block = index + 1, []
        else:
            block.append(line)
    order = date_order(loose, preferred_order)
    for first, body, stamp in pending:
        entries.append(Entry(stamp_time(stamp, order) if stamp else None, first + 1, "\n".join(body).rstrip()))
    return entries, (order if loose else "ymd")


def split_entries(text: str, preferred_order: str) -> tuple[list[Entry], str | None, int]:
    """Entries: split at ===== lines when the log has them (LANSA). Otherwise a line with a timestamp starts an entry
    and the lines after it, up to the next timestamp, belong to it."""
    lines = text.splitlines()
    if sum(1 for line in lines if _SEPARATOR.match(line)) >= 1:
        entries, order = _blocks(lines, preferred_order)
        if any(entry.at for entry in entries):
            return entries, order, len(lines)
    stamps = [(index, find_stamp(line)) for index, line in enumerate(lines)]
    found = [stamp for _, stamp in stamps if stamp]
    if not found:
        return [], None, len(lines)
    order = date_order(found, preferred_order)
    entries: list[Entry] = []
    current: list[str] = []
    current_at: datetime | None = None
    current_line = 1
    started = False
    for index, stamp in stamps:
        if stamp:
            if started:
                entries.append(Entry(current_at, current_line, "\n".join(current).rstrip()))
            current, current_at, current_line, started = [lines[index]], stamp_time(stamp, order), index + 1, True
        elif started:
            current.append(lines[index])
    if started:
        entries.append(Entry(current_at, current_line, "\n".join(current).rstrip()))
    has_loose = any(stamp.order == "xxy" for stamp in found)
    return entries, (order if has_loose else "ymd"), len(lines)


_FIELD = re.compile(r"^([A-Za-z][A-Za-z ]{0,30}?)\s*:\s?(.*)$")
_JOB = re.compile(r"^Job Number:\s*(\S*)\s+OS User\s*:\s*(\S*)", re.IGNORECASE)
_NOISE = re.compile(r"^(?:Version |---|ROOT=|[A-Z0-9]{4}=)")


def entry_fields(text: str) -> list[dict[str, str]]:
    """The "Name : value" lines of a LANSA entry (Process, Function, Statement, Message, Routine...). An indented line
    after a field describes it, such as the name of a process. Build lines and the job settings line are left out."""
    fields: list[dict[str, str]] = []
    for line in text.splitlines()[1:]:
        if not line.strip() or _NOISE.match(line.strip()):
            continue
        job = _JOB.match(line.strip())
        if job:
            fields.append({"label": "Job Number", "value": job.group(1), "note": ""})
            fields.append({"label": "OS User", "value": job.group(2), "note": ""})
            continue
        field = None if line[:1].isspace() else _FIELD.match(line)
        if field and not field.group(2).startswith("\\"):
            fields.append({"label": field.group(1).strip(), "value": field.group(2).strip(), "note": ""})
        elif line[:1].isspace() and fields and not fields[-1]["note"]:
            fields[-1]["note"] = line.strip()
    return fields[:20]


def _parse(value: object) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.strptime(str(value)[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def step_terms(step: dict[str, Any]) -> list[str]:
    """Names that tie a log entry to the step: its run process, run function and step name."""
    terms: list[str] = []
    for key in ("runprocess", "runfunction", "stepname"):
        value = str(step.get(key) or "").strip()
        if len(value) >= 3 and value.casefold() not in (term.casefold() for term in terms):
            terms.append(value)
    return terms


def next_start(step: dict[str, Any], steps: list[dict[str, Any]]) -> datetime | None:
    """The first start of another step of the run after this step started: where a step without an end gave way."""
    started = _parse(step.get("started"))
    if not started:
        return None
    later = [moment for other in steps if other is not step and (moment := _parse(other.get("started"))) and moment > started]
    return min(later, default=None)


def step_window(
    step: dict[str, Any], margin_minutes: int, following: datetime | None, whole_day: bool,
) -> tuple[datetime | None, datetime | None, str]:
    """The time window of a step and why it ends there.

    A step with an end: its start to its end, margin either side. A step without an end (failed or still running)
    ends where the next step of the run started, or at midnight when no step followed it. Whole day: the calendar day
    the step started, on the app server's clock.
    """
    started, ended = _parse(step.get("started")), _parse(step.get("ended"))
    if not started:
        return None, None, "no start"
    day_start = started.replace(hour=0, minute=0, second=0)
    day_end = day_start + timedelta(days=1) - timedelta(seconds=1)
    if whole_day:
        return day_start, day_end, "whole day"
    margin = timedelta(minutes=margin_minutes)
    if ended:
        return started - margin, ended + margin, "step end"
    if following:
        return started - margin, following + margin, "next step start"
    return started - margin, day_end, "end of day"


def entries_for_step(
    tail: Tail, step: dict[str, Any], margin_minutes: int, preferred_order: str,
    following: datetime | None = None, whole_day: bool = False,
) -> dict[str, Any]:
    """The entries written while the step ran, with margin_minutes either side for clocks that differ."""
    entries, order, line_count = split_entries(tail.text, preferred_order)
    window_from, window_to, end_reason = step_window(step, margin_minutes, following, whole_day)
    terms = step_terms(step)
    folded = [term.casefold() for term in terms]

    dated = [entry for entry in entries if entry.at]
    first_at = min((entry.at for entry in dated if entry.at), default=None)
    last_at = max((entry.at for entry in dated if entry.at), default=None)
    picked: list[dict[str, Any]] = []
    total = 0
    for entry in entries:
        if not entry.at or window_from is None or entry.at < window_from or (window_to is not None and entry.at > window_to):
            continue
        total += 1
        if len(picked) >= ENTRY_CAP:
            continue
        lowered = entry.text.casefold()
        picked.append({
            "at": entry.at.isoformat(sep=" "),
            "line": entry.line,
            "text": entry.text[:ENTRY_TEXT_CAP],
            "cut": len(entry.text) > ENTRY_TEXT_CAP,
            "fields": entry_fields(entry.text),
            "matches": [term for term, fold in zip(terms, folded, strict=True) if fold in lowered],
        })
    tail_lines: list[str] = []
    if not entries:
        tail_lines = tail.text.splitlines()[-TAIL_LINE_CAP:]
    return {
        "recognised": bool(entries),
        "date_order": order,
        "window": {
            "from": window_from.isoformat(sep=" ") if window_from else None,
            "to": window_to.isoformat(sep=" ") if window_to else None,
            "margin_minutes": 0 if whole_day else margin_minutes,
            "whole_day": whole_day,
            "step_ended": bool(step.get("ended")),
            # step end, next step start, end of day, whole day, or no start
            "ends_at": end_reason,
        },
        "terms": terms,
        "entries": picked,
        "total": total,
        "capped": total > len(picked),
        "matching": sum(1 for item in picked if item["matches"]),
        "entries_read": len(entries),
        "lines_read": line_count,
        "first_entry_at": first_at.isoformat(sep=" ") if first_at else None,
        "last_entry_at": last_at.isoformat(sep=" ") if last_at else None,
        # The part read starts after the window opens, so older entries of the step may be in the part not read.
        "window_before_part_read": bool(tail.start > 0 and window_from and first_at and window_from < first_at),
        "tail_lines": tail_lines,
    }


def describe_file(tail: Tail, path: str, preferred_order: str) -> dict[str, Any]:
    entries, order, line_count = split_entries(tail.text, preferred_order)
    dated = [entry.at for entry in entries if entry.at]
    return {
        "path": path,
        "size": tail.size,
        "modified": tail.modified.isoformat(sep=" ", timespec="seconds"),
        "bytes_read": tail.size - tail.start,
        "whole_file": tail.start == 0,
        "encoding": tail.encoding,
        "lines_read": line_count,
        "entries_read": len(entries),
        "date_order": order,
        "first_entry_at": min(dated).isoformat(sep=" ") if dated else None,
        "last_entry_at": max(dated).isoformat(sep=" ") if dated else None,
        "last_entry": {"at": entries[-1].at.isoformat(sep=" ") if entries[-1].at else None, "fields": entry_fields(entries[-1].text)} if entries else None,
    }
