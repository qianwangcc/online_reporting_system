from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.routers import admin, auth, cases, catalog, jobs
from platform_core.bootstrap import prepare_database
from platform_core.errors import PlatformError
from platform_core.runtime import build_context
from platform_core.settings import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        prepare_database(app.state.ctx)
        yield

    app = FastAPI(title="Standard Genetics Reporting", lifespan=lifespan)
    app.state.ctx = build_context(settings)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(auth.router)
    app.include_router(catalog.router)
    app.include_router(cases.router)
    app.include_router(jobs.router)
    app.include_router(admin.router)

    @app.exception_handler(PlatformError)
    def handle_platform_error(_request, exc: PlatformError):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

    @app.get("/api/health")
    def health():
        return {"ok": True}

    return app


app = create_app()
