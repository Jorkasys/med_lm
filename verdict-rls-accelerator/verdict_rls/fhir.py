from dataclasses import dataclass
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path
import re
from typing import Annotated, Literal

from pydantic import BaseModel, Field, JsonValue, ValidationError, model_validator

from .integrations import ImportedCase, ImportWarning, ReportVersions
from .models import Code, Context, Diagnosis, Dose, Input, Key, Medication, Observation, PatientCase, Regimen

ICD10 = "http://hl7.org/fhir/sid/icd-10"
LOINC = "http://loinc.org"
UCUM = "http://unitsofmeasure.org"
SNOMED = "http://snomed.info/sct"
CONDITION_CLINICAL = "http://terminology.hl7.org/CodeSystem/condition-clinical"
CONDITION_VERIFICATION = "http://terminology.hl7.org/CodeSystem/condition-ver-status"
INACTIVE_ORDERS = {"cancelled", "stopped", "completed", "entered-in-error"}
MEASUREMENTS = {
    "33914-3": ("egfr", "lab", {"mL/min/{1.73_m2}": "mL/min/1.73m2"}),
    "48642-3": ("egfr", "lab", {"mL/min/{1.73_m2}": "mL/min/1.73m2"}),
    "4548-4": ("hba1c", "lab", {"%": "%"}),
    "2823-3": ("potassium", "lab", {"mmol/L": "mmol/L"}),
    "8480-6": ("sbp", "clinical", {"mm[Hg]": "mmHg"}),
    "8462-4": ("dbp", "clinical", {"mm[Hg]": "mmHg"}),
    "6301-6": ("inr", "lab", {"1": "ratio", "{INR}": "ratio"}),
    "10230-1": ("lvef", "instrumental", {"%": "%"}),
    "2164-2": ("creatinine_clearance", "lab", {"mL/min": "mL/min"}),
}
PRESSURE_PANELS = {"85354-9", "55284-4"}
DOSE_UNITS = {"mg": "mg", "g": "g", "ug": "mcg"}
SourceSystem = Literal["generic", "smart-fhir", "medialog"]
ResourceId = Annotated[str, Field(pattern=r"^[A-Za-z0-9.-]{1,64}$")]
CodePart = Annotated[str, Field(min_length=1, max_length=512)]


class BundleEntry(BaseModel):
    fullUrl: Annotated[str, Field(min_length=1, max_length=2048)] | None = None
    resource: dict[str, JsonValue]


class Bundle(BaseModel):
    resourceType: Literal["Bundle"]
    type: Literal["collection", "document", "searchset"]
    entry: list[BundleEntry] = Field(min_length=1, max_length=600)
    link: list[dict[str, JsonValue]] = Field(default_factory=list, max_length=24)


class DiagnosisDetails(Input):
    stage: str | None = Field(default=None, min_length=1, max_length=160)
    grade: str | None = Field(default=None, min_length=1, max_length=160)


class FhirRequest(ReportVersions):
    source_system: SourceSystem = "generic"
    case_id: Key | None = None
    as_of: date
    bundle: Bundle
    diagnoses_complete: bool = False
    medication_list_complete: bool = False
    draft_order_ids: list[ResourceId] = Field(default_factory=list, max_length=100)
    diagnosis_details: dict[ResourceId, DiagnosisDetails] = Field(default_factory=dict, max_length=100)
    context: Context = Field(default_factory=Context)
    clinical_terms: list[Key] = Field(default_factory=list, max_length=100)
    lifestyle_completed: list[Key] | None = Field(default=None, max_length=100)


class DiagnosisMapping(Input):
    system: CodePart
    code: CodePart
    icd10: Code


class MedicationMapping(Medication):
    id: None = None
    regimen: None = None
    phase: None = None
    system: CodePart
    code: CodePart


class FhirMapping(Input):
    version: Key
    diagnoses: list[DiagnosisMapping] = Field(default_factory=list, max_length=10000)
    medications: list[MedicationMapping] = Field(default_factory=list, max_length=10000)

    @model_validator(mode="after")
    def unique_codings(self):
        for entries in (self.diagnoses, self.medications):
            if len({(row.system, row.code) for row in entries}) != len(entries):
                raise ValueError("Коды в каждой таблице сопоставлений должны быть уникальны")
        if any(row.system == ICD10 and row.code != row.icd10 for row in self.diagnoses):
            raise ValueError("Для стандартного системного URI МКБ-10 нельзя подменять код")
        return self


@dataclass
class FhirDictionary:
    version: str
    digest: str
    diagnoses: dict
    medications: dict

    @classmethod
    def load(cls, path=None):
        data = Path(path).read_bytes() if path else b'{"version":"fhir-core.1"}'
        mapping = FhirMapping.model_validate_json(data)
        return cls(
            mapping.version, sha256(data).hexdigest(),
            {(row.system, row.code): row.icd10 for row in mapping.diagnoses},
            {(row.system, row.code): row.model_dump(exclude={"system", "code", "id", "regimen", "phase"})
             for row in mapping.medications},
        )


def obj(value):
    return value if isinstance(value, dict) else {}


def rows(value):
    return (item for item in value if isinstance(item, dict)) if isinstance(value, list) else ()


def codings(concept, system=None):
    return {
        (item["system"], item["code"]) for item in rows(obj(concept).get("coding"))
        if isinstance(item.get("system"), str) and isinstance(item.get("code"), str)
        and (system is None or item["system"] == system)
    }


def values(concept, system):
    return {code for _, code in codings(concept, system)}


def fhir_date(value):
    if not isinstance(value, str) or not re.match(r"^\d{4}-\d{2}-\d{2}(?:$|T)", value):
        return None
    try:
        return datetime.fromisoformat(value).date() if "T" in value else date.fromisoformat(value)
    except ValueError:
        return None


def resource_index(bundle, resource_type):
    index = {}
    seen = set()
    for entry in bundle.entry:
        resource = entry.resource
        if resource.get("resourceType") != resource_type:
            continue
        key = resource.get("id")
        refs = {entry.fullUrl} if entry.fullUrl else set()
        if isinstance(key, str) and re.fullmatch(r"[A-Za-z0-9.-]{1,64}", key):
            refs.add(f"{resource_type}/{key}")
            seen.add(key)
        for ref in refs:
            if ref in index:
                raise ValueError(f"В FHIR Bundle есть неоднозначная ссылка на {resource_type}")
            index[ref] = resource
    return index, seen


def fhir_diagnosis(resource, dictionary, details):
    representations = codings(resource.get("code"))
    possibilities = {code for system, code in representations if system == ICD10}
    possibilities.update(dictionary.diagnoses[coding] for coding in representations
                         if coding in dictionary.diagnoses)
    if len(possibilities) != 1:
        return None
    return Diagnosis(icd10=possibilities.pop(), **(details.model_dump() if details else {}))


def medication_concept(resource, med_index):
    concept = obj(resource.get("medicationCodeableConcept"))
    ref = obj(resource.get("medicationReference")).get("reference")
    if concept and not ref:
        return concept
    if not isinstance(ref, str) or concept:
        return None
    if ref.startswith("#"):
        candidates = [item for item in rows(resource.get("contained"))
                      if item.get("resourceType") == "Medication" and item.get("id") == ref[1:]]
        med = candidates[0] if len(candidates) == 1 else {}
    else:
        med = med_index.get(ref, {})
    if not med.get("modifierExtension"):
        return med.get("code")
    return None


def mapped_medication(resource, med_index, dictionary):
    targets = [dictionary.medications[coding]
               for coding in codings(medication_concept(resource, med_index))
               if coding in dictionary.medications]
    if targets and all(row == targets[0] for row in targets):
        return targets[0]
    return None


def schedule(resource):
    raw = resource.get("dosageInstruction", [])
    if not isinstance(raw, list) or len(raw) != 1:
        return None, False
    item = obj(raw[0])
    if (item.get("modifierExtension") or item.get("asNeededBoolean") not in (False, None)
            or "asNeededCodeableConcept" in item):
        return None, False
    pairs = item.get("doseAndRate", [])
    if not isinstance(pairs, list) or len(pairs) > 1:
        return None, False
    pair = obj(pairs[0]) if pairs else {}
    dose = obj(pair.get("doseQuantity"))
    unit = DOSE_UNITS.get(dose.get("code")) if isinstance(dose.get("code"), str) else None
    amounts = []
    exact = not pairs
    if (unit and dose.get("system") == UCUM and not dose.get("comparator") and not pair.get("doseRange")
            and isinstance(dose.get("value"), (int, float)) and not isinstance(dose["value"], bool)):
        amounts.append(Dose(amount=dose["value"], unit=unit, basis="per_dose"))
        exact = True

    timing = obj(item.get("timing"))
    repeat = obj(timing.get("repeat"))
    frequency = repeat.get("frequency")
    fixed_daily = (
        type(frequency) is int and frequency > 0 and type(repeat.get("period")) in (int, float)
        and repeat["period"] == 1
        and repeat.get("periodUnit") == "d"
        and not any(k in repeat for k in ("frequencyMax", "periodMax", "dayOfWeek", "count", "countMax"))
        and "event" not in timing
    )
    route_codes = values(item.get("route"), SNOMED)
    route = "oral" if route_codes == {"26643006"} else None
    bounds = obj(repeat.get("boundsDuration"))
    duration = bounds.get("value") if (
        bounds.get("system") == UCUM and bounds.get("code") == "d" and not bounds.get("comparator")
        and isinstance(bounds.get("value"), (int, float)) and not isinstance(bounds["value"], bool)
    ) else None
    regimen = Regimen(doses=amounts, administrations_per_day=frequency if fixed_daily else None,
                      route=route, duration_days=duration)
    recognized = exact and bool(amounts) and fixed_daily and (not item.get("route") or route is not None)
    return regimen, recognized


def read_observation(resource, as_of):
    codes = values(resource.get("code"), LOINC)
    parts = [(resource, codes)]
    if codes & PRESSURE_PANELS:
        parts = [(part, values(part.get("code"), LOINC)) for part in rows(resource.get("component"))]
    for part, codes in parts:
        codes = codes & MEASUREMENTS.keys()
        if not codes:
            continue
        day = fhir_date(resource.get("effectiveDateTime") or resource.get("effectiveInstant"))
        if (len(codes) != 1 or not day or day > as_of
                or resource.get("status") not in ("final", "amended", "corrected")
                or part.get("modifierExtension") or part.get("dataAbsentReason")):
            yield None
            continue
        code, kind, units = MEASUREMENTS[codes.pop()]
        quantity = obj(part.get("valueQuantity"))
        ucum_code = quantity.get("code")
        value = quantity.get("value")
        if (not isinstance(ucum_code, str) or ucum_code not in units or quantity.get("system") != UCUM
                or quantity.get("comparator") or not isinstance(value, (int, float)) or isinstance(value, bool)):
            yield None
            continue
        try:
            yield Observation(code=code, kind=kind, measured_on=day, value=value, unit=units[ucum_code])
        except ValidationError:
            yield None


def adapt_fhir(request, dictionary) -> ImportedCase:
    bundle = request.bundle
    patients = [entry.resource for entry in bundle.entry if entry.resource.get("resourceType") == "Patient"]
    if len(patients) != 1 or patients[0].get("modifierExtension"):
        raise ValueError("Нужен пакет FHIR одного пациента без модифицирующих расширений Patient")
    patient_refs, _ = resource_index(bundle, "Patient")
    if not patient_refs:
        raise ValueError("Для Patient нужен id или fullUrl")
    med_refs, _ = resource_index(bundle, "Medication")
    _, condition_ids = resource_index(bundle, "Condition")
    _, order_ids = resource_index(bundle, "MedicationRequest")
    if set(request.draft_order_ids) - order_ids or request.diagnosis_details.keys() - condition_ids:
        raise ValueError("Уточнения должны ссылаться на id Condition или MedicationRequest в пакете")

    warnings = []

    def warn(code, path, message):
        warnings.append(ImportWarning(code=code, path=path, message=message))

    diagnoses, medications, observations = [], [], []
    selected_drafts = set(request.draft_order_ids)
    partial = any(link.get("relation") == "next" for link in bundle.link)
    diagnoses_complete = request.diagnoses_complete and not partial
    medications_complete = request.medication_list_complete and not partial
    if partial:
        warn("paginated_bundle", "bundle.link", "Получена страница пакета. Полнота списков не подтверждена.")
    for i, entry in enumerate(bundle.entry):
        resource = entry.resource
        kind = resource.get("resourceType")
        path = f"bundle.entry[{i}].resource"
        if kind not in ("Condition", "MedicationRequest", "MedicationStatement", "Observation"):
            continue
        ref = obj(resource.get("subject")).get("reference")
        if not isinstance(ref, str) or ref not in patient_refs:
            raise ValueError(f"{path}.subject должен ссылаться на Patient из этого пакета")
        if resource.get("modifierExtension"):
            warn("modifier_extension", path, "Запись содержит неподдержанное модифицирующее расширение.")
            diagnoses_complete &= kind != "Condition"
            medications_complete &= kind not in ("MedicationRequest", "MedicationStatement")
            continue
        raw_id = resource.get("id")
        resource_id = raw_id if isinstance(raw_id, str) else None

        if kind == "Condition":
            verification = values(resource.get("verificationStatus"), CONDITION_VERIFICATION)
            clinical = values(resource.get("clinicalStatus"), CONDITION_CLINICAL)
            if verification in ({"refuted"}, {"entered-in-error"}) or clinical in ({"inactive"}, {"resolved"}, {"remission"}):
                continue
            diagnosis = None
            verified = verification == {"confirmed"} or "verificationStatus" not in resource
            if verified and len(clinical) == 1 and clinical <= {"active", "recurrence", "relapse"}:
                try:
                    diagnosis = fhir_diagnosis(resource, dictionary, request.diagnosis_details.get(resource_id))
                except ValidationError:
                    pass
            if diagnosis is None:
                diagnoses_complete = False
                warn("unmapped_or_unconfirmed_diagnosis", path, "Уточните статус диагноза или сопоставление его кода с МКБ-10.")
            elif diagnosis not in diagnoses:
                diagnoses.append(diagnosis)

        elif kind == "MedicationRequest":
            status = resource.get("status")
            if isinstance(status, str) and status in INACTIVE_ORDERS:
                continue
            if resource.get("doNotPerform") is True or (status == "draft" and resource_id not in selected_drafts):
                continue
            if (status not in ("active", "draft") or resource.get("intent") not in ("order", "original-order",
                    "instance-order", "filler-order", "reflex-order") or resource.get("doNotPerform") not in (None, False)
                    or resource.get("reportedBoolean") is True or resource.get("reportedReference")):
                medications_complete = False
                warn("uncertain_order_status", path, "Уточните статус и тип назначения, чтобы включить его в схему.")
                continue
            authored = fhir_date(resource.get("authoredOn"))
            if "authoredOn" in resource and (authored is None or authored > request.as_of):
                medications_complete = False
                warn("order_date", path, "Уточните дату назначения относительно даты анализа.")
                continue
            identity = mapped_medication(resource, med_refs, dictionary)
            if identity is None or resource_id not in order_ids:
                medications_complete = False
                warn("unmapped_medication", path, "Нужно подтвердить идентификатор назначения и соответствие препарату.")
                continue
            try:
                regimen, recognized = schedule(resource)
            except ValidationError:
                regimen, recognized = None, False
            if not recognized:
                warn("partial_order_regimen", f"{path}.dosageInstruction",
                     "Режим передан частично. Нужны структурированные дозировка, единица или кратность.")
            medications.append(Medication(id=resource_id, regimen=regimen, **identity))

        elif kind == "MedicationStatement":
            if resource.get("status") not in ("completed", "entered-in-error", "stopped", "not-taken"):
                medications_complete = False
                warn("medication_statement", path, "Уточните принимаемую терапию. Импорт поддерживает MedicationRequest.")

        else:
            for observation in read_observation(resource, request.as_of):
                if observation is None:
                    warn("unsupported_observation_value", path, "Проверьте значение, дату, статус и единицу измерения.")
                else:
                    observations.append(observation)

    birth = fhir_date(patients[0].get("birthDate"))
    age = None
    if birth:
        age = request.as_of.year - birth.year - ((request.as_of.month, request.as_of.day) < (birth.month, birth.day))
    if age is None or not 0 <= age <= 130:
        age = None
        warn("unknown_age", "bundle.Patient.birthDate", "Для расчёта возраста нужна полная дата рождения.")
    gender = patients[0].get("gender")
    sex = gender if gender in ("male", "female", "other", "unknown") else None
    patient = PatientCase(
        case_id=request.case_id, as_of=request.as_of, age_years=age, sex=sex,
        diagnoses=diagnoses, diagnoses_complete=diagnoses_complete,
        medications=medications, medication_list_complete=medications_complete,
        observations=observations, context=request.context,
        clinical_terms=request.clinical_terms, lifestyle_completed=request.lifestyle_completed,
    )
    return ImportedCase(patient, warnings)
