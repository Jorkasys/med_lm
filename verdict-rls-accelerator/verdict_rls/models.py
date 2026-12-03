from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Code = Annotated[str, Field(pattern=r"^[A-Z][0-9]{2}(?:\.[0-9A-Z]{1,4})?$")]
Key = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_.-]{1,100}$")]
Label = Annotated[str, Field(min_length=1, max_length=160)]
Value = Annotated[Decimal, Field(allow_inf_nan=False, max_digits=30, decimal_places=18)]
Positive = Annotated[Decimal, Field(gt=0, allow_inf_nan=False, max_digits=12, decimal_places=6)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Diagnosis(Input):
    icd10: Code
    stage: Label | None = None
    grade: Label | None = None


class Observation(Input):
    code: Key
    value: Value
    unit: Label
    measured_on: date | None = None
    kind: Literal["lab", "instrumental", "clinical"] = "lab"


class Context(Input):
    pregnant: bool | None = None
    breastfeeding: bool | None = None
    allergies: list[Label] | None = Field(default=None, max_length=100)
    child_pugh: int | None = Field(default=None, ge=5, le=15)
    metformin_tolerated: bool | None = None
    metformin_contraindications_reviewed_absent: bool | None = None
    combination_strategy_applicable: bool | None = None
    stable_chronic_care: bool | None = None
    difficult_to_control_bp: bool | None = None
    initiating_antihypertensive: bool | None = None
    frailty: bool | None = None
    initiating_glucose_lowering: bool | None = None
    hba1c_target: Annotated[Decimal, Field(gt=0, le=100, allow_inf_nan=False, decimal_places=6)] | None = None
    symptomatic_hf: bool | None = None
    confirmed_hf: bool | None = None
    sglt2_contraindications_reviewed_absent: bool | None = None
    raas_contraindications_reviewed_absent: bool | None = None

    gout_renal_function_normal: bool | None = None
    gout_allopurinol_max_dose_failed: bool | None = None
    gout_active_flare: bool | None = None
    gout_colchicine_appropriate: bool | None = None
    gout_nsaid_appropriate: bool | None = None
    gout_glucocorticoid_appropriate: bool | None = None
    gout_hepatic_impairment: bool | None = None
    gout_overweight: bool | None = None
    gout_urate_goal_reached: bool | None = None
    af_oac_indicated: bool | None = None
    af_oac_naive: bool | None = None
    af_doac_contraindications_absent: bool | None = None
    af_mechanical_valve: bool | None = None
    af_moderate_severe_mitral_stenosis: bool | None = None
    af_antiplatelet_only_for_stroke: bool | None = None
    af_successful_catheter_ablation: bool | None = None
    af_stable_cad_conservative: bool | None = None
    af_high_embolic_risk: bool | None = None
    af_vka_monotherapy: bool | None = None
    lipid_statin_max_tolerated: bool | None = None
    lipid_ldl_goal_unmet: bool | None = None
    lipid_dialysis_dependent: bool | None = None
    lipid_ascvd: bool | None = None
    cad_secondary_prevention_antiplatelet: bool | None = None
    cad_aspirin_tolerated: bool | None = None
    cad_clopidogrel_suitable: bool | None = None
    cad_angina_relief_needed: bool | None = None
    cad_nitrates_suitable: bool | None = None
    cad_smoking: bool | None = None
    cad_rehab_appropriate: bool | None = None
    copd_active_exacerbation: bool | None = None
    copd_initial_dual_bronchodilators: bool | None = None
    copd_rehab_appropriate: bool | None = None


class Dose(Input):
    amount: Positive
    unit: Label
    basis: Literal["per_dose", "per_day"]
    ingredient: Key | None = None
    administrations_per_day: Positive | None = None

    @model_validator(mode="after")
    def frequency_is_for_single_dose(self):
        if self.basis == "per_day" and self.administrations_per_day is not None:
            raise ValueError("Кратность отдельной дозы указывается для basis=per_dose")
        return self


class Regimen(Input):
    doses: list[Dose] = Field(default_factory=list, max_length=20)
    administrations_per_day: Positive | None = None
    route: Key | None = None
    duration_days: Positive | None = None


class Medication(Input):
    id: Key
    name: Label | None = None
    rls_substance_id: int | None = Field(default=None, gt=0)
    rls_form_id: int | None = Field(default=None, gt=0)
    esklp_klp: Key | None = None
    esklp_smnn: Key | None = None
    formulation: Key | None = None
    regimen: Regimen | None = None
    phase: Literal["start", "continue"] | None = None

    @model_validator(mode="after")
    def identity_present(self):
        if not (self.name or self.rls_substance_id or self.esklp_klp or self.esklp_smnn):
            raise ValueError("Укажите название или код препарата")
        return self


class PatientCase(Input):
    case_id: Key | None = None
    as_of: date | None = None
    age_years: int | None = Field(default=None, ge=0, le=130)
    sex: Literal["female", "male", "other", "unknown"] | None = None
    diagnoses: list[Diagnosis] | None = Field(default=None, max_length=100)
    diagnoses_complete: bool = False
    observations: list[Observation] = Field(default_factory=list, max_length=250)
    clinical_terms: list[Key] = Field(default_factory=list, max_length=100)
    context: Context = Field(default_factory=Context)
    medications: list[Medication] | None = Field(default=None, max_length=100)
    medication_list_complete: bool = False
    lifestyle_completed: list[Key] | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def distinct_ids(self):
        ids = [row.id for row in self.medications or []]
        if len(set(ids)) != len(ids):
            raise ValueError("У назначений должны быть уникальные id")
        return self


class AnalysisRequest(Input):
    patient: PatientCase
    catalog_version: Key | None = None


class Evidence(Input):
    source_id: str
    edition: str
    title: str
    url: str
    section: str
    locator: str
    quote: str
    uur: str | None = None
    udd: int | None = None
    snapshot_sha256: str
    passage_key: str | None = None


class Check(Input):
    rule_id: str
    title: str
    state: Literal["applicable", "not_applicable", "insufficient_data"]
    facts: dict[str, object] = Field(default_factory=dict)
    missing_fields: list[str] = Field(default_factory=list)
    evidence: list[Evidence]


class Finding(Input):
    code: str
    title: str
    rule_ids: list[str] = Field(default_factory=list)
    medication_ids: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    facts: dict[str, object] = Field(default_factory=dict)
    missing_fields: list[str] = Field(default_factory=list)
    completed: bool | None = None
    evidence_role: Literal["clinical_thesis", "search_scope", "input_issue"] = "clinical_thesis"

    @model_validator(mode="after")
    def requires_evidence(self):
        if self.evidence_role != "input_issue" and not self.evidence:
            raise ValueError("Клинический результат требует ссылки и фрагмента КР")
        return self


class MedicationResult(Input):
    id: str
    label: str
    ingredients: list[str]
    resolution: str
    candidates: list[str] = Field(default_factory=list)
    verdict: Literal["conforms", "deviates", "undetermined"]
    indication_status: Literal["supported", "partial", "not_found", "insufficient_data", "outside_scope"]
    regimen_status: Literal["conforms", "deviates", "insufficient_data", "not_covered"]
    findings: list[Finding]


class Coverage(Input):
    source_id: str
    title: str
    edition: str
    url: str
    sections: list[str]
    evidence: list[Evidence]
    full_guideline: bool = False


class Analysis(Input):
    case_id: str | None
    engine_version: str
    catalog_version: str
    catalog_sha256: str
    dictionary_version: str
    clinical_review: str
    diagnoses: list[str]
    unsupported_diagnoses: list[str]
    coverage: list[Coverage]
    checks: list[Check]
    medications: list[MedicationResult]
    applicable_recommendations: list[Finding] = Field(default_factory=list)
    unconfirmed_medications: list[Finding] = Field(default_factory=list)
    gaps: list[Finding]
    lifestyle: list[Finding]
    conflicts: list[Finding]
    missing_data: list[Finding]
