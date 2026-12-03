from dataclasses import dataclass, field
from decimal import Decimal
from difflib import get_close_matches
from operator import eq, ge, gt, le, lt

from . import __version__
from .models import Analysis, Check, Coverage, Finding, MedicationResult
from .source_text import name_key

MEASURES = {
    "egfr": "mL/min/1.73m2", "creatinine_clearance": "mL/min",
    "sbp": "mmHg", "dbp": "mmHg", "hba1c": "%", "lvef": "%",
    "uacr": "mg/mmol", "potassium": "mmol/L", "inr": "ratio", "ldl_c": "mmol/L",
}
UNIT_ALIASES = {
    "мл/мин/1,73м2": "ml/min/1.73m2", "мл/мин/1.73м2": "ml/min/1.73m2",
    "мл/мин": "ml/min", "ммрт.ст.": "mmhg", "ммртст": "mmhg",
    "мг/ммоль": "mg/mmol", "ммоль/л": "mmol/l", "ед.": "ratio", "мно": "ratio",
}
MASS = {"mg": Decimal(1), "мг": Decimal(1), "g": Decimal(1000), "г": Decimal(1000),
        "mcg": Decimal("0.001"), "ug": Decimal("0.001"), "мкг": Decimal("0.001")}
COMPARE = {"eq": eq, "lt": lt, "lte": le, "gt": gt, "gte": ge}


def unit_key(unit):
    key = "".join(unit.casefold().replace("²", "2").split())
    return UNIT_ALIASES.get(key, key)


def includes(code, expected):
    return code == expected or code.startswith(expected + ".")


@dataclass
class Evaluation:
    value: bool | None
    facts: dict = field(default_factory=dict)
    missing: set = field(default_factory=set)


@dataclass
class Resolution:
    status: str
    label: str
    ingredients: tuple = ()
    candidates: list = field(default_factory=list)
    product_id: str | None = None


class Resolver:
    def __init__(self, catalog):
        self.products = catalog.products
        self.names = {}
        self.external_ids = {}
        for mapping in catalog.identifiers:
            self.external_ids.setdefault((mapping.system, mapping.code), set()).add(mapping.product)
        for product in self.products:
            for name in {name_key(value) for value in [product.label, *product.aliases]}:
                self.names.setdefault(name, []).append(product)

    def resolve(self, medication):
        fields = ("esklp_klp", "esklp_smnn", "rls_substance_id", "rls_form_id", "formulation")
        label = medication.name or str(medication.esklp_klp or medication.esklp_smnn or medication.rls_substance_id)
        codes = [key for key in fields[:3] if getattr(medication, key) is not None]
        candidates = self.products if codes else self.names.get(name_key(label), [])
        primary = candidates
        for key in fields:
            value = getattr(medication, key)
            if value is not None:
                mapped = self.external_ids.get((key, str(value)), set())
                candidates = [item for item in candidates if getattr(item, key) == value or item.id in mapped]
        if len(candidates) == 1:
            product = candidates[0]
            return Resolution("resolved", product.label, tuple(product.ingredients), product_id=product.id)
        if candidates:
            return Resolution("ambiguous", label, candidates=sorted({item.label for item in candidates}))
        if not codes and not primary:
            close = get_close_matches(name_key(label), sorted(self.names), n=4, cutoff=0.73)
            return Resolution("unknown", label, candidates=sorted({item.label for key in close for item in self.names[key]}))
        return Resolution("unmapped_identifier" if codes else "ambiguous", label,
                          candidates=sorted({item.label for item in primary}) if not codes else [])


class ClinicalContext:
    def __init__(self, patient, resolutions):
        self.patient = patient
        self.resolutions = resolutions
        self.ingredients = {i for entry in resolutions.values() for i in entry.ingredients}
        self.complete_therapy = (patient.medications is not None and patient.medication_list_complete
                                 and all(entry.status == "resolved" for entry in resolutions.values()))

    def observation(self, code, max_age=None):
        expected = MEASURES.get(code)
        rows = [row for row in self.patient.observations if row.code == code]
        if self.patient.as_of:
            rows = [row for row in rows if row.measured_on is None or row.measured_on <= self.patient.as_of]
        if max_age is not None:
            if self.patient.as_of is None:
                return None, {}, {"as_of"}
            rows = [row for row in rows if row.measured_on and
                    (self.patient.as_of - row.measured_on).days <= max_age]
        if not rows:
            return None, {}, {f"observations.{code}"}
        dates = [row.measured_on for row in rows if row.measured_on]
        if dates:
            rows = [row for row in rows if row.measured_on == max(dates)]
        if (expected is not None and any(unit_key(row.unit) != unit_key(expected) for row in rows)) or (
            len({(row.value, unit_key(row.unit)) for row in rows}) != 1
        ):
            return None, {}, {f"observations.{code}.value_or_unit"}
        row = rows[0]
        return row.value, row.model_dump(mode="json"), set()

    def read(self, condition, diagnosis):
        key = condition.field
        if key == "icd":
            expected = condition.value if condition.op == "in" else [condition.value]
            rows = [diagnosis] if diagnosis else self.patient.diagnoses or []
            actual = sorted({row.icd10 for row in rows if any(includes(row.icd10, item) for item in expected)})
            if actual or diagnosis or (self.patient.diagnoses is not None and self.patient.diagnoses_complete):
                return bool(actual), actual, set()
            return None, {}, {"diagnoses"}
        if key == "derived.hba1c_above_target":
            value, actual, missing = self.observation("hba1c", condition.max_age_days)
            target = self.patient.context.hba1c_target
            if target is None:
                missing.add("context.hba1c_target")
            if missing:
                return None, {}, missing
            difference = value - target
            return difference, {"observation": actual, "target_percent": str(target),
                                "percentage_points_above_target": str(difference)}, set()
        if key.startswith("observation."):
            return self.observation(key.split(".", 1)[1], condition.max_age_days)
        if key.startswith("term."):
            present = key[5:] in self.patient.clinical_terms
            return (True, True, set()) if present else (None, {}, {"clinical_terms"})
        if key.startswith("therapy.start."):
            ingredient = key.rsplit(".", 1)[1]
            rows = [row for row in self.patient.medications or []
                    if ingredient in self.resolutions[row.id].ingredients]
            if any(row.phase == "start" for row in rows):
                return True, True, set()
            if rows and any(row.phase is None for row in rows):
                return None, {}, {f"medications.{row.id}.phase" for row in rows if row.phase is None}
            if rows or self.complete_therapy:
                return False, False, set()
            return None, {}, {"medications"}
        if key.startswith("therapy."):
            ingredient = key.split(".", 1)[1]
            present = ingredient in self.ingredients
            if present or self.complete_therapy:
                return present, present, set()
            return None, {}, {"medications"}
        if key.startswith("context."):
            value = getattr(self.patient.context, key.split(".", 1)[1], None)
        elif key.startswith("diagnosis."):
            value = getattr(diagnosis, key.split(".", 1)[1], None)
        else:
            value = getattr(self.patient, key)
            if key == "sex" and value == "unknown":
                value = None
        return (value, value, set()) if value is not None else (None, {}, {key})

    def evaluate(self, node, diagnosis=None):
        if node.negate:
            nested = self.evaluate(node.negate, diagnosis)
            return Evaluation(None if nested.value is None else not nested.value, nested.facts, nested.missing)
        if node.field:
            actual, reported, missing = self.read(node, diagnosis)
            if missing:
                return Evaluation(None, missing=missing)
            if node.field == "icd":
                result = actual
            elif node.op == "in":
                result = actual in node.value
            else:
                value = Decimal(str(node.value)) if isinstance(actual, Decimal) else node.value
                result = COMPARE[node.op](actual, value)
            return Evaluation(result, {node.field: reported})
        branches = [self.evaluate(item, diagnosis) for item in (node.all or node.any)]
        return combine(branches, want_all=node.all is not None)


def combine(branches, want_all):
    decisive = not want_all
    facts = {}
    missing = set()
    for branch in branches:
        for key, value in branch.facts.items():
            if key == "icd":
                facts[key] = sorted(set(facts.get(key, [])) | set(value))
            else:
                facts[key] = value
        missing.update(branch.missing)
    if any(branch.value is decisive for branch in branches):
        return Evaluation(decisive, facts)
    return Evaluation(None if missing else want_all, facts, missing)


def evidence_union(checks):
    return list({(e.source_id, e.locator, e.quote): e for check in checks for e in check.evidence}.values())


def finding(code, title, checks=(), medication_ids=(), missing=(), facts=None, completed=None,
            evidence_role="clinical_thesis"):
    combined_facts = {}
    for check in checks:
        for key, value in check.facts.items():
            if key == "icd":
                combined_facts[key] = sorted(set(combined_facts.get(key, [])) | set(value))
            else:
                combined_facts[key] = value
    if len(checks) > 1:
        combined_facts["rule_facts"] = {check.rule_id: check.facts for check in checks}
    return Finding(code=code, title=title, rule_ids=[check.rule_id for check in checks],
                   evidence=evidence_union(checks), medication_ids=list(medication_ids),
                   facts={**combined_facts, **(facts or {})}, missing_fields=sorted(set(missing)),
                   completed=completed, evidence_role=evidence_role)


def expand(token, groups):
    return set(groups[token]) if token in groups else {token}


def relevant(rule, ingredients, groups):
    if rule.regimen:
        return rule.regimen.ingredient in ingredients
    return any(expand(token, groups) & ingredients for option in rule.alternatives for token in option)


def unmatched_slots(candidates):
    """Match each slot to a distinct candidate, including overlaps between classes."""
    matched = {}

    def assign(slot, visited):
        for candidate in sorted(candidates[slot]):
            if candidate in visited:
                continue
            visited.add(candidate)
            previous = matched.get(candidate)
            if previous is None or assign(previous, visited):
                matched[candidate] = slot
                return True
        return False

    for slot in range(len(candidates)):
        assign(slot, set())
    return sorted(set(range(len(candidates))) - set(matched.values()))


def missing_components(option, ingredients, groups):
    candidates = [expand(token, groups) & ingredients for token in option]
    return [option[slot] for slot in unmatched_slots(candidates)]


def satisfied(option, ingredients, groups):
    return not missing_components(option, ingredients, groups)


def applicable_rule(rule, source, clinical):
    matching = [d for d in clinical.patient.diagnoses or [] if any(includes(d.icd10, c) for c in source.diagnoses)]
    evaluated = []
    for diagnosis in matching:
        condition = clinical.evaluate(rule.when, diagnosis)
        if rule.unless:
            exception = clinical.evaluate(rule.unless, diagnosis)
            condition = combine([condition, Evaluation(None if exception.value is None else not exception.value,
                                                       exception.facts, exception.missing)], want_all=True)
        condition.facts["icd"] = [diagnosis.icd10]
        evaluated.append(condition)
    if not matching:
        return Evaluation(False) if clinical.patient.diagnoses_complete and clinical.patient.diagnoses is not None else Evaluation(None, missing={"diagnoses"})
    return combine(evaluated, want_all=False)


def ingredient_doses(regimen, identity, ingredient):
    if regimen is None:
        return []
    return [dose for dose in regimen.doses if dose.ingredient == ingredient or
            (dose.ingredient is None and len(identity.ingredients) == 1)]


def explicit_frequency(doses):
    if doses and all(dose.administrations_per_day is not None for dose in doses):
        return sum(dose.administrations_per_day for dose in doses)
    return None


def daily_dose(doses, reported_frequency):
    schedule_frequency = explicit_frequency(doses)
    if (reported_frequency is not None and schedule_frequency is not None
            and reported_frequency != schedule_frequency):
        return None, "administrations_per_day"
    if not doses or any(unit_key(dose.unit) not in MASS for dose in doses):
        return None, "doses"
    if len(doses) > 1 and schedule_frequency is None:
        return None, "doses"
    total = Decimal(0)
    for dose in doses:
        frequency = (dose.administrations_per_day or reported_frequency) if dose.basis == "per_dose" else 1
        if frequency is None:
            return None, "administrations_per_day"
        total += dose.amount * MASS[unit_key(dose.unit)] * frequency
    return total, None


def outside_range(value, minimum, maximum):
    return ((minimum is not None and value < Decimal(str(minimum))) or
            (maximum is not None and value > Decimal(str(maximum))))


def regimen_check(rule, check, rows):
    specification = rule.regimen
    findings = []
    missing = set()
    observed = {"expected": specification.model_dump(mode="json", exclude_none=True)}
    total = Decimal(0)
    check_daily = specification.daily_mg_min is not None or specification.daily_mg_max is not None
    dose_incomplete = False
    for row, identity in rows:
        regimen = row.regimen
        doses = ingredient_doses(regimen, identity, specification.ingredient)
        field_prefix = f"medications.{row.id}.regimen"
        reported_frequency = regimen.administrations_per_day if regimen else None
        schedule_frequency = explicit_frequency(doses)
        conflicting_frequency = reported_frequency is not None and schedule_frequency is not None and (
            reported_frequency != schedule_frequency
        )
        if conflicting_frequency:
            missing.add(field_prefix + ".administrations_per_day")
            dose_incomplete = dose_incomplete or check_daily
        if check_daily:
            amount, needed = daily_dose(doses, reported_frequency)
            if needed:
                missing.add(field_prefix + "." + needed)
                dose_incomplete = True
            else:
                total += amount
        if specification.single_mg_min is not None or specification.single_mg_max is not None:
            single = [dose.amount * MASS[unit_key(dose.unit)] for dose in doses
                      if dose.basis == "per_dose" and unit_key(dose.unit) in MASS]
            if not single or len(single) != len(doses):
                missing.add(field_prefix + ".doses")
            if single:
                observed[f"{row.id}.single_mg"] = [str(amount) for amount in single]
                if any(outside_range(amount, specification.single_mg_min, specification.single_mg_max) for amount in single):
                    findings.append("single_mg")
        for field_name in ("administrations_per_day", "route", "duration_days"):
            expected = getattr(specification, field_name)
            if expected is None:
                continue
            actual = getattr(regimen, field_name) if regimen else None
            if field_name == "administrations_per_day":
                actual = None if conflicting_frequency else (reported_frequency or schedule_frequency)
            if actual is None:
                missing.add(field_prefix + "." + field_name)
            else:
                observed[f"{row.id}.{field_name}"] = str(actual)
                if actual != (Decimal(str(expected)) if isinstance(actual, Decimal) else expected):
                    findings.append(field_name)
    if check_daily and not dose_incomplete:
        observed["daily_mg"] = str(total)
        if outside_range(total, specification.daily_mg_min, specification.daily_mg_max):
            findings.append("daily_mg")
    ids = [row.id for row, _ in rows]
    if findings:
        return finding("regimen_deviation", "Режим расходится с указанным в КР", [check],
                       ids, missing, {**observed, "deviations": findings})
    if missing:
        return finding("regimen_unknown", "Уточните режим для сравнения с КР", [check], ids, missing, observed)
    return finding("regimen_conforms", "Проверенные параметры режима соответствуют КР", [check], ids, facts=observed)


def blocked_options(positive, negative, groups):
    blocked = []
    for option in positive.alternatives:
        offered = [expand(part, groups) for part in option]
        for forbidden in negative.alternatives:
            candidates = [
                {index for index, choices in enumerate(offered) if choices <= expand(banned, groups)}
                for banned in forbidden
            ]
            if not unmatched_slots(candidates):
                blocked.append(option)
                break
    return blocked


def regimen_conflict(first, second):
    left, right = first.regimen, second.regimen
    if left.ingredient != right.ingredient:
        return []
    if first.medication_phase and second.medication_phase and first.medication_phase != second.medication_phase:
        return []
    fields = [key for key in ("administrations_per_day", "route", "duration_days")
              if getattr(left, key) is not None and getattr(right, key) is not None
              and getattr(left, key) != getattr(right, key)]
    lows = [value for value in (left.daily_mg_min, right.daily_mg_min) if value is not None]
    highs = [value for value in (left.daily_mg_max, right.daily_mg_max) if value is not None]
    if lows and highs and max(lows) > min(highs):
        fields.append("daily_mg")
    return fields


def conflicts_for(active, checks, groups, rows, resolutions):
    result = []
    all_ingredients = {ingredient for identity in resolutions.values() for ingredient in identity.ingredients}
    for index, first in enumerate(active):
        for second in active[index + 1:]:
            if first.source == second.source:
                continue
            both = [checks[first.id], checks[second.id]]
            if first.kind == second.kind == "target" and first.target == second.target:
                if max(first.bounds[0], second.bounds[0]) > min(first.bounds[1], second.bounds[1]):
                    result.append(finding("conflicting_targets", "В КР указаны непересекающиеся целевые диапазоны",
                                          both, facts={first.id: first.bounds, second.id: second.bounds}))
            if first.kind == second.kind == "regimen":
                discrepancies = regimen_conflict(first, second)
                if discrepancies:
                    result.append(finding("conflicting_regimens", "В применимых КР расходятся параметры режима",
                                          both, facts={"parameters": discrepancies,
                                                       first.id: first.regimen.model_dump(exclude_none=True),
                                                       second.id: second.regimen.model_dump(exclude_none=True)}))
            pair = {first.kind, second.kind}
            if "avoid" not in pair or not pair & {"recommend", "consider"}:
                continue
            positive, negative = (second, first) if first.kind == "avoid" else (first, second)
            if positive.medication_phase and negative.medication_phase and positive.medication_phase != negative.medication_phase:
                continue
            blocked = blocked_options(positive, negative, groups)
            selected = []
            if any(satisfied(option, all_ingredients, groups) for option in negative.alternatives):
                for row in rows:
                    if negative.medication_phase and row.phase != negative.medication_phase:
                        continue
                    ingredients = set(resolutions[row.id].ingredients)
                    if any(satisfied(option, all_ingredients, groups) and relevant(negative, ingredients, groups)
                           and any(expand(token, groups) & ingredients for token in option)
                           for option in positive.alternatives):
                        selected.append(row.id)
            if blocked or selected:
                title = "Одновременно применимы рекомендация и ограничение"
                result.append(finding("conflicting_therapy", title, both, selected,
                                      facts={"restricted_options": blocked,
                                             "all_options_restricted": len(blocked) == len(positive.alternatives)}))
    return result


def analyze(patient, catalog, digest, *, resolutions=None):
    source_by_id = {source.id: source for source in catalog.sources}
    diagnoses = sorted({row.icd10 for row in patient.diagnoses or []})
    unsupported = [code for code in diagnoses if not any(includes(code, supported)
                   for source in catalog.sources for supported in source.diagnoses)]
    rows = patient.medications or []
    if resolutions is None:
        resolver = Resolver(catalog)
        resolutions = {row.id: resolver.resolve(row) for row in rows}
    clinical = ClinicalContext(patient, resolutions)
    matched = {source.id for source in catalog.sources if any(
        includes(code, supported) for code in diagnoses for supported in source.diagnoses)}
    rules = [rule for rule in catalog.rules if rule.source in matched]
    states = {rule.id: applicable_rule(rule, source_by_id[rule.source], clinical) for rule in rules}
    superseded = {other: rule for rule in rules if states[rule.id].value is True for other in rule.supersedes if other in states}
    checks = {}
    for rule in rules:
        state = states[rule.id]
        replacement = superseded.get(rule.id)
        evidence = catalog.evidence(rule)
        facts = state.facts
        if replacement:
            state = Evaluation(False)
            facts = {**facts, "superseded_by": replacement.id}
            evidence += catalog.evidence(replacement)
        checks[rule.id] = Check(rule_id=rule.id, title=rule.title,
                                state={True: "applicable", False: "not_applicable", None: "insufficient_data"}[state.value],
                                facts=facts, missing_fields=sorted(state.missing), evidence=evidence)
    active = [rule for rule in rules if checks[rule.id].state == "applicable"]
    gaps, lifestyle, missing, results = [], [], [], []
    recommendations, unconfirmed = [], []
    for check in checks.values():
        if check.missing_fields:
            missing.append(finding("applicability_unknown", check.title, [check], missing=check.missing_fields))
    if patient.diagnoses is None or not patient.diagnoses_complete:
        missing.append(finding("incomplete_diagnoses", "Подтвердите полноту списка диагнозов",
                               missing=["diagnoses"], evidence_role="input_issue"))
    if patient.medications is None or not patient.medication_list_complete:
        missing.append(finding("incomplete_medications", "Подтвердите полноту списка назначений",
                               missing=["medications"], evidence_role="input_issue"))
    for rule in active:
        check = checks[rule.id]
        if rule.kind == "lifestyle":
            completed = rule.id in patient.lifestyle_completed if patient.lifestyle_completed is not None else None
            lifestyle.append(finding("lifestyle", check.title, [check], completed=completed))
        else:
            details = {"kind": rule.kind}
            if rule.alternatives:
                details["alternatives"] = rule.alternatives
            if rule.regimen:
                details["regimen"] = rule.regimen.model_dump(mode="json", exclude_none=True)
            if rule.target:
                details.update(target=rule.target, bounds=rule.bounds)
            kind = "applicable_recommendation"
            if rule.kind == "target" and rule.target in MEASURES and rule.bounds:
                actual, observation, needed = clinical.observation(rule.target, None)
                if needed:
                    missing.append(finding("target_missing", check.title, [check], missing=needed, facts=details))
                else:
                    beyond = outside_range(actual, *rule.bounds)
                    kind = "target_outside" if beyond else "target_inside"
                    details.update(measurement=observation, outside=beyond)
            recommendations.append(finding(kind, check.title, [check], facts=details))
        if rule.kind == "recommend" and not any(satisfied(o, clinical.ingredients, catalog.groups) for o in rule.alternatives):
            restrictions = [other for other in active if other.kind == "avoid" and other.medication_phase is None]
            blocked = [option for other in restrictions for option in blocked_options(rule, other, catalog.groups)]
            options = [option for option in rule.alternatives if option not in blocked]
            if not options:
                continue
            remainders = []
            for option in options:
                components = missing_components(option, clinical.ingredients, catalog.groups)
                remainders.append({"alternative": option, "missing_components": components,
                                   "missing_labels": [catalog.component_names.get(i, i) for i in components]})
            entry = finding("therapy_gap", check.title, [check],
                            facts={"alternatives": options, "missing_by_alternative": remainders})
            if clinical.complete_therapy:
                gaps.append(entry)
            else:
                missing.append(finding("gap_unknown", check.title, [check], missing=["medications"]))
    coverage = []
    for source in catalog.sources:
        if source.id not in matched:
            continue
        evidence = evidence_union([checks[rule.id] for rule in rules if rule.source == source.id])
        coverage.append(Coverage(source_id=source.id, title=source.title, edition=source.edition, url=source.url,
                                 sections=sorted({entry.section for entry in evidence}), evidence=evidence))
    search_checks = [checks[r.id] for r in rules if r.kind in {"recommend", "consider", "regimen", "strategy"}]
    reviewed_sections = {entry.source_id: entry.sections for entry in coverage}
    for row in rows:
        identity = resolutions[row.id]
        ingredients = set(identity.ingredients)
        notes = []
        if identity.status != "resolved":
            notes.append(finding(identity.status, "Уточните идентификатор, состав или форму препарата",
                                 medication_ids=[row.id], missing=[f"medications.{row.id}.identity"],
                                 evidence_role="input_issue"))
        else:
            for rule in rules:
                if not relevant(rule, ingredients, catalog.groups):
                    continue
                if rule.medication_phase and row.phase not in (None, rule.medication_phase):
                    continue
                check = checks[rule.id]
                if check.state == "insufficient_data":
                    notes.append(finding("medication_condition_unknown", check.title, [check], [row.id],
                                         check.missing_fields, {"kind": rule.kind}))
                elif check.state != "applicable":
                    continue
                elif rule.kind == "regimen":
                    group = [(other, resolutions[other.id]) for other in rows
                             if rule.regimen.ingredient in resolutions[other.id].ingredients
                             and (rule.medication_phase is None or other.phase == rule.medication_phase)]
                    if rule.medication_phase and row.phase is None:
                        notes.append(finding("medication_condition_unknown", check.title, [check], [row.id],
                                             [f"medications.{row.id}.phase"], {"kind": rule.kind}))
                        continue
                    notes.append(regimen_check(rule, check, group))
                elif rule.kind in {"recommend", "consider", "avoid"}:
                    matching_options = [option for option in rule.alternatives
                                        if any(expand(token, catalog.groups) & ingredients for token in option)]
                    if not any(satisfied(option, clinical.ingredients, catalog.groups) for option in matching_options):
                        if rule.kind in {"recommend", "consider"} and not clinical.complete_therapy:
                            notes.append(finding("medication_condition_unknown", check.title, [check], [row.id],
                                                 ["medications"], {"kind": rule.kind}))
                        continue
                    if rule.medication_phase and row.phase is None:
                        notes.append(finding("medication_condition_unknown", check.title, [check], [row.id],
                                             [f"medications.{row.id}.phase"], {"kind": rule.kind}))
                        continue
                    code = "restriction" if rule.kind == "avoid" else "supported"
                    notes.append(finding(code, check.title, [check], [row.id]))
            pending_indication = any(note.code == "medication_condition_unknown" and
                                     note.facts.get("kind") in {"recommend", "consider"} for note in notes)
            if not any(note.code == "supported" for note in notes) and not pending_indication:
                scope = search_checks or list(checks.values())
                reason = "no_basis_in_reviewed_sections" if scope else "no_supported_scope"
                title = "В проверенных разделах основание не найдено" if scope else "Для переданных диагнозов анализ терапии недоступен"
                entry = finding(reason, title, scope, [row.id], evidence_role="search_scope" if scope else "input_issue",
                                facts={"unsupported_diagnoses": unsupported, "full_guidelines_reviewed": False,
                                       "diagnosis_list_complete": patient.diagnoses_complete and patient.diagnoses is not None,
                                       "reviewed_sections": reviewed_sections, "medication_label": identity.label,
                                       "ingredients": sorted(ingredients)})
                notes.append(entry)
                if scope:
                    unconfirmed.append(entry)
        codes = {note.code for note in notes}
        supported = {rule_id for note in notes if note.code == "supported" for rule_id in note.rule_ids}
        if supported:
            covered = {
                ingredient
                for rule in active if rule.id in supported
                for option in rule.alternatives if satisfied(option, clinical.ingredients, catalog.groups)
                for token in option for ingredient in expand(token, catalog.groups)
            }
            indication = "supported" if ingredients <= covered else "partial"
            if indication == "partial":
                entry = finding("partial_component_support", "Есть основание только для части состава",
                                [checks[r.id] for r in active if r.id in supported], [row.id],
                                facts={"uncovered_ingredients": sorted(ingredients - covered),
                                       "medication_label": identity.label})
                notes.append(entry)
                unconfirmed.append(entry)
        elif "no_basis_in_reviewed_sections" in codes:
            indication = "not_found"
        elif "no_supported_scope" in codes:
            indication = "outside_scope"
        else:
            indication = "insufficient_data"
        if "regimen_deviation" in codes:
            regimen = "deviates"
        elif "regimen_unknown" in codes or any(note.code == "medication_condition_unknown" and
                                               note.facts.get("kind") == "regimen" for note in notes):
            regimen = "insufficient_data"
        elif "regimen_conforms" in codes:
            regimen = "conforms"
        else:
            regimen = "not_covered"
        if codes & {"restriction", "regimen_deviation"}:
            verdict = "deviates"
        elif indication == "supported" and not codes & {"medication_condition_unknown", "regimen_unknown"}:
            verdict = "conforms"
        else:
            verdict = "undetermined"
        results.append(MedicationResult(id=row.id, label=identity.label, ingredients=list(identity.ingredients),
                                        resolution=identity.status, candidates=identity.candidates,
                                        verdict=verdict, indication_status=indication, regimen_status=regimen,
                                        findings=notes))
        for note in notes:
            if note.missing_fields:
                missing.append(note)
    return Analysis(case_id=patient.case_id, engine_version=__version__, catalog_version=catalog.version,
                    catalog_sha256=digest, dictionary_version=catalog.dictionary_version,
                    clinical_review=catalog.clinical_review, diagnoses=diagnoses, unsupported_diagnoses=unsupported,
                    coverage=coverage, checks=list(checks.values()), medications=results, gaps=gaps,
                    applicable_recommendations=recommendations, unconfirmed_medications=unconfirmed,
                    lifestyle=lifestyle, conflicts=conflicts_for(active, checks, catalog.groups, rows, resolutions),
                    missing_data=missing)
