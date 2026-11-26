"""Builds the FastAPI app. Tests pass their own settings and gateway."""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from acbs_sentinel import licensing
from acbs_sentinel.api import router
from acbs_sentinel.oracle import Gateway, OracleGateway
from acbs_sentinel.settings import Settings, get_settings
from acbs_sentinel.store import Store
from acbs_sentinel.synthetic import SyntheticGateway


def create_app(settings: Settings | None = None, gateway: Gateway | None = None) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(level=logging.INFO)
    app = FastAPI(title=settings.app_name, version=settings.app_version)
    app.state.settings = settings
    app.state.store = Store(settings.database_url)
    if gateway is None:
        if settings.synthetic_mode:
            try:
                aliases = OracleGateway(settings).aliases()
            except Exception:  # noqa: BLE001 - an unreadable tnsnames.ora leaves only the demo alias
                aliases = []
            gateway = SyntheticGateway(["ACBSDEMO", *aliases])
        else:
            gateway = OracleGateway(settings)
    app.state.gateway = gateway
    licensing.configure(app, settings)
    app.add_middleware(
        CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Content-Type"],
    )
    app.include_router(router)
    return app

