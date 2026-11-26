"""Downloads of the EOD run grid (Query03) as CSV, Excel (.xlsx), or PDF. Only the standard library and PyMuPDF."""

import csv
import io
import re
import zipfile
from collections.abc import Sequence
from typing import Any
from xml.sax.saxutils import escape

import pymupdf

# PyMuPDF has no type hints; Oracle Sentinel's knowledge parser treats it the same way.
_pdf: Any = pymupdf

# Column key, heading, PDF width in points (landscape A4 leaves 786 between margins).
COLUMNS: tuple[tuple[str, str, float], ...] = (
    ("seq", "Seq", 26),
    ("step", "Step", 52),
    ("sequence_number", "Seq no.", 36),
    ("stepname", "Step name", 178),
    ("runprocess", "Run process", 62),
    ("runfunction", "Run function", 56),
    ("runstat", "Status", 104),
    ("started", "Started", 80),
    ("ended", "Ended", 80),
    ("duration", "Duration", 62),
    ("elapsed", "Elapsed", 50),
)

FORMATS = {
    "csv": ("text/csv; charset=utf-8", "csv"),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"),
    "pdf": ("application/pdf", "pdf"),
}


def duration_seconds(text: object) -> int | None:
    match = re.match(r"^(\d+):(\d{2}):(\d{2})", str(text or "").strip())
    if not match:
        return None
    return int(match[1]) * 3600 + int(match[2]) * 60 + int(match[3])


def sort_steps(steps: Sequence[dict[str, Any]], key: str, direction: str) -> list[dict[str, Any]]:
    """The same order as the page: Seq is run order; Duration puts steps without one last and keeps ties in run order."""
    indexed = list(enumerate(steps))
    sign = -1 if direction == "desc" else 1
    if key == "duration":
        with_time = [item for item in indexed if duration_seconds(item[1]["duration"]) is not None]
        without = [item for item in indexed if duration_seconds(item[1]["duration"]) is None]
        with_time.sort(key=lambda item: (sign * (duration_seconds(item[1]["duration"]) or 0), item[0]))
        return [step for _, step in with_time + without]
    return [step for _, step in sorted(indexed, key=lambda item: sign * item[0])]


def file_name(batch: str, run_date: str, extension: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", batch).strip("_") or "batch"
    return f"EOD_run_{safe}_{run_date}.{extension}"


def _text(value: object) -> str:
    return "" if value is None else str(value)


# CSV


def to_csv(steps: Sequence[dict[str, Any]]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow([heading for _, heading, _ in COLUMNS])
    for step in steps:
        writer.writerow([_text(step[key]) for key, _, _ in COLUMNS])
    # A byte-order mark, so Excel opens the file as UTF-8.
    return ("﻿" + out.getvalue()).encode("utf-8")


# Excel


def _column_letter(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def _cell(reference: str, value: object, style: int = 0) -> str:
    attribute = f' s="{style}"' if style else ""
    if isinstance(value, int) and not isinstance(value, bool):
        return f'<c r="{reference}"{attribute}><v>{value}</v></c>'
    text = escape(_text(value)).replace('"', "&quot;")
    return f'<c r="{reference}" t="inlineStr"{attribute}><is><t xml:space="preserve">{text}</t></is></c>'


def to_xlsx(steps: Sequence[dict[str, Any]], title: str, summary: Sequence[tuple[str, str]]) -> bytes:
    """One worksheet: a title, the run summary, then the grid with a bold, frozen heading row and a filter."""
    rows: list[str] = []
    line = 1
    rows.append(f'<row r="{line}">{_cell(f"A{line}", title, 1)}</row>')
    for label, value in summary:
        line += 1
        rows.append(f'<row r="{line}">{_cell(f"A{line}", label, 2)}{_cell(f"B{line}", value)}</row>')
    line += 2
    header_line = line
    rows.append(f'<row r="{line}">' + "".join(
        _cell(f"{_column_letter(i)}{line}", heading, 3) for i, (_, heading, _) in enumerate(COLUMNS)
    ) + "</row>")
    for step in steps:
        line += 1
        rows.append(f'<row r="{line}">' + "".join(
            _cell(f"{_column_letter(i)}{line}", step[key]) for i, (key, _, _) in enumerate(COLUMNS)
        ) + "</row>")
    last = _column_letter(len(COLUMNS) - 1)
    widths = (6, 12, 9, 44, 14, 14, 24, 21, 21, 11, 11)
    cols = "".join(f'<col min="{i + 1}" max="{i + 1}" width="{width}" customWidth="1"/>' for i, width in enumerate(widths))
    sheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetViews><sheetView workbookViewId="0"><pane ySplit="{header_line}" topLeftCell="A{header_line + 1}" '
        'activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
        f"<cols>{cols}</cols><sheetData>{''.join(rows)}</sheetData>"
        f'<autoFilter ref="A{header_line}:{last}{max(line, header_line)}"/>'
        "</worksheet>"
    )
    styles = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="3"><font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="14"/><name val="Calibri"/></font></fonts>'
        '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FFEDF1FF"/></patternFill></fill></fills>'
        '<borders count="1"><border/></borders>'
        '<cellStyleXfs count="1"><xf/></cellStyleXfs>'
        '<cellXfs count="4"><xf/>'
        '<xf fontId="2" applyFont="1"/>'
        '<xf fontId="1" applyFont="1"/>'
        '<xf fontId="1" fillId="2" applyFont="1" applyFill="1"/></cellXfs>'
        "</styleSheet>"
    )
    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="EOD run" sheetId="1" r:id="rId1"/></sheets>'
        f'<definedNames><definedName name="_xlnm._FilterDatabase" localSheetId="0" hidden="1">'
        f"'EOD run'!$A${header_line}:${last}${max(line, header_line)}</definedName></definedNames>"
        "</workbook>"
    )
    files = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            "</Types>"
        ),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>"
        ),
        "xl/workbook.xml": workbook,
        "xl/_rels/workbook.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            "</Relationships>"
        ),
        "xl/worksheets/sheet1.xml": sheet,
        "xl/styles.xml": styles,
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


# PDF

INK = (0.13, 0.17, 0.25)
MUTED = (0.45, 0.5, 0.58)
LINE = (0.9, 0.92, 0.95)
HEAD_FILL = (0.97, 0.975, 0.99)
TONES = {"long": (0.95, 0.64, 0.67), "medium": (0.97, 0.84, 0.56), "short": (0.8, 0.85, 0.98)}
BAD_TEXT = (0.6, 0.16, 0.22)


def _fit(text: str, width: float, size: float, font: str = "helv") -> str:
    if _pdf.get_text_length(text, fontname=font, fontsize=size) <= width:
        return text
    while text and _pdf.get_text_length(text + "…", fontname=font, fontsize=size) > width:
        text = text[:-1]
    return text + "…"


def _tone(seconds: int | None, longest: int) -> str | None:
    if seconds is None or longest <= 0:
        return None
    share = seconds / longest
    return "long" if share >= 0.5 else "medium" if share >= 0.2 else "short"


def to_pdf(steps: Sequence[dict[str, Any]], title: str, subtitle: str, summary: Sequence[tuple[str, str]]) -> bytes:
    """Landscape A4: title, run summary, then the grid with its heading on every page, and duration bars as on the page."""
    width, height, margin = 842.0, 595.0, 28.0
    size, row_height = 7.2, 13.0
    longest = max([duration_seconds(step["duration"]) or 0 for step in steps] or [0])
    document = _pdf.open()
    page: Any = None
    y = 0.0

    def heading_row(top: float) -> float:
        page.draw_rect(_pdf.Rect(margin, top, width - margin, top + row_height + 2), color=None, fill=HEAD_FILL)
        x = margin
        for _, label, column_width in COLUMNS:
            page.insert_text((x + 3, top + 10), label.upper(), fontname="hebo", fontsize=6.4, color=MUTED)
            x += column_width
        return top + row_height + 2

    def new_page(first: bool) -> float:
        nonlocal page
        page = document.new_page(width=width, height=height)
        top = margin
        if first:
            page.insert_text((margin, top + 14), title, fontname="hebo", fontsize=15, color=INK)
            page.insert_text((margin, top + 30), subtitle, fontname="helv", fontsize=8.5, color=MUTED)
            top += 44
            x = margin
            for label, value in summary:
                page.insert_text((x, top), label.upper(), fontname="hebo", fontsize=6.2, color=MUTED)
                page.insert_text((x, top + 11), _fit(value, 190, 8.5, "hebo"), fontname="hebo", fontsize=8.5, color=INK)
                x += max(84.0, _pdf.get_text_length(value, fontname="hebo", fontsize=8.5) + 22)
                if x > width - margin - 120:
                    x = margin
                    top += 26
            top += 22
        return heading_row(top)

    y = new_page(True)
    for number, step in enumerate(steps):
        if y + row_height > height - margin - 14:
            y = new_page(False)
        if number % 2:
            page.draw_rect(_pdf.Rect(margin, y, width - margin, y + row_height), color=None, fill=(0.985, 0.988, 0.995))
        x = margin
        status = _text(step["runstat"]).upper()
        bad = bool(re.search(r"ABNORMAL|FAIL|ERROR|ABORT|CANCEL|KILL", status))
        for key, _, column_width in COLUMNS:
            value = _text(step[key])
            if key == "duration" and value:
                seconds = duration_seconds(value)
                tone = _tone(seconds, longest)
                if tone and seconds is not None:
                    bar = max(2.0, (column_width - 6) * seconds / longest)
                    page.draw_rect(_pdf.Rect(x + 2, y + 2, x + 2 + bar, y + row_height - 2), color=None, fill=TONES[tone])
            font = "hebo" if key == "stepname" or (key == "duration" and _tone(duration_seconds(value), longest) == "long") else "helv"
            color = BAD_TEXT if (bad and key == "runstat") else INK
            page.insert_text((x + 3, y + 9.4), _fit(value, column_width - 6, size, font), fontname=font, fontsize=size, color=color)
            x += column_width
        page.draw_line((margin, y + row_height), (width - margin, y + row_height), color=LINE, width=0.4)
        y += row_height
    if not steps:
        page.insert_text((margin, y + 14), "No step with a start time is recorded for this batch and date.", fontname="helv", fontsize=9, color=MUTED)
    total = document.page_count
    for index, each in enumerate(document):
        each.insert_text((margin, height - 14), "Oracle Sentinel · ACBS EOD · List EOD Run History", fontname="helv", fontsize=6.5, color=MUTED)
        label = f"Page {index + 1} of {total}"
        each.insert_text((width - margin - _pdf.get_text_length(label, fontname="helv", fontsize=6.5), height - 14), label,
                         fontname="helv", fontsize=6.5, color=MUTED)
    data: bytes = document.tobytes(garbage=3, deflate=True)
    document.close()
    return data


def build(fmt: str, steps: Sequence[dict[str, Any]], title: str, subtitle: str, summary: Sequence[tuple[str, str]]) -> bytes:
    if fmt == "csv":
        return to_csv(steps)
    if fmt == "xlsx":
        return to_xlsx(steps, f"{title} — {subtitle}", summary)
    return to_pdf(steps, title, subtitle, summary)
