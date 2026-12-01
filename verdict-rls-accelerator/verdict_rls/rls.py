from typing import Annotated, Literal

from pydantic import Field

from .models import Context, Diagnosis, Input, Key, Medication, Observation, PatientCase, Regimen

# Only values identifiable in the public integration description, §5.3.
PUBLIC_MKB_IDS = {318: "I49", 1869: "N19", 5954: "I95.2"}
PUBLIC_PARAMETERS = {5: ("sbp", "mmHg", 2), 3: ("creatinine_clearance", "mL/min", 4)}
PUBLIC_TERMS = {
    17: "arrhythmia", 18: "arterial_hypotension", 51: "vasculitis", 88: "hypersensitivity",
    144: "impotence", 145: "stroke", 148: "myocardial_infarction", 215: "renal_impairment",
    252: "acute_renal_failure", 263: "palpitations", 312: "renal_failure", 364: "angina", 374: "tachycardia",
}


class DmtMedication(Input):
    activeSubstanceId: Annotated[int, Field(gt=0)]
    dosageFormId: Annotated[int, Field(gt=0)] | None = None


class DmtParameter(Input):
    paramId: Annotated[int, Field(gt=0)]
    selectorId: int | None = None
    value: str | int | float
    unitId: int | None = None


class DmtPatient(Input):
    parameters: list[DmtParameter] = Field(default_factory=list, max_length=250)


class DmtTerm(Input):
    termId: Annotated[int, Field(gt=0)]


class DmtPayload(Input):
    medication: list[DmtMedication] = Field(max_length=100)
    patient: DmtPatient | None = None
    terms: list[DmtTerm] = Field(default_factory=list, max_length=100)
    mkbIds: list[Annotated[int, Field(gt=0)]] = Field(default_factory=list, max_length=100)
    classes: list[Literal[1, 2]] = Field(default_factory=list, max_length=2)


class Extensions(PatientCase):
    medications: None = None
    regimen_by_position: dict[int, Regimen] = Field(default_factory=dict)
    phase_by_position: dict[int, Literal["start", "continue"]] = Field(default_factory=dict)


class DmtRequest(Input):
    payload: DmtPayload
    extensions: Extensions = Field(default_factory=Extensions)
    catalog_version: Key | None = None


def adapt(request):
    payload, extension = request.payload, request.extensions
    age = extension.age_years
    context = extension.context.model_dump()
    measurements = list(extension.observations)
    warnings = []
    term_ids = {term.termId for term in payload.terms}
    unmapped_terms = sorted(term_ids - PUBLIC_TERMS.keys())
    if unmapped_terms:
        warnings.append("Несопоставленные termId: " + ", ".join(map(str, unmapped_terms)))
    mapped_terms = {str(key): PUBLIC_TERMS[key] for key in sorted(term_ids & PUBLIC_TERMS.keys())}
    clinical_terms = sorted(set(extension.clinical_terms) | set(mapped_terms.values()))
    if len(clinical_terms) > 100:
        raise ValueError("Число клинических терминов превышает 100")
    unsupported_ids = sorted(set(payload.mkbIds) - PUBLIC_MKB_IDS.keys())
    if unsupported_ids:
        warnings.append("Несопоставленные mkbIds: " + ", ".join(map(str, unsupported_ids)))
    diagnosis = {item.icd10: item for item in extension.diagnoses or []}
    for mkb_id in payload.mkbIds:
        if mkb_id in PUBLIC_MKB_IDS:
            code = PUBLIC_MKB_IDS[mkb_id]
            diagnosis.setdefault(code, Diagnosis(icd10=code))
    params = {}
    for value in payload.patient.parameters if payload.patient else []:
        params.setdefault(value.paramId, []).append(value)
    for param_id, values in params.items():
        serialized = {str(item.model_dump()) for item in values}
        if len(serialized) != 1:
            warnings.append(f"Противоречивые значения для paramId {param_id}")
            continue
        value = values[0]
        if param_id in PUBLIC_PARAMETERS and value.selectorId is None:
            code, unit, expected_id = PUBLIC_PARAMETERS[param_id]
            if value.unitId in (None, expected_id):
                if not any(row.code == code for row in measurements):
                    try:
                        measurements.append(Observation(code=code, unit=unit, value=value.value, kind="clinical"))
                    except ValueError:
                        warnings.append(f"Некорректное значение paramId {param_id}")
                continue
        if param_id in (1, 2) and value.selectorId is None and value.unitId in (None, {1: 6, 2: 3}[param_id]):
            try:
                number = int(str(value.value))
                if param_id == 2 and 0 <= number <= 130:
                    age = age if age is not None else number
                    continue
                if param_id == 1 and 5 <= number <= 15:
                    if context["child_pugh"] is None:
                        context["child_pugh"] = number
                    continue
            except ValueError:
                pass
        warnings.append(f"Нет подтверждённого сопоставления для paramId {param_id}")
    positions = set(range(1, len(payload.medication) + 1))
    if (extension.regimen_by_position.keys() | extension.phase_by_position.keys()) - positions:
        raise ValueError("Расширения режима и фазы должны ссылаться на позицию в medication, начиная с 1")
    medications = [
        Medication(id=f"dmt-{index}", rls_substance_id=item.activeSubstanceId,
                   rls_form_id=item.dosageFormId, regimen=extension.regimen_by_position.get(index),
                   phase=extension.phase_by_position.get(index))
        for index, item in enumerate(payload.medication, 1)
    ]
    info = extension.model_dump(exclude={
        "diagnoses", "diagnoses_complete", "medications", "observations", "context", "age_years",
        "regimen_by_position", "phase_by_position", "clinical_terms",
    })
    patient = PatientCase(**info, age_years=age, diagnoses=list(diagnosis.values()),
                          diagnoses_complete=extension.diagnoses_complete and not unsupported_ids,
                          medications=medications, observations=measurements, context=Context(**context),
                          clinical_terms=clinical_terms)
    return patient, warnings, mapped_terms
