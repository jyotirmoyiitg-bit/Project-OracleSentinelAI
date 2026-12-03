"""FastAPI lifecycle for APIs and the independent central collector."""

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from sentinel.api.v1.acbs import router as acbs_router
from sentinel.api.v1.admin import router as admin_router
from sentinel.api.v1.agents import router as agents_router
from sentinel.api.v1.audit import router as audit_router
from sentinel.api.v1.auth import router as auth_router
from sentinel.api.v1.chat import router as chat_router
from sentinel.api.v1.compliance import router as compliance_router
from sentinel.api.v1.databases import router
from sentinel.api.v1.events import router as events_router
from sentinel.api.v1.graph import database_graph as database_graph_router
from sentinel.api.v1.graph import router as graph_router
from sentinel.api.v1.incidents import router as incidents_router
from sentinel.api.v1.knowledge import router as knowledge_router
from sentinel.api.v1.operations import router as operations_router
from sentinel.api.v1.privileged import router as privileged_router
from sentinel.auth.middleware import RequireSignIn
from sentinel.auth.service import ensure_bootstrap_operator
from sentinel.collectors.adapters import adapter_for
from sentinel.collectors.alert_flow import AlertEvaluationRunner
from sentinel.collectors.jobs import CollectionRunner
from sentinel.collectors.scheduler import CollectorScheduler
from sentinel.config.secrets import init_resolver
from sentinel.config.settings import Settings, get_settings
from sentinel.config.store import sync_public_config
from sentinel.licensing import configure as configure_license
from sentinel.licensing import current_state as license_state
from sentinel.licensing import licensed
from sentinel.licensing import router as license_router
from sentinel.notifications.smtp import SMTPNotifier
from sentinel.observability.metrics import observe_request, render_metrics
from sentinel.persistence import session as persistence
from sentinel.rules.compliance_store import sync_policy_definitions

logger = logging.getLogger(__name__)
ASGIApp = Callable[..., Awaitable[None]]


class MetricsMiddleware:
    """Record route-template latency. Raw database identifiers are not labels."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, object], receive: ASGIApp, send: ASGIApp) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        started = time.perf_counter()
        status = 500

        async def send_wrapper(message: dict[str, object]) -> None:
            nonlocal status
            if message.get("type") == "http.response.start":
                raw_status = message.get("status")
                status = raw_status if isinstance(raw_status, int) else 500
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            route = scope.get("route")
            path = getattr(route, "path", None) or "unmatched"
            observe_request(str(scope.get("method") or "GET"), str(path), status, time.perf_counter() - started)


class SecurityHeadersMiddleware:
    """Headers every response carries. API answers are never cached or framed."""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: dict[str, object], receive: ASGIApp, send: ASGIApp) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        path = str(scope.get("path") or "")
        extra: list[tuple[bytes, bytes]] = [
            (b"x-content-type-options", b"nosniff"),
            (b"x-frame-options", b"DENY"),
            (b"referrer-policy", b"no-referrer"),
        ]
        if path.startswith("/api/"):
            extra.append((b"cache-control", b"no-store"))
            extra.append((b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'"))
        if self.settings.auth_cookie_secure:
            extra.append((b"strict-transport-security", b"max-age=31536000; includeSubDomains"))

        async def send_wrapper(message: dict[str, object]) -> None:
            if message.get("type") == "http.response.start":
                headers = message.get("headers")
                present = {key.lower() for key, _value in headers} if isinstance(headers, list) else set()
                merged = list(headers) if isinstance(headers, list) else []
                merged.extend(item for item in extra if item[0] not in present)
                message = {**message, "headers": merged}
            await send(message)

        await self.app(scope, receive, send_wrapper)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = app.state.settings
    init_resolver(settings.secret_key)
    persistence.init_db(settings)
    engine, sessions = persistence.engine, persistence.SessionLocal
    if engine is None or sessions is None:
        raise RuntimeError("Database initialization failed")
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            if not inspect(conn).has_table("poll_runs"):
                raise RuntimeError("Phase 2 schema missing; run alembic upgrade head before starting")
            if not inspect(conn).has_table("incidents"):
                raise RuntimeError("Phase 3 schema missing; run alembic upgrade head before starting")
            if not inspect(conn).has_table("policy_results"):
                raise RuntimeError("Phase 4 schema missing; run alembic upgrade head before starting")
            if not inspect(conn).has_table("documents"):
                raise RuntimeError("Phase 5 schema missing; run alembic upgrade head before starting")
            if not inspect(conn).has_table("chat_threads"):
                raise RuntimeError("Phase 6 schema missing; run alembic upgrade head before starting")
            if not inspect(conn).has_table("audit_events"):
                raise RuntimeError("Phase 7 schema missing; run alembic upgrade head before starting")
            if not inspect(conn).has_table("privileged_operations"):
                raise RuntimeError("Phase 8 schema missing; run alembic upgrade head before starting")
            if not inspect(conn).has_table("app_config"):
                raise RuntimeError("Configuration table missing; run alembic upgrade head before starting")
            if not inspect(conn).has_table("evidence_snapshots"):
                raise RuntimeError("Agent tables missing; run alembic upgrade head before starting")
            if settings.auth_required and not inspect(conn).has_table("operator_accounts"):
                raise RuntimeError("Sign-in schema missing; run alembic upgrade head before starting")
        with sessions.begin() as session:
            sync_public_config(session, settings)
            sync_policy_definitions(session)
            if settings.auth_required:
                ensure_bootstrap_operator(session, settings)
        logger.info("License: %s (%s)", license_state().message, license_state().source)
        scheduler = None
        knowledge_scheduler = None
        if settings.scheduler_enabled:
            notifier = SMTPNotifier(settings)
            runner = CollectionRunner(
                sessions, settings, lambda target: adapter_for(target, settings), notifier,
            )
            alert_runner = AlertEvaluationRunner(
                sessions, settings, lambda target: adapter_for(target, settings), notifier,
            )
            scheduler = CollectorScheduler(runner, alert_runner)
            scheduler.start()
        if settings.knowledge_enabled:
            from sentinel.knowledge.service import KnowledgeIndexer, KnowledgeScheduler

            try:
                knowledge_scheduler = KnowledgeScheduler(
                    KnowledgeIndexer(sessions, settings), settings.knowledge_scan_interval_seconds,
                )
                knowledge_scheduler.start()
            except Exception:
                logger.exception("Knowledge scheduler failed to start")
                knowledge_scheduler = None
        agent_scheduler = None
        if settings.scheduler_enabled:
            from sentinel.agents.scheduler import AgentScheduler

            try:
                agent_scheduler = AgentScheduler(settings, sessions)
                agent_scheduler.start()
            except Exception:
                logger.exception("Agent scheduler failed to start")
                agent_scheduler = None
        graph_sampler = None
        if settings.scheduler_enabled:
            from sentinel.graph.sampler import GraphHistorySampler

            try:
                graph_sampler = GraphHistorySampler(settings, sessions)
                graph_sampler.start()
            except Exception:
                logger.exception("Graph history sampler failed to start")
                graph_sampler = None
        # Phase 35: with LOCAL_LLM=code, start the CPU model in the background when its files are verified.
        from sentinel.ai.cpu_runtime import RUNTIME

        RUNTIME.autostart(settings)
        app.state.collector_scheduler = scheduler
        app.state.graph_sampler = graph_sampler
        app.state.agent_scheduler = agent_scheduler
        app.state.session_factory = sessions
        app.state.knowledge_scheduler = knowledge_scheduler
        try:
            yield
        finally:
            if scheduler:
                await asyncio.to_thread(scheduler.stop)
            if knowledge_scheduler:
                await asyncio.to_thread(knowledge_scheduler.stop)
            if agent_scheduler:
                await asyncio.to_thread(agent_scheduler.stop)
            if graph_sampler:
                await asyncio.to_thread(graph_sampler.stop)
    finally:
        from sentinel.adapters.oracle.pool import REGISTRY
        from sentinel.ai.cpu_runtime import RUNTIME as CPU_RUNTIME

        await asyncio.to_thread(REGISTRY.close_all)
        await asyncio.to_thread(CPU_RUNTIME.stop)
        engine.dispose()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan)
    app.state.settings = settings
    app.add_middleware(
        CORSMiddleware, allow_origins=settings.cors_origins,
        allow_credentials=True, allow_methods=["*"], allow_headers=["*"],
    )
    app.add_middleware(RequireSignIn, settings=settings)
    app.add_middleware(SecurityHeadersMiddleware, settings=settings)
    configure_license(app, settings)
    # Sign-in and the License page stay open. Everything else needs Oracle Sentinel in the key, and some routers one feature.
    app.include_router(auth_router)
    app.include_router(license_router)
    app.include_router(router, dependencies=[licensed()])
    app.include_router(incidents_router, dependencies=[licensed("incidents")])
    app.include_router(events_router, dependencies=[licensed()])
    app.include_router(compliance_router, dependencies=[licensed("compliance")])
    app.include_router(knowledge_router, dependencies=[licensed("knowledge")])
    app.include_router(chat_router, dependencies=[licensed("copilot")])
    app.include_router(operations_router, dependencies=[licensed("operations")])
    app.include_router(privileged_router, dependencies=[licensed("operations")])
    app.include_router(audit_router, dependencies=[licensed()])
    app.include_router(admin_router, dependencies=[licensed()])
    app.include_router(agents_router, dependencies=[licensed("agents")])
    app.include_router(graph_router, dependencies=[licensed("graphdb")])
    app.include_router(database_graph_router, dependencies=[licensed("graphdb")])
    # Phase 31: the ACBS EOD tab. Its router also needs ACBS Sentinel in the key (acbs_licensed on the router).
    app.include_router(acbs_router, dependencies=[licensed()])
    app.add_middleware(MetricsMiddleware)

    @app.get("/health/live")
    def health_live() -> dict[str, str]:
        return {"status": "alive"}

    @app.get("/health/ready")
    def health_ready() -> dict[str, str]:
        try:
            if persistence.engine is None:
                raise RuntimeError("Database is not initialized")
            with persistence.engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except (SQLAlchemyError, RuntimeError) as exc:
            logger.error("Readiness failed: %s", type(exc).__name__)
            raise HTTPException(503, "Database not ready") from exc
        return {"status": "ready", "database": "connected"}

    @app.get("/metrics")
    def metrics() -> Response:
        return Response(render_metrics(), media_type="text/plain; version=0.0.4")

    return app


app = create_app()
