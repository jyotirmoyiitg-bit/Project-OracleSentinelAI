"""Phase 35: copilot answers built in code from the evidence (LOCAL_LLM=code).

The orchestrator has already chosen the route and collected the evidence: readings (each with a summary and lines
written in code by ai/activity.py and ai/reading_text.py), stored records, and cited manual or policy passages.
This module turns that evidence into an answer in the model's shape (summary, confidence, limitations, next steps)
without any model. It never invents a figure: every number it shows is in the evidence. It never runs SQL.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from sentinel.ai.activity import ACTIVITY_TOOLS
from sentinel.ai.sql_templates import TEMPLATES, choose
from sentinel.ai.types import EvidenceCitation, StructuredAnswer, ToolOutcome

CODE_LABEL = "Answered by Sentinel from the evidence (code, no language model)."
_NOTES = Path(__file__).with_name("oracle_notes.yaml")
_STOP = frozenset((
    'a', 'an', 'and', 'are', 'as', 'at', 'be', 'been', 'but', 'by', 'can', 'could',
    'database', 'databases', 'did', 'do', 'does', 'for', 'from', 'had', 'has', 'have', 'how', 'i',
    'in', 'is', 'it', 'its', 'me', 'my', 'of', 'on', 'or', 'our', 'please', 'show',
    'tell', 'that', 'the', 'their', 'them', 'there', 'these', 'this', 'those', 'to', 'us', 'was',
    'we', 'were', 'what', 'when', 'where', 'which', 'who', 'why', 'will', 'with', 'would', 'you',
    'your', 'about', 'any', 'all', 'also', 'give', 'list', 'many', 'much', 'now', 'current', 'currently',
    "there's", "what's",
))
_FLAG = re.compile(
    r"(?i)\b(critical|warning|error|errors|fail(?:ed|ure)?|invalid|blocked|blocking|down|offline|stale|unusable|"
    r"ora-\d{4,5}|lag)\b|\b(?:8[5-9]|9\d|100)(?:\.\d+)?\s?(?:%|percent)",
)
_SEVERE = re.compile(
    r"(?i)\b(critical|fail(?:ed|ure)?|down|offline|ora-0?0600|ora-07445|blocked)\b|\b(?:9[5-9]|100)(?:\.\d+)?\s?(?:%|percent)",
)
# A question that asks what something is: the built-in note leads, then the reading.
_CONCEPT = re.compile(r"(?i)^\s*(?:what\s+is|what's|what\s+are|explain|define|meaning\s+of|tell\s+me\s+about)\b")
# A request to change something. Sentinel never does it; the answer explains proposals.
_CHANGE = re.compile(
    r"(?i)\b(add|resize|extend|increase|grow|shrink|drop|kill|create|alter|grant|revoke|move|restart|shut\s*down|"
    r"truncate|purge)\b.*\b(tablespace|datafile|data\s+file|users?|sessions?|index|table|database|instance|gb|mb|"
    r"redo|log|parameter)\b",
)
_FIGURES = re.compile(r"(?i)\b(wait|cpu|latency|reads|sessions?)\b")
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(])")

NEXT_STEPS: dict[str, tuple[str, ...]] = {
    "get_tablespace_pressure": (
        "Open StorageDB to see every tablespace against its autoextend maximum.",
        "If a tablespace is near its maximum, raise a tablespace-extension proposal for approval.",
    ),
    "get_tablespace_status": ("Open StorageDB to see every tablespace against its autoextend maximum.",),
    "get_tablespace_growth": ("Open the Overview timeline and pick the tablespace to see its trend.",),
    "list_datafiles": ("Open StorageDB for each data file's size and autoextend limit.",),
    "get_datafile_sizes": ("Open StorageDB for each data file's size and autoextend limit.",),
    "get_memory_status": ("Open MemoryDB for the SGA pools, the shared pool, the buffer cache and the PGA.",),
    "get_memory_configuration": ("Open MemoryDB and ParameterDB to compare the pools with their parameters.",),
    "get_top_sql": ("Open SessionDB, select the session running the statement, and look at its cached plan.",),
    "get_sql_workload": ("Open SessionDB, select the session running the statement, and look at its cached plan.",),
    "get_sessions": ("Open SessionDB to see sessions grouped by program.",),
    "get_session_programs": ("Open SessionDB to see sessions grouped by program.",),
    "get_blocking_sessions": (
        "Open WaitDB, Blocking locks, to see who blocks whom.",
        "Ask the owner of the blocking session to commit or roll back. The copilot does not end sessions.",
    ),
    "get_performance_status": ("Open WaitDB for the wait events and GraphDB for the rate meters.",),
    "get_backup_status": ("Check the RMAN log of the latest job; open GraphDB for the recovery area and backups.",),
    "get_recovery_status": ("Open GraphDB for the recovery area, archive destinations and backups.",),
    "get_recent_ora_errors": ("Open AlertDB to read the alert-log lines around these errors.",),
    "get_critical_errors": ("Open AlertDB to read the alert-log lines around these errors.",),
    "get_alert_log": ("Open AlertDB to filter the alert log.",),
    "get_data_guard_status": ("Check the standby's transport and apply lag in GraphDB.",),
    "get_running_jobs": ("Check each running job's expected duration with its owner.",),
    "get_failed_jobs": ("Read DBA_SCHEDULER_JOB_RUN_DETAILS for the error of each failed run.",),
    "get_database_availability": ("Open the Overview for health, incidents and the timeline.",),
    "get_database_health": ("Open the Overview for health, incidents and the timeline.",),
    "get_security_posture": ("Review locked and expired accounts with the account owners.",),
    "list_database_users": ("Review locked and expired accounts with the account owners.",),
    "get_current_issues": ("Open Incidents for the open incidents of this database.",),
    "get_events": ("Open Events for the diagnostic events of this database.",),
    "get_fra_status": ("Open GraphDB for the recovery area's use and reclaimable space.",),
    "get_compliance": ("Open the Overview, Compliance, for each rule's result and its evidence.",),
    "get_redo_logs": ("Open GraphDB for the redo log groups and switch rate.",),
    "get_largest_segments": ("Open StorageDB for the tablespace that holds the largest segments.",),
    "get_background_processes": ("Open GraphDB for the background processes.",),
    "list_control_files": ("Check that the control files are on different disks.",),
}


def _words(text: str) -> set[str]:
    return {word for word in re.findall(r"[a-z0-9$_#-]{3,}", text.lower()) if word not in _STOP}


@lru_cache(maxsize=1)
def oracle_notes() -> list[dict[str, Any]]:
    data = yaml.safe_load(_NOTES.read_text(encoding="utf-8"))
    return [item for item in data if isinstance(item, dict) and item.get("terms") and item.get("text")]


def find_note(question: str) -> dict[str, Any] | None:
    """The note whose longest term appears in the question."""
    text = question.lower()
    best: tuple[int, dict[str, Any]] | None = None
    for note in oracle_notes():
        for term in note["terms"]:
            term = str(term).lower()
            if re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", text) and (best is None or len(term) > best[0]):
                best = (len(term), note)
    return best[1] if best else None


def _allowed(outcomes: list[ToolOutcome]) -> list[ToolOutcome]:
    return [item for item in outcomes if item.decision == "allowed" and item.name not in {"route_question"}]


def _readings(outcomes: list[ToolOutcome]) -> list[ToolOutcome]:
    return [item for item in _allowed(outcomes) if item.name in ACTIVITY_TOOLS]


def _records(outcomes: list[ToolOutcome]) -> list[ToolOutcome]:
    return [
        item for item in _allowed(outcomes)
        if item.name not in ACTIVITY_TOOLS and item.name != "search_knowledge" and item.summary
    ]


def _passages(outcomes: list[ToolOutcome], *, policy: bool | None = None) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for item in _allowed(outcomes):
        if item.name != "search_knowledge":
            continue
        for passage in item.payload.get("items", []):
            if not isinstance(passage, dict) or not passage.get("excerpt"):
                continue
            if policy is not None and bool(passage.get("authoritative_policy")) != policy:
                continue
            found.append(passage)
    return found


def _denials(outcomes: list[ToolOutcome]) -> list[str]:
    return [item.summary for item in outcomes if item.decision == "denied" and item.summary]


def flagged(lines: list[str], limit: int = 5) -> list[str]:
    """Lines that carry a warning sign, the most severe first, in their original order within a level."""
    # A line that ends with a colon introduces the next lines; it is not a finding itself.
    lines = [line for line in lines if not line.rstrip().endswith(":")]
    severe = [line for line in lines if _SEVERE.search(line)]
    other = [line for line in lines if _FLAG.search(line) and line not in severe]
    return (severe + other)[:limit]


def best_sentences(question: str, passages: list[dict[str, Any]], limit: int = 3) -> list[tuple[str, str]]:
    """The sentences of the passages that share most words with the question, with their document."""
    wanted = _words(question)
    scored: list[tuple[int, int, str, str]] = []
    order = 0
    for passage in passages:
        document = str(passage.get("document") or "")
        for sentence in _SENTENCE.split(" ".join(str(passage.get("excerpt") or "").split())):
            sentence = sentence.strip()
            if len(sentence) < 25:
                continue
            overlap = len(wanted & _words(sentence))
            if overlap:
                scored.append((overlap, -order, sentence, document))
            order += 1
    scored.sort(reverse=True)
    picked = scored[:limit]
    picked.sort(key=lambda item: -item[1])
    return [(sentence, document) for _overlap, _order, sentence, document in picked]


def _steps(names: list[str]) -> list[str]:
    steps: list[str] = []
    for name in names:
        for step in NEXT_STEPS.get(name, ()):
            if step not in steps:
                steps.append(step)
    return steps[:4]


def _answer(summary: str, confidence: str, limitations: str, steps: list[str], **extra: Any) -> StructuredAnswer:
    limits = f"{limitations} {CODE_LABEL}".strip()
    return StructuredAnswer(kind="code", summary=summary.strip(), confidence=confidence, limitations=limits,
                            next_steps=steps, **extra)


# ---- routes ----------------------------------------------------------------------------------------------------


def monitoring(question: str, outcomes: list[ToolOutcome], *, diagnosis: bool = False) -> StructuredAnswer:
    readings = _readings(outcomes)
    records = _records(outcomes)
    parts: list[str] = []
    limits: list[str] = []
    stands_out: list[str] = []
    complete = 0
    for reading in readings:
        status = str(reading.payload.get("status") or "ok")
        lines = [str(line) for line in reading.payload.get("lines") or []]
        if status != "ok" or not lines and not reading.summary:
            limits.append(reading.summary or "A database reading was unavailable.")
            continue
        complete += 1
        parts.append(reading.summary)
        stands_out.extend(line for line in flagged(lines) if line not in stands_out)
    for record in records:
        parts.append(record.summary)
        stands_out.extend(f"{citation.label}: {citation.detail}" for citation in record.citations[:3]
                          if _FLAG.search(f"{citation.label} {citation.detail}"))
    if diagnosis:
        for sentence, document in best_sentences(question, _passages(outcomes, policy=False), limit=2):
            stands_out.append(f"Runbook ({document}): {sentence}")
    limits.extend(_denials(outcomes))
    if not parts and _CHANGE.search(question):
        return change(question)
    if not parts:
        return _answer(
            "No reading or stored record answers this question yet. Ask about this database's tablespaces, memory, "
            "sessions, waits, blocking, backups, recovery area, errors or alert log, or open the matching tab.",
            "low", " ".join(limits), ["Open the database workspace for the full picture."],
        )
    summary = " ".join(dict.fromkeys(parts))
    note = find_note(question) if _CONCEPT.search(question) else None
    if note:
        summary = f"{' '.join(str(note['text']).split())} (General Oracle guidance; see {note['manual']}.)\n\n{summary}"
    if stands_out:
        summary += "\n\nWhat stands out:\n\n" +"\n".join(f"- {line}" for line in stands_out[:6])
    elif readings:
        summary += "\n\nNothing in the reading crosses a warning sign."
        figures = [
            str(line) for reading in readings for line in reading.payload.get("lines") or []
            if diagnosis and _FIGURES.search(str(line)) and re.search(r"\d", str(line))
        ][:3]
        if figures:
            summary += "\n\nMain figures:\n\n" +"\n".join(f"- {line}" for line in figures)
    confidence = "high" if complete and not limits else "medium" if complete or records else "low"
    return _answer(summary, confidence, " ".join(limits), _steps([item.name for item in readings + records]))


def concept(question: str, outcomes: list[ToolOutcome]) -> StructuredAnswer:
    note = find_note(question)
    sentences = best_sentences(question, _passages(outcomes, policy=False))
    lines: list[str] = []
    if note:
        lines.append(f"{' '.join(str(note['text']).split())} (General Oracle guidance; see {note['manual']}.)")
    if sentences:
        lines.append("\nFrom the indexed Oracle manuals:\n")
        lines.extend(f"- {sentence} ({document})" for sentence, document in sentences)
    if not lines:
        return _answer(
            "The indexed Oracle manuals had no passage for this question, and it is not one of the common terms "
            "Sentinel explains without a model. Try the exact term or error code (for example ORA-01555).",
            "low", "", ["Search the Knowledge page for the term."],
        )
    confidence = "medium"
    limitations = "" if sentences else "No manual passage matched; the note is general Oracle guidance."
    return _answer("\n".join(lines), confidence, limitations, ["Open the cited manual passage on the Knowledge page."])


def policy(question: str, outcomes: list[ToolOutcome]) -> StructuredAnswer:
    sentences = best_sentences(question, _passages(outcomes, policy=True), limit=4)
    results = [item for item in _allowed(outcomes) if item.name == "get_compliance"]
    lines: list[str] = []
    if sentences:
        lines.append("Company policy says:\n")
        lines.extend(f"- {sentence} ({document})" for sentence, document in sentences)
    for result in results:
        failing = [f"{c.label}: {c.detail}" for c in result.citations if "fail" in c.detail.lower()]
        lines.append(result.summary + (" Failing: " + "; ".join(failing[:4]) + "." if failing else ""))
    if not sentences:
        return _answer(
            "No policy document states this requirement, so it cannot be established. Only documents in the Policy "
            "folder can state a company requirement.",
            "low", "", ["Ask the policy owner, or add the policy document to the Policy folder."],
        )
    return _answer("\n".join(lines), "high" if results else "medium", "", _steps(["get_compliance"]) if results else [])


def sql_draft(question: str) -> StructuredAnswer:
    template = choose(question)
    if template is None:
        titles = "\n".join(f"- {item.title}" for item in TEMPLATES)
        return _answer(
            "No ready-made draft matches this question. Drafts Sentinel can show without a model:\n\n" + titles,
            "low", "No SQL was sent to Oracle.", ["Ask for one of the drafts by its subject, for example 'SQL for blocking sessions'."],
        )
    summary = f"Draft: {template.title}.\n\n```sql\n{template.sql.strip()}\n```"
    if template.note:
        summary += f"\n\n{template.note}"
    return _answer(
        summary, "medium",
        "This is a read-only draft. It was not run; review it and run it yourself in a read-only session.",
        ["Run it as a read-only account, or use the matching tab, which reads the same views."],
    )


def is_change_request(question: str) -> bool:
    """A request to change something in a database (resize, add, kill, grant...). Sentinel never does it."""
    return bool(_CHANGE.search(question))


def change(question: str) -> StructuredAnswer:
    lines = [(
        "Sentinel does not change databases. A change is stored as a proposal, approved by a DBA, and carried "
        "out outside Sentinel; nothing is executed from the copilot."
    )]
    if re.search(r"(?i)tablespace|datafile|data file|extend|resize|add space|\b\d+\s?(?:gb|mb|tb)\b", question):
        lines.append("For space, raise a tablespace-extension proposal on the Proposals page; it records the "
                     "fixed statement for approval.")
    return _answer("\n".join(lines), "high", "", ["Open Proposals to create or review a change request."])


def other(question: str, scope: str) -> StructuredAnswer:
    del question
    if scope == "fleet":
        text = ("Sentinel answers fleet questions about health, open incidents, compliance, tablespace use, which "
                "databases run a program, and data file sizes. Try one of the suggested questions.")
    else:
        text = ("Sentinel answers questions about this database: tablespaces and data files, memory, sessions and "
                "programs, waits and blocking, top SQL, backups and the recovery area, ORA errors and the alert "
                "log, Data Guard, jobs, and common Oracle terms. Try one of the suggested questions.")
    return _answer(text, "medium", "", [])


def compose(
    mode: str | None, question: str, intent: str, outcomes: list[ToolOutcome],
    citations: list[EvidenceCitation], scope: str = "database",
) -> StructuredAnswer:
    """The code answer for one route. mode is the orchestrator's advice kind (None means a monitoring answer)."""
    del citations
    if mode == "sql":
        return sql_draft(question)
    if mode == "change" or intent == "operation_proposal" or (
        mode is None and not _readings(outcomes) and _CHANGE.search(question)
    ):
        return change(question)
    if mode == "policy":
        return policy(question, outcomes)
    if mode == "concept":
        return concept(question, outcomes)
    if mode == "other":
        return other(question, scope)
    if mode == "mixed":
        explained = concept(question, outcomes)
        measured = monitoring(question, outcomes)
        if _readings(outcomes) or _records(outcomes):
            explained.summary = measured.summary + "\n\n" + explained.summary
            explained.next_steps = (measured.next_steps + explained.next_steps)[:4]
            explained.confidence = measured.confidence
        return explained
    return monitoring(question, outcomes, diagnosis=mode == "diagnosis")


def model_may_refine(mode: str | None, question: str, intent: str = "question") -> bool:
    """Whether the CPU model may replace the code answer.

    Found with the real 3B model: it misdefined ORA-01555 and wrote its own SQL, where the code answer was right
    (a reviewed note) or vetted (a read-only draft). So the model only improves answers that explain readings or a
    concept with no built-in note. Changes, policy, SQL drafts, notes and the "what I can answer" text stand.
    """
    if mode in {"change", "policy", "other"} or intent == "operation_proposal":
        return False
    if mode is None and is_change_request(question):
        return False
    if mode == "sql":
        return choose(question) is None
    if mode == "concept":
        return find_note(question) is None
    return True


_NUMBER = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)")
_ORA_CODE = re.compile(r"\b(?:ORA|TNS|RMAN|PLS)-\d{4,5}\b", re.IGNORECASE)
_DENIAL = re.compile(
    r"(?i)\b(no\s+(?:ora\s+)?errors?|no\s+issues?|nothing\s+(?:unusual|wrong|stands\s+out)|not\s+(?:fully|highly)\s+"
    r"(?:utili[sz]ed|used)|all\s+(?:is|are)\s+(?:fine|healthy|normal)|no\s+(?:blocking|blocked|problems?))\b",
)
_NAME = re.compile(r"\b[A-Z][A-Z0-9_$#]{2,}\b")
_NOT_NAMES = frozenset({"ORA", "SGA", "PGA", "CPU", "SQL", "FRA", "TEMP", "RMAN", "GB", "MB", "TB", "KB", "YES", "NO",
                        "BLOCKED", "LONG", "DEADLOCK", "RUNNING", "ACTIVE", "INACTIVE", "USER", "WARNING", "CRITICAL"})


def check_model_answer(text: str, outcomes: list[ToolOutcome]) -> str | None:
    """Why a CPU-model answer about readings may not replace the code answer, or None when it may.

    Found with the real 3B model on a synthetic database: it called a 96 % full tablespace "not fully utilized",
    blamed CPU at 25 % for slowness and reported "no ORA errors" beside an ORA-00600. Like the agents' Verifier,
    plain code checks the answer against the evidence before it is shown.
    """
    readings = _readings(outcomes)
    lines = [str(line) for item in readings for line in item.payload.get("lines") or []]
    evidence = " ".join(lines + [item.summary for item in _allowed(outcomes)]
                        + [f"{c.label} {c.detail}" for item in _allowed(outcomes) for c in item.citations])
    if readings and not lines:
        # Seen live: with the reading unavailable, the 3B model still wrote "No ORA errors detected today".
        return "the database reading was not available, so there was nothing to explain"
    if not lines:
        return None
    figures_in_evidence = set(_NUMBER.findall(evidence))
    figures = set(_NUMBER.findall(text))
    unknown = sorted(figure for figure in figures if figure not in figures_in_evidence)
    if unknown:
        return f"it gave figures that are not in the reading ({', '.join(unknown[:3])})"
    if not figures:
        return "it quoted no figure from the reading"
    codes_in_evidence = {code.upper() for code in _ORA_CODE.findall(evidence)}
    stray = sorted({code.upper() for code in _ORA_CODE.findall(text)} - codes_in_evidence)
    if stray:
        return f"it named errors that are not in the reading ({', '.join(stray[:3])})"
    severe = [line for line in flagged(lines) if _SEVERE.search(line)]
    if severe:
        if _DENIAL.search(text):
            return "it denied a problem the reading shows"
        keys = {code.upper() for line in severe for code in _ORA_CODE.findall(line)}
        keys |= {name for line in severe for name in _NAME.findall(line) if name not in _NOT_NAMES}
        if keys and not any(key.lower() in text.lower() for key in keys):
            return "it left out what stands out in the reading"
    return None


def render(answer: StructuredAnswer) -> str:
    text = answer.summary
    if answer.limitations:
        text += "\nLimitations: " + answer.limitations
    if answer.next_steps:
        text += "\nNext steps: " + " ".join(step if step.endswith(".") else f"{step}." for step in answer.next_steps)
    return text
