from contextlib import asynccontextmanager
import logging
import os

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .catalog import ROOT, Repository, read_catalog
from .engine import analyze
from .models import Analysis, AnalysisRequest, Input, Key
from .rls import DmtRequest, adapt

logger = logging.getLogger("uvicorn.error")


class DmtResponse(Input):
    warnings: list[str]
    mapped_terms: dict[str, str]
    analysis: Analysis


def create_app(db=None):
    repository = Repository(db or os.getenv("VERDICT_DB", ROOT / ".verdict" / "catalog.sqlite3"))

    @asynccontextmanager
    async def lifespan(app):
        repository.initialize(read_catalog(ROOT / "data" / "catalog.json"))
        yield

    app = FastAPI(title="ВЕРДИКТ для РЛС ДМТ", version=__version__, lifespan=lifespan)
    web = ROOT / "verdict_rls" / "web"
    app.mount("/static", StaticFiles(directory=web), name="static")

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request: Request, exception: RequestValidationError):
        return JSONResponse(status_code=422, content={"detail": [
            {"loc": list(item["loc"]), "msg": item["msg"], "type": item["type"]}
            for item in exception.errors()
        ]})

    def get_catalog(version=None):
        try:
            return repository.get(version)
        except KeyError:
            raise HTTPException(404, "Версия базы не установлена") from None

    def run(patient, version):
        catalog, digest = get_catalog(version)
        result = analyze(patient, catalog, digest)
        logger.info("analysis version=%s applied_rules=%s",
                    result.catalog_version, ",".join(check.rule_id for check in result.checks
                                                    if check.state == "applicable"))
        return result

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(web / "index.html")

    @app.get("/health")
    def health():
        catalog, digest = get_catalog()
        return {"status": "ok", "catalog_version": catalog.version, "sha256": digest}

    @app.get("/api/v1/demo")
    def demo():
        return FileResponse(ROOT / "examples" / "patient.json", media_type="application/json")

    @app.get("/api/v1/sources/{source_id}")
    def source(source_id: Key, version: Key | None = None):
        catalog, _ = get_catalog(version)
        for document in catalog.sources:
            if document.id == source_id:
                return document
        raise HTTPException(404, "Источник отсутствует в этой версии")

    @app.post("/api/v1/analyses", response_model=Analysis)
    def analyses(request: AnalysisRequest):
        return run(request.patient, request.catalog_version)

    @app.post("/api/v1/rls-dmt/analyses", response_model=DmtResponse)
    def dmt_analyses(request: DmtRequest):
        try:
            patient, warnings, mapped_terms = adapt(request)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        return DmtResponse(warnings=warnings, mapped_terms=mapped_terms,
                           analysis=run(patient, request.catalog_version))

    return app


app = create_app()
