from dataclasses import dataclass
from datetime import date
from typing import Literal

from pydantic import Field

from .models import Context, Diagnosis, Input, Key, Medication, Observation, PatientCase
from .rls import DmtRequest
from .therapy import ExtendedReport, ExtendedRequest


class ImportWarning(Input):
    code: str
    path: str
    message: str


@dataclass
class ImportedCase:
    patient: PatientCase
    warnings: list[ImportWarning]


class ReportVersions(Input):
    catalog_version: Key | None = None
    therapy_version: Key | None = None


JsonSystem = Literal[
    "generic", "archimed", "medods", "infoclinika", "medialog",
    "ecp-mis", "bars", "qms", "kmis", "onec",
]


class MisJsonRequest(ExtendedRequest):
    source_system: JsonSystem = "generic"


class MisRlsRequest(DmtRequest):
    therapy_version: Key | None = None


class MisReport(Input):
    source_system: str
    profile: str
    mapping_version: str | None = None
    mapping_sha256: str | None = None
    diagnoses_complete: bool
    medication_list_complete: bool
    warnings: list[ImportWarning]
    report: ExtendedReport


class OnecOrder(Medication):
    status: Literal["active", "draft", "cancelled", "stopped", "completed", "on_hold", "unknown"]


class OnecDemographics(Input):
    age_years: int | None = Field(default=None, ge=0, le=130)
    sex: Literal["female", "male", "other", "unknown"] | None = None


class OnecRequest(ReportVersions):
    case_id: Key | None = None
    encounter_date: date
    patient: OnecDemographics = Field(default_factory=OnecDemographics)
    diagnoses: list[Diagnosis] | None = Field(default=None, max_length=100)
    diagnoses_complete: bool = False
    orders: list[OnecOrder] | None = Field(default=None, max_length=100)
    medication_list_complete: bool = False
    observations: list[Observation] = Field(default_factory=list, max_length=250)
    context: Context = Field(default_factory=Context)
    clinical_terms: list[Key] = Field(default_factory=list, max_length=100)
    lifestyle_completed: list[Key] | None = Field(default=None, max_length=100)


def adapt_onec(request: OnecRequest) -> ImportedCase:
    warnings = []
    medications = None
    if request.orders is not None:
        medications = []
        for index, order in enumerate(request.orders):
            if order.status in {"active", "draft"}:
                medications.append(Medication.model_validate(order.model_dump(exclude={"status"})))
            elif order.status in {"unknown", "on_hold"}:
                warnings.append(ImportWarning(
                    code="uncertain_order_status", path=f"orders[{index}].status",
                    message="Текущий статус назначения требует уточнения. Строка не включена в проверяемую схему.",
                ))
    if request.orders is None and request.medication_list_complete:
        warnings.append(ImportWarning(
            code="missing_order_list", path="orders",
            message="Для подтверждённого отсутствия назначений передайте пустой список.",
        ))
    medications_complete = request.medication_list_complete and not warnings
    if request.diagnoses is None and request.diagnoses_complete:
        warnings.append(ImportWarning(
            code="missing_diagnosis_list", path="diagnoses",
            message="Для подтверждённого отсутствия диагнозов передайте пустой список.",
        ))

    return ImportedCase(
        patient=PatientCase(
            case_id=request.case_id, as_of=request.encounter_date, **request.patient.model_dump(),
            diagnoses=request.diagnoses,
            diagnoses_complete=request.diagnoses_complete and request.diagnoses is not None,
            medications=medications, medication_list_complete=medications_complete,
            observations=request.observations, context=request.context,
            clinical_terms=request.clinical_terms, lifestyle_completed=request.lifestyle_completed,
        ),
        warnings=warnings,
    )


MIS_SYSTEMS = [
    {"id": "rls-dmt", "label": "РЛС® ДМТ", "profiles": ["rls-dmt"], "basis": "public_example"},
    {"id": "onec", "label": "1С:Медицина", "profiles": ["onec", "json"], "basis": "verdict_gateway"},
    {"id": "medialog", "label": "Медиалог 2.0", "profiles": ["fhir-r4", "json"], "basis": "requires_vendor_profile"},
    {"id": "archimed", "label": "Архимед+", "profiles": ["json"], "basis": "requires_gateway"},
    {"id": "medods", "label": "MEDODS", "profiles": ["json"], "basis": "requires_gateway"},
    {"id": "infoclinika", "label": "Инфоклиника", "profiles": ["json"], "basis": "requires_gateway"},
    {"id": "ecp-mis", "label": "ЕЦП.МИС", "profiles": ["json"], "basis": "requires_gateway"},
    {"id": "bars", "label": "БАРС.Здравоохранение", "profiles": ["json"], "basis": "requires_gateway"},
    {"id": "qms", "label": "qMS", "profiles": ["json"], "basis": "requires_gateway"},
    {"id": "kmis", "label": "КМИС", "profiles": ["json"], "basis": "requires_gateway"},
    {"id": "smart-fhir", "label": "SMART FHIR (учебный стенд)", "profiles": ["fhir-r4"], "basis": "standard"},
    {"id": "generic", "label": "Другая МИС", "profiles": ["fhir-r4", "json"], "basis": "standard"},
]
