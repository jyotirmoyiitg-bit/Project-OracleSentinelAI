"""Phase 35: LOCAL_LLM=code. Answers are built in code; an optional CPU model (llama.cpp) may replace them in time."""

import asyncio
import hashlib
import json
import time
import uuid
from pathlib import Path

import httpx
import pytest

from sentinel.ai import composer, cpu_files
from sentinel.ai.cpu_runtime import CpuRuntime, server_arguments
from sentinel.ai.gateway import ChatGateway, build_gateway
from sentinel.ai.orchestrator import Orchestrator
from sentinel.ai.providers.cpu import CpuChatProvider
from sentinel.ai.sql_templates import choose
from sentinel.ai.types import ModelReply, ToolOutcome
from sentinel.config.settings import Settings
from sentinel.knowledge.acl import Caller
from sentinel.knowledge.embeddings import CpuEmbeddingProvider, HashingEmbeddingProvider, build_embedding_provider
from sentinel.persistence.models import ChatThread
from tests.api.test_config import _client

OPERATOR = Caller("operator", "olga")
NOT_ANSWERING = "language model is not answering"


def _reading(lines: list[str], summary: str = "4 tablespaces read.", status: str = "ok") -> ToolOutcome:
    return ToolOutcome("get_tablespace_pressure", "allowed", summary, [], {"lines": lines, "status": status})


# ---- the composer ------------------------------------------------------------------------------------------


def test_a_reading_answer_leads_with_what_stands_out_and_names_the_tab() -> None:
    answer = composer.compose(None, "How full are the tablespaces?", "question", [
        _reading(["SYSTEM 40% used", "USERS 96% used of 2 GB (critical)", "UNDOTBS1 12% used"]),
    ], [])
    assert answer.kind == "code" and answer.confidence == "high"
    assert answer.summary.startswith("4 tablespaces read.")
    assert "What stands out:\n\n- USERS 96% used of 2 GB (critical)" in answer.summary
    assert "SYSTEM 40%" not in answer.summary.split("What stands out")[1]
    assert answer.next_steps[0].startswith("Open StorageDB")
    assert composer.CODE_LABEL in answer.limitations


def test_an_unavailable_reading_is_a_limitation_not_a_guess() -> None:
    answer = composer.compose(None, "How full are the tablespaces?", "question", [
        _reading([], "The reading needs SELECT on DBA_DATA_FILES.", status="permission"),
    ], [])
    assert answer.confidence == "low" and "No reading or stored record answers" in answer.summary
    assert "DBA_DATA_FILES" in answer.limitations


def test_a_concept_uses_the_built_in_note_and_the_best_manual_sentences() -> None:
    passages = ToolOutcome("search_knowledge", "allowed", "2 cited document passages.", [], {"items": [{
        "document": "ora-19c-manual/admin.pdf", "excerpt": (
            "Undo records are used to roll back transactions. The fast recovery area is a location for "
            "backup and recovery files. Its size is set by DB_RECOVERY_FILE_DEST_SIZE."
        ), "authoritative_policy": False,
    }]})
    answer = composer.compose("concept", "What is the fast recovery area and its size?", "question", [passages], [])
    assert answer.summary.startswith("The fast recovery area holds archived logs")
    assert "General Oracle guidance" in answer.summary
    assert "- The fast recovery area is a location for backup and recovery files. (ora-19c-manual/admin.pdf)" in answer.summary
    assert "Undo records" not in answer.summary and answer.confidence == "medium"


def test_the_longest_term_picks_the_note() -> None:
    note = composer.find_note("Why do I get ORA-01555 snapshot too old on undo?")
    assert note is not None and note["key"] == "ora_01555"
    assert composer.find_note("hello there") is None


def test_a_company_requirement_comes_only_from_a_policy_passage() -> None:
    manual_only = ToolOutcome("search_knowledge", "allowed", "1 passage.", [], {"items": [
        {"document": "ora-19c-manual/x.pdf", "excerpt": "ARCHIVELOG mode is recommended for production.", "authoritative_policy": False},
    ]})
    refused = composer.compose("policy", "Must production run in ARCHIVELOG mode?", "question", [manual_only], [])
    assert "cannot be established" in refused.summary and refused.confidence == "low"
    policy = ToolOutcome("search_knowledge", "allowed", "1 passage.", [], {"items": [
        {"document": "Policy/archivelog-standard.md", "excerpt": "Every production Oracle database must run in ARCHIVELOG mode.",
         "authoritative_policy": True},
    ]})
    stated = composer.compose("policy", "Must production run in ARCHIVELOG mode?", "question", [policy], [])
    assert stated.summary.startswith("Company policy says:\n\n- Every production Oracle database must run in ARCHIVELOG mode.")


def test_sql_drafts_are_shown_never_run_and_never_use_awr() -> None:
    answer = composer.compose("sql", "Give me SQL for blocking sessions", "question", [], [])
    assert "Blocking sessions" in answer.summary and "```sql" in answer.summary and "not run" in answer.limitations
    assert choose("what is the weather") is None
    assert "Drafts Sentinel can show" in composer.compose("sql", "SQL for the weather", "question", [], []).summary
    from sentinel.ai.sql_templates import TEMPLATES

    for template in TEMPLATES:
        lowered = template.sql.lower()
        assert lowered.lstrip().startswith(("select", "with")), template.key
        assert not any(word in lowered for word in ("dba_hist", "v$active_session_history", " insert ", " update ", " delete ", "alter ", "drop "))


def test_a_change_is_explained_as_a_proposal() -> None:
    answer = composer.compose("change", "Please add a datafile to USERS", "operation_proposal", [], [])
    assert "does not change databases" in answer.summary and "tablespace-extension proposal" in answer.summary


# ---- the orchestrator in code mode -------------------------------------------------------------------------


class _Model:
    name = "local"
    model = "stub (CPU)"

    def __init__(self, delay: float = 0.0, ready: bool = True,
                 text: str = "Written by the CPU model: database CPU is 25 percent of database time.") -> None:
        self.delay = delay
        self.ready = ready
        self.calls = 0
        self.text = text

    async def generate(self, messages, *, tools, structured_schema, correlation_id):
        del messages, tools, correlation_id
        self.calls += 1
        await asyncio.sleep(self.delay)
        if structured_schema and "routes" in structured_schema.get("properties", {}):
            return ModelReply(json.dumps({"routes": ["database"], "readings": []}), 1, 1, self.name, self.model)
        return ModelReply(json.dumps({"assessment": self.text, "confidence": "medium"}), 1, 5, self.name, self.model)

    async def health(self):
        return {"status": "ok"}


def _ask(sessions, settings, model, target_id: str | None, question: str, wait: int | None = None, **changes):
    applied = settings.model_copy(update={"ai_enabled": True, "ai_provider": "local", "local_llm": "code", **changes})
    with sessions.begin() as session:
        thread = ChatThread(principal=OPERATOR.principal, role=OPERATOR.role,
                            scope_type="database" if target_id else "fleet", scope_id=target_id, provider="local", model="stub")
        session.add(thread)
        session.flush()
        thread_id = thread.id
    worker = Orchestrator(applied, ChatGateway(model, "disclosure", True), wait_seconds=wait)
    with sessions.begin() as session:
        return asyncio.run(worker.answer(session, session.get(ChatThread, thread_id), OPERATOR, question))


@pytest.mark.parametrize("question", [
    "How full are the tablespaces?",
    "What is the fast recovery area?",
    "Write SQL to find blocking sessions",
    "Please resize the USERS datafile",
    "Is the database healthy?",
    "Why is the database slow?",
])
def test_code_mode_answers_every_route_without_a_model(settings, sessions, make_target, question) -> None:
    target_id = str(make_target(alias="SYNTHETIC_PDB"))
    model = _Model(ready=False)
    answer = _ask(sessions, settings, model, target_id, question)
    assert NOT_ANSWERING not in answer.content
    assert answer.llm_used is False and model.calls == 0
    assert answer.provider_status in {"code", "answered", "denied"}
    if answer.provider_status == "code":
        assert answer.structured["kind"] == "code"


def test_the_cpu_model_does_not_route_unless_allowed(settings, sessions, make_target) -> None:
    target_id = str(make_target(alias="SYNTHETIC_PDB"))
    model = _Model()
    answer = _ask(sessions, settings, model, target_id, "Tell me something odd about this database")
    assert answer.structured.get("routed_by") != "supervisor"
    routed = _Model()
    _ask(sessions, settings, routed, target_id, "Tell me something odd about this database", code_llm_supervisor=True)
    assert routed.calls >= 1


def test_a_slow_cpu_model_gives_way_to_the_code_answer_and_a_fast_one_replaces_it(settings, sessions, make_target) -> None:
    target_id = str(make_target(alias="SYNTHETIC_PDB"))
    started = time.perf_counter()
    slow = _ask(sessions, settings, _Model(delay=3), target_id, "Why is the database slow?", wait=1)
    assert time.perf_counter() - started < 3
    assert slow.llm_used is False and slow.provider_status == "code"
    assert "did not answer within 1 seconds" in slow.structured["limitations"]
    fast = _ask(sessions, settings, _Model(delay=0), target_id, "Why is the database slow?", wait=5)
    assert fast.llm_used is True and "Written by the CPU model" in fast.content


def test_a_change_request_in_fleet_chat_is_not_read_as_a_size_question(settings, sessions) -> None:
    answer = _ask(sessions, settings, _Model(ready=False), None, "Please add 10 GB to the USERS tablespace")
    assert "does not change databases" in answer.content and "tablespace-extension proposal" in answer.content


def test_the_cpu_model_never_replaces_a_vetted_code_answer(settings, sessions, make_target) -> None:
    """The real 3B model misdefined ORA-01555 and wrote its own SQL; notes, drafts and proposals stand."""
    target_id = str(make_target(alias="SYNTHETIC_PDB"))
    for question in ("Explain ORA-01555", "Write SQL to find blocking sessions", "Please add 10 GB to the USERS tablespace"):
        model = _Model()
        answer = _ask(sessions, settings, model, target_id, question)
        assert answer.llm_used is False and answer.provider_status == "code", question
    assert composer.model_may_refine("concept", "What does the DBMS_REDEFINITION package do?")
    assert not composer.model_may_refine("concept", "What is the SGA?")
    assert composer.model_may_refine(None, "How full are the tablespaces?")


def test_a_cpu_answer_that_contradicts_the_reading_is_not_shown(settings, sessions, make_target) -> None:
    """Seen with the real 3B model: "not fully utilized" for a 96 % tablespace, "no ORA errors" beside ORA-00600."""
    target_id = str(make_target(alias="SYNTHETIC_PDB"))
    for question, wrong in (
        ("How full are the tablespaces?", "The tablespaces are not fully utilized."),
        ("Any ORA errors today?", "No ORA errors detected today."),
        ("How full are the tablespaces?", "USERS is 99 percent used."),
    ):
        answer = _ask(sessions, settings, _Model(text=wrong), target_id, question)
        assert answer.llm_used is False and answer.provider_status == "code", question
        assert "The CPU model's answer was not used because" in answer.structured["limitations"]
        assert wrong not in answer.content
    good = _ask(sessions, settings, _Model(text="USERS is 96.0 percent used of 1.0 GB and is close to its limit."),
                target_id, "How full are the tablespaces?")
    assert good.llm_used is True


def test_a_cpu_answer_is_never_used_when_the_reading_was_unavailable() -> None:
    """Seen live: Oracle could not be read and the 3B model still answered "No ORA errors detected today"."""
    unavailable = [ToolOutcome("get_recent_ora_errors", "allowed", "The database could not be read just now.", [],
                               {"lines": [], "status": "unavailable"})]
    assert composer.check_model_answer("No ORA errors detected today.", unavailable) == (
        "the database reading was not available, so there was nothing to explain"
    )
    assert composer.check_model_answer("ARCHIVELOG keeps redo for recovery.", []) is None


def test_ollama_mode_is_unchanged(settings, sessions, make_target) -> None:
    target_id = str(make_target(alias="SYNTHETIC_PDB"))
    applied = settings.model_copy(update={"ai_enabled": True, "ai_provider": "local", "local_llm": "ollama"})
    assert build_gateway(applied).provider.__class__.__name__ == "LocalChatProvider"
    answer = _ask(sessions, settings, _Model(), target_id, "What is undo?", local_llm="ollama")
    assert answer.llm_used is True


# ---- CPU provider, runtime and files -----------------------------------------------------------------------


def test_the_cpu_provider_is_local_and_only_available_while_running(settings) -> None:
    code = settings.model_copy(update={"ai_enabled": True, "ai_provider": "local", "local_llm": "code"})
    gateway = build_gateway(code)
    assert gateway.name == "local" and gateway.available is False  # no llama-server is running in tests

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["response_format"]["type"] == "json_object" and request.url.path == "/v1/chat/completions"
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"assessment": "ok"}'}}],
                                         "usage": {"prompt_tokens": 7, "completion_tokens": 3}})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = CpuChatProvider(code, client)
    reply = asyncio.run(provider.generate([{"role": "user", "content": "x"}], tools=None, structured_schema=None, correlation_id="t"))
    assert (reply.content, reply.prompt_tokens, reply.completion_tokens, reply.provider) == ('{"assessment": "ok"}', 7, 3, "local")


def test_runtime_none_or_missing_files_start_nothing(settings, tmp_path) -> None:
    runtime = CpuRuntime()
    with pytest.raises(RuntimeError, match="not allowed"):
        runtime.start(settings.model_copy(update={"local_llm": "code", "code_llm_runtime": "none"}))
    with pytest.raises(RuntimeError, match="missing or not verified"):
        runtime.start(settings.model_copy(update={"local_llm": "code", "code_llm_dir": str(tmp_path)}))
    assert runtime.status(settings)["processes"] == {}


def test_server_arguments_bind_to_loopback(settings, tmp_path) -> None:
    code = settings.model_copy(update={"code_llm_dir": str(tmp_path), "code_llm_threads": 6, "code_llm_port": 8091})
    chat = server_arguments(code, "chat")
    assert chat[0].endswith("llama-server.exe") and chat[chat.index("--host") + 1] == "127.0.0.1"
    assert chat[chat.index("--port") + 1] == "8091" and chat[chat.index("-t") + 1] == "6"
    embed = server_arguments(code, "embed")
    assert "--embedding" in embed and embed[embed.index("--port") + 1] == "8092"


def _manifest(folder: Path, files: dict[str, bytes], *, wrong: str = "") -> None:
    entries = []
    for name, content in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        digest = hashlib.sha256(b"other" if name == wrong else content).hexdigest()
        role = "runtime" if name.startswith("llama.cpp/") else "embed" if "nomic" in name else "model"
        entries.append({"name": name, "role": role, "size": len(content), "sha256": digest})
    (folder / "manifest.json").write_text(json.dumps({"files": entries}), encoding="utf-8")


FILES = {
    "llama.cpp/llama-server.exe": b"MZ server", "llama.cpp/ggml.dll": b"dll",
    "qwen2.5-coder-3b-instruct-q4_k_m.gguf": b"GGUF model", "nomic-embed-text-v1.5.Q8_0.gguf": b"GGUF embed",
}


def test_verify_reports_every_file_and_which_roles_are_usable(settings, tmp_path) -> None:
    _manifest(tmp_path, FILES, wrong="nomic-embed-text-v1.5.Q8_0.gguf")
    result = cpu_files.verify(settings.model_copy(update={"code_llm_dir": str(tmp_path)}))
    states = {item["name"]: item["state"] for item in result["files"]}
    assert states["qwen2.5-coder-3b-instruct-q4_k_m.gguf"] == "verified"
    assert states["nomic-embed-text-v1.5.Q8_0.gguf"] == "wrong_hash"
    assert result["ready"] == {"runtime": True, "model": True, "embed": False}


def test_a_manifest_written_by_windows_powershell_with_a_bom_is_read(tmp_path) -> None:
    entry = {"name": "model.gguf", "role": "model", "size": 1, "sha256": "a" * 64}
    (tmp_path / "manifest.json").write_bytes(b"\xef\xbb\xbf" + json.dumps({"files": [entry]}).encode())
    assert cpu_files.read_manifest(tmp_path)[0]["name"] == "model.gguf"


def test_a_manifest_cannot_reach_outside_the_model_folder(tmp_path) -> None:
    (tmp_path / "manifest.json").write_text(json.dumps({"files": [{"name": "../evil.exe", "sha256": "a" * 64}]}))
    with pytest.raises(cpu_files.ModelFilesError, match="outside"):
        cpu_files.read_manifest(tmp_path)


def test_import_copies_and_verifies_and_refuses_a_bad_copy(settings, tmp_path) -> None:
    source, target = tmp_path / "usb", tmp_path / "models"
    source.mkdir()
    _manifest(source, FILES)
    code = settings.model_copy(update={"code_llm_dir": str(target)})
    importer = cpu_files.Importer()
    importer.start(code, str(source))
    for _ in range(100):
        if importer.status()["state"] != "running":
            break
        time.sleep(0.05)
    assert importer.status()["state"] == "done"
    assert cpu_files.verify(code)["ready"] == {"runtime": True, "model": True, "embed": True}
    bad_source = tmp_path / "bad"
    bad_source.mkdir()
    _manifest(bad_source, {"qwen2.5-coder-3b-instruct-q4_k_m.gguf": b"tampered"}, wrong="qwen2.5-coder-3b-instruct-q4_k_m.gguf")
    other = cpu_files.Importer()
    other.start(settings.model_copy(update={"code_llm_dir": str(tmp_path / "models2")}), str(bad_source))
    for _ in range(100):
        if other.status()["state"] != "running":
            break
        time.sleep(0.05)
    assert other.status()["state"] == "failed" and "SHA-256" in other.status()["message"]
    assert not (tmp_path / "models2" / "qwen2.5-coder-3b-instruct-q4_k_m.gguf").exists()
    with pytest.raises(cpu_files.ModelFilesError, match="full path"):
        importer.start(code, "relative/folder")


def test_code_mode_embeddings_use_the_cpu_model_or_word_hashing(settings) -> None:
    code = settings.model_copy(update={"local_llm": "code", "embedding_provider": "ollama"})
    assert isinstance(build_embedding_provider(code), CpuEmbeddingProvider)
    assert isinstance(build_embedding_provider(code.model_copy(update={"code_llm_embed_file": ""})), HashingEmbeddingProvider)
    assert type(build_embedding_provider(settings.model_copy(update={"embedding_provider": "local"}))) is HashingEmbeddingProvider


def test_admin_cpu_model_endpoints_need_permissions(settings, sessions, tmp_path) -> None:
    settings.code_llm_dir = str(tmp_path)
    client = _client(settings, sessions)
    try:
        denied = client.get("/api/v1/admin/cpu-model", headers={"X-Sentinel-Role": "operator", "X-Sentinel-Principal": "olga"})
        status = client.get("/api/v1/admin/cpu-model", headers={"X-Sentinel-Role": "admin", "X-Sentinel-Principal": "sentinel"})
        start = client.post("/api/v1/admin/cpu-model/start", headers={"X-Sentinel-Role": "admin", "X-Sentinel-Principal": "sentinel"})
        bad = client.post("/api/v1/admin/cpu-model/import", json={"folder": str(tmp_path / "nowhere")},
                          headers={"X-Sentinel-Role": "admin", "X-Sentinel-Principal": "sentinel"})
    finally:
        client.__exit__(None, None, None)
    assert denied.status_code == 403
    body = status.json()
    assert status.status_code == 200 and body["files"]["manifest"] is False and body["processes"] == {}
    assert start.status_code == 400 and "LOCAL_LLM is not code" in start.json()["detail"]
    assert bad.status_code == 400 and "does not exist" in bad.json()["detail"]


def test_settings_accept_only_the_two_modes() -> None:
    assert Settings(_env_file=None).local_llm == "ollama"
    with pytest.raises(ValueError):
        Settings(_env_file=None, local_llm="lmstudio")
    with pytest.raises(ValueError):
        Settings(_env_file=None, code_llm_runtime="onnx")
    assert uuid.UUID(int=0)  # keeps the uuid import used by helpers in this module
