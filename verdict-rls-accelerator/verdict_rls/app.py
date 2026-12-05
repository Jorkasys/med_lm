import asyncio
from contextlib import asynccontextmanager, suppress
from ipaddress import ip_address
import logging
import os
from secrets import compare_digest
from typing import Annotated, Literal
from urllib.error import URLError

from fastapi import Depends, FastAPI, Header, HTTPException, Path, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.security import APIKeyHeader
from pydantic import ValidationError
from fastapi.staticfiles import StaticFiles

from . import __version__
from .catalog import ROOT, Passage, Repository, Source, read_catalog
from .engine import analyze
from .fhir import FhirDictionary, FhirRequest, adapt_fhir
from .integrations import (
    MIS_SYSTEMS, ImportedCase, ImportWarning, MisJsonRequest, MisReport, MisRlsRequest, OnecRequest, adapt_onec,
)
from .models import Analysis, AnalysisRequest, Input, Key
from .reference_update import refresh_reference, sync_status
from .reference import Reference
from .reference_html import render_document
from .rls import DmtRequest, adapt
from .therapy import ExtendedReport, ExtendedRequest, extended_analysis, select_therapy, suggestions
from .workbench import Draft, ModelDraftRequest, compare_revision, graph_candidates, model_draft, preview, source_info

logger = logging.getLogger("uvicorn.error")
mis_api_key = APIKeyHeader(name="X-Verdict-MIS-Key", auto_error=False)
Revision = Annotated[str, Path(pattern=r"^\d+_\d+$", max_length=32)]


class EvidencePassage(Input):
    source_id: str
    edition: str
    url: str
    sha256: str
    passage: Passage


class ProductOption(Input):
    label: str
    aliases: list[str]
    formulation: Key | None = None


class InputOptions(Input):
    catalog_version: str
    medications: list[ProductOption]


class DmtResponse(Input):
    warnings: list[str]
    mapped_terms: dict[str, str]
    analysis: Analysis


def create_app(db=None, reference_db=None, *, seed=None, fhir_map=None, auto_sync=False):
    repository = Repository(db or os.getenv("VERDICT_DB", ROOT / ".verdict" / "catalog.sqlite3"))
    reference = Reference(reference_db or os.getenv("VERDICT_REFERENCE_DB", ROOT / ".verdict" / "reference.sqlite3"))

    @asynccontextmanager
    async def lifespan(app):
        app.state.fhir_dictionary = FhirDictionary.load(fhir_map or os.getenv("VERDICT_FHIR_MAP"))
        repository.initialize(seed or read_catalog(ROOT / "data" / "catalog.json"))
        if seed is None:
            for path in sorted((ROOT / "data" / "versions").glob("*.json")):
                repository.install(read_catalog(path))
        updater = asyncio.create_task(refresh_reference(reference.path)) if auto_sync else None
        try:
            yield
        finally:
            if updater:
                updater.cancel()
                with suppress(asyncio.CancelledError):
                    await updater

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

    def therapy_snapshot(catalog, digest, version=None):
        try:
            return select_therapy(catalog, digest, version)
        except KeyError:
            raise HTTPException(404, "Версия графа отсутствует") from None
        except ValueError as error:
            raise HTTPException(409, str(error)) from None

    def run_extended(patient, catalog_version, therapy_version):
        catalog, digest = get_catalog(catalog_version)
        graph, graph_digest = therapy_snapshot(catalog, digest, therapy_version)
        return extended_analysis(patient, catalog, digest, graph, graph_digest)

    @app.post("/api/v1/analyses/extended", response_model=ExtendedReport)
    def expanded(request: ExtendedRequest):
        return run_extended(request.patient, request.catalog_version, request.therapy_version)

    def integration_access(key: Annotated[str | None, Depends(mis_api_key)]):
        required = os.getenv("VERDICT_MIS_KEY")
        if required and (not key or not compare_digest(required.encode(), key.encode())):
            raise HTTPException(401, "Требуется ключ интеграции")

    @app.get("/api/v1/integrations/profiles", tags=["МИС"])
    def integration_profiles():
        prefix = "/api/v1/integrations"
        dictionary = app.state.fhir_dictionary
        return {
            "profiles": [
                {"id": "json", "url": f"{prefix}/json/analyses", "format": "PatientCase"},
                {"id": "onec", "url": f"{prefix}/onec/analyses", "format": "Verdict 1C gateway v1"},
                {"id": "fhir-r4", "url": f"{prefix}/fhir-r4/analyses", "format": "FHIR R4 Bundle"},
                {"id": "rls-dmt", "url": f"{prefix}/rls-dmt/analyses", "format": "RLS public request"},
            ],
            "systems": MIS_SYSTEMS,
            "authentication_required": bool(os.getenv("VERDICT_MIS_KEY")),
            "fhir_mapping_version": dictionary.version,
            "fhir_mapping_sha256": dictionary.digest,
        }

    def integration_report(imported, request, system, profile, mapping=None):
        patient = imported.patient
        result = run_extended(patient, request.catalog_version, request.therapy_version)
        return MisReport(
            source_system=system, profile=profile,
            mapping_version=mapping.version if mapping else None, mapping_sha256=mapping.digest if mapping else None,
            diagnoses_complete=patient.diagnoses is not None and patient.diagnoses_complete,
            medication_list_complete=result.medication_list_complete,
            warnings=imported.warnings, report=result,
        )

    def convert_case(adapter, *args):
        try:
            return adapter(*args)
        except ValidationError as exc:
            detail = [{"loc": ["case", *err["loc"]], "type": err["type"], "msg": "Недопустимое значение после преобразования"}
                      for err in exc.errors()]
            raise HTTPException(422, detail) from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    @app.post("/api/v1/integrations/json/analyses", response_model=MisReport,
              dependencies=[Depends(integration_access)], tags=["МИС"])
    def integration_json(request: MisJsonRequest):
        return integration_report(ImportedCase(request.patient, []), request, request.source_system, "json")

    @app.post("/api/v1/integrations/onec/analyses", response_model=MisReport,
              dependencies=[Depends(integration_access)], tags=["МИС"])
    def integration_onec(request: OnecRequest):
        imported = convert_case(adapt_onec, request)
        return integration_report(imported, request, "onec", "onec")

    @app.post("/api/v1/integrations/fhir-r4/analyses", response_model=MisReport,
              dependencies=[Depends(integration_access)], tags=["МИС"])
    def integration_fhir(request: FhirRequest):
        dictionary = app.state.fhir_dictionary
        imported = convert_case(adapt_fhir, request, dictionary)
        return integration_report(imported, request, request.source_system, "fhir-r4", dictionary)

    @app.post("/api/v1/integrations/rls-dmt/analyses", response_model=MisReport,
              dependencies=[Depends(integration_access)], tags=["МИС"])
    def integration_rls(request: MisRlsRequest):
        patient, warnings, _ = convert_case(adapt, request)
        notices = [ImportWarning(code="rls_mapping", path="payload", message=warning) for warning in warnings]
        return integration_report(ImportedCase(patient, notices), request, "rls-dmt", "rls-dmt")

    @app.get("/api/v1/therapy/options")
    def therapy_options(query: Annotated[str, Query(max_length=160)], version: Key | None = None):
        catalog, digest = get_catalog(version)
        graph, _ = therapy_snapshot(catalog, digest)
        products = [*catalog.products, *(graph.products if graph else [])]
        return {"medications": suggestions(query, products) if query.strip() else
                sorted({item.label for item in products})}

    def editor_access(request, token=None):
        key = os.getenv("VERDICT_EDITOR_KEY")
        try:
            local_client = request.client is not None and ip_address(request.client.host).is_loopback
        except ValueError:
            local_client = False
        if not key or not local_client:
            raise HTTPException(404, "Редактор не включён на этом адресе")
        if token is not None and not compare_digest(key.encode(), token.encode()):
            raise HTTPException(403, "Введите локальный ключ редактора")

    @app.get("/editor", include_in_schema=False)
    def editor(request: Request):
        editor_access(request)
        return FileResponse(web / "editor.html")

    @app.get("/api/v1/editor/source/{revision}")
    def editor_source(revision: Revision, request: Request, section: Key | None = None,
                      x_editor_key: str = Header(default="", max_length=512)):
        editor_access(request, x_editor_key)
        try:
            return source_info(reference, revision, section)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None

    @app.post("/api/v1/editor/preview")
    def editor_preview(draft: Draft, request: Request, x_editor_key: str = Header(default="", max_length=512)):
        editor_access(request, x_editor_key)
        catalog, _ = get_catalog(draft.catalog_version)
        try:
            result, _ = preview(reference, catalog, draft)
            return result
        except ValueError as error:
            raise HTTPException(422, str(error)) from None

    @app.post("/api/v1/editor/compare/{revision}")
    def editor_compare(revision: Revision, draft: Draft, request: Request,
                       x_editor_key: str = Header(default="", max_length=512)):
        editor_access(request, x_editor_key)
        try:
            return compare_revision(reference, draft, revision)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None

    @app.post("/api/v1/editor/model-draft")
    def editor_model(body: ModelDraftRequest, request: Request, x_editor_key: str = Header(default="", max_length=512)):
        editor_access(request, x_editor_key)
        try:
            return model_draft(reference, body)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        except (URLError, TimeoutError):
            raise HTTPException(503, "Локальная модель Оллама недоступна") from None

    @app.get("/api/v1/editor/candidates")
    def editor_candidates(request: Request, x_editor_key: str = Header(default="", max_length=512)):
        editor_access(request, x_editor_key)
        catalog, digest = get_catalog()
        bundle, _ = therapy_snapshot(catalog, digest)
        return {"candidates": graph_candidates(catalog, bundle)}

    @app.get("/guidelines", include_in_schema=False)
    def guidelines():
        return FileResponse(web / "guidelines.html")

    @app.get("/guidelines/{revision}", include_in_schema=False, response_class=HTMLResponse)
    def read_guideline(revision: Revision):
        value = reference.sections(revision)
        if value is None:
            raise HTTPException(404, "Текст этой редакции отсутствует в локальном справочнике")
        digest, title, sections, status = value
        return HTMLResponse(render_document(revision, title, sections, status, reference.has_pdf(revision)), headers={
            "Content-Security-Policy": "default-src 'none'; img-src data:; style-src 'self'; base-uri 'none'; form-action 'none'",
            "ETag": f'"{digest}"',
        })

    @app.get("/api/v1/reference/summary")
    def reference_summary():
        return reference.summary() | {"sync": sync_status(reference.path)}

    @app.get("/api/v1/reference/rule-review")
    def reference_rule_review():
        catalog, _ = get_catalog()
        items = []
        checked_at = reference.summary()["updated_at"]
        if checked_at:
            with reference.read() as db:
                for source in catalog.sources:
                    editions = [row[0] for row in db.execute(
                        "SELECT revision FROM guidelines WHERE status=0 AND revision GLOB ? ORDER BY revision",
                        (source.id.split("_")[0] + "_*",),
                    )]
                    saved = db.execute("SELECT sha256 FROM documents WHERE revision=?", (source.id,)).fetchone()
                    if source.id not in editions or (saved and saved[0] != source.upstream_sha256):
                        items.append({"source": source.id, "active_editions": editions,
                                      "rules": [r.id for r in catalog.rules if r.source == source.id]})
        return {"catalog_version": catalog.version, "reference_updated_at": checked_at, "items": items}

    @app.get("/api/v1/reference/icd")
    def reference_icd(parent_id: int | None = None):
        return reference.icd(parent_id)

    @app.get("/api/v1/reference/guidelines")
    def search_guidelines(query: Annotated[str, Query(max_length=160)] = "",
                          scope: Literal["active", "archive", "all"] = "active",
                          limit: Annotated[int, Query(ge=1, le=100)] = 25,
                          offset: Annotated[int, Query(ge=0)] = 0):
        result = reference.search(query, scope, limit, offset)
        catalog, _ = get_catalog()
        by_rules = {rule.source for rule in catalog.rules}
        for item in result["items"]:
            item["analysis_coverage"] = item["revision"] in by_rules
        return result

    @app.get("/api/v1/reference/guidelines/{revision}/document", response_class=Response)
    def guideline_document(revision: Revision):
        value = reference.document(revision)
        if value is None:
            raise HTTPException(404, "Текст этой редакции отсутствует в локальном справочнике")
        digest, raw, _ = value
        return Response(raw, media_type="application/json", headers={
            "Content-Disposition": f'attachment; filename="guideline-{revision}.json"',
            "ETag": f'"{digest}"',
        })

    @app.get("/api/v1/reference/guidelines/{revision}/pdf", response_class=Response)
    def guideline_pdf(revision: Revision):
        value = reference.pdf(revision)
        if value is None:
            raise HTTPException(404, "PDF этой редакции отсутствует в локальном справочнике")
        digest, raw = value
        return Response(raw, media_type="application/pdf", headers={
            "Content-Disposition": f'inline; filename="guideline-{revision}.pdf"',
            "ETag": f'"{digest}"',
        })

    @app.get("/health")
    def health():
        catalog, digest = get_catalog()
        return {"status": "ok", "catalog_version": catalog.version, "sha256": digest}

    @app.get("/api/v1/input-options", response_model=InputOptions)
    def input_options(version: Key | None = None):
        catalog, _ = get_catalog(version)
        return InputOptions(
            catalog_version=catalog.version,
            medications=[ProductOption(label=row.label, aliases=row.aliases, formulation=row.formulation)
                         for row in catalog.products],
        )

    @app.get("/api/v1/demo")
    def demo():
        return FileResponse(ROOT / "examples" / "patient.json", media_type="application/json")

    @app.get("/api/v1/demo/therapy")
    def demo_therapy():
        return FileResponse(ROOT / "examples" / "therapy.json", media_type="application/json")

    @app.get("/api/v1/demo/gout")
    def demo_gout():
        return FileResponse(ROOT / "examples" / "gout.json", media_type="application/json")

    @app.get("/api/v1/knowledge/status")
    def knowledge_status(version: Key | None = None):
        catalog, digest = get_catalog(version)
        bundle, bundle_digest = therapy_snapshot(catalog, digest)
        totals = {source.id: sum(rule.source == source.id for rule in catalog.rules) for source in catalog.sources}
        return {
            "catalog_version": catalog.version, "catalog_sha256": digest, "clinical_review": catalog.clinical_review,
            "rules": len(catalog.rules), "products": len(catalog.products) + (len(bundle.products) if bundle else 0),
            "guidelines": [{"id": source.id, "title": source.title, "edition": source.edition,
                            "diagnoses": source.diagnoses, "rules": totals[source.id]} for source in catalog.sources],
            "therapy_version": bundle.version if bundle else None, "therapy_sha256": bundle_digest,
            "interaction_rules": len(bundle.interactions) if bundle else 0,
        }

    @app.get("/api/v1/demo/draft")
    def demo_draft():
        return FileResponse(ROOT / "examples" / "rule-draft.json", media_type="application/json")

    def source_document(source_id, version):
        catalog, _ = get_catalog(version)
        for document in catalog.sources:
            if document.id == source_id:
                return document
        raise HTTPException(404, "Источник отсутствует в этой версии")

    @app.get("/api/v1/sources/{source_id}/passages/{passage_key}", response_model=EvidencePassage)
    def evidence_passage(source_id: Key, passage_key: Key, version: Key | None = None):
        document = source_document(source_id, version)
        for passage in document.passages:
            if passage.key == passage_key:
                return {"source_id": document.id, "edition": document.edition, "url": document.url,
                        "sha256": document.upstream_sha256, "passage": passage}
        raise HTTPException(404, "Фрагмент отсутствует в этой версии")

    @app.get("/api/v1/sources/{source_id}", response_model=Source)
    def source(source_id: Key, version: Key | None = None):
        return source_document(source_id, version)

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


app = create_app(auto_sync=os.getenv("VERDICT_REFERENCE_AUTO_SYNC", "1") == "1")
