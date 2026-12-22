"""FastAPI application: `uvicorn app.main:app`."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .api.routes import router
from .config import get_settings
from .context import AppContext, build_context
from .services import ServiceError, bootstrap

log = logging.getLogger("app")


def create_app(ctx: AppContext | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        context = ctx or build_context(get_settings())
        secret = context.settings.session_secret.get_secret_value()
        if context.settings.environment != "development" and \
                (len(secret) < 32 or secret == "dev-only-change-me"):
            raise RuntimeError("SESSION_SECRET must be set to a random value of 32+ characters.")
        context.db.create_all()
        bootstrap(context)
        app.state.ctx = context
        stop = None
        if context.settings.run_worker_in_process:
            from .worker import start_in_thread

            stop = start_in_thread(context)
        yield
        if stop:
            stop.set()

    # The interactive API documentation is for development; in production it would only
    # describe the attack surface to anyone on the internet.
    public = (ctx.settings if ctx else get_settings()).environment == "production"
    app = FastAPI(title="CV Review", lifespan=lifespan, redoc_url=None,
                  docs_url=None if public else "/api/docs",
                  openapi_url=None if public else "/api/openapi.json")

    @app.exception_handler(ServiceError)
    async def service_error(_: Request, exc: ServiceError):
        return JSONResponse({"detail": str(exc)}, status_code=exc.status)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers.setdefault("X-Frame-Options", "DENY")  # the CV viewer allows SAMEORIGIN
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    app.include_router(router)
    return app


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
app = create_app()
