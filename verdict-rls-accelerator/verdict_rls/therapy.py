
"""Versioned, evidence-linked extensions to the clinical analysis."""
from collections import defaultdict
from hashlib import sha256
from itertools import combinations, product
import json
import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, PositiveInt, model_validator

from .catalog import Condition, Product, ROOT, condition_paths
from .engine import ClinicalContext, Resolver, analyze, daily_dose, includes, ingredient_doses
from .models import Analysis, AnalysisRequest, Code, Evidence, Input, Key, Positive
from .source_text import html_text, name_key, normalize_space


class Document(Input):
    id: Key
    edition: str
    title: str
    url: str
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    kind: Literal["guideline", "instruction", "rls"]

    @model_validator(mode="after")
    def official_location(self):
        url = urlsplit(self.url)
        hosts = {
            "guideline": {"cr.minzdrav.gov.ru"},
            "instruction": {"grls.rosminzdrav.ru", "grls.minzdrav.gov.ru", "www.rlsnet.ru"},
            "rls": {"www.rlsnet.ru", "aurora.rlsnet.ru", "rlsnet.ru"},
        }
        if url.scheme != "https" or url.hostname not in hosts[self.kind] or url.username or url.password:
            raise ValueError("Укажите ссылку на документ допустимого официального источника")
        if self.kind == "guideline" and url.path != f"/view-cr/{self.id}":
            raise ValueError("Ссылка должна указывать на точную редакцию КР")
        return self


class Anchor(Input):
    source: Key
    section: str = Field(min_length=1)
    locator: str = Field(min_length=1)
    text: str = Field(min_length=12)
    quote: str = Field(min_length=12)
    upstream_section: Key | None = None

    @model_validator(mode="after")
    def check_quote(self):
        if normalize_space(self.quote) not in normalize_space(self.text):
            raise ValueError("Цитата отсутствует в сохранённом фрагменте")
        return self


class Profile(Input):
    product: Key
    form: Key
    route: Key
    release: Key
    strength_mg: dict[Key, PositiveInt]
    evidence: list[Anchor] = Field(min_length=1)


class Interaction(Input):
    id: Key
    pair: tuple[Key, Key]
    title: str
    effect: str
    direction: Literal["left_to_right", "right_to_left", "bidirectional", "unspecified"]
    severity: Literal["avoid", "monitor", "caution"]
    effect_change: Literal["increases", "decreases", "unspecified"] = "unspecified"
    diagnoses: list[Code] = Field(default_factory=list)
    when: Condition | None = None
    unless: Condition | None = None
    routes: tuple[Key | None, Key | None] = (None, None)
    minimum_daily_mg: tuple[Positive | None, Positive | None] = (None, None)
    distinct_appointments: bool = False
    evidence: list[Anchor] = Field(min_length=1)

    @model_validator(mode="after")
    def exception_scope(self):
        paths = {*condition_paths(self.when), *condition_paths(self.unless)}
        if any(path.startswith("diagnosis.") for path in paths):
            raise ValueError("Стадия требует отдельного правила для конкретного диагноза")
        return self


class TherapyCatalog(Input):
    version: Key
    compatible_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    compatibility_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    review: Literal["prototype", "expert_reviewed"] = "prototype"
    sources: list[Document]
    products: list[Product] = Field(default_factory=list)
    groups: dict[Key, list[Key]] = Field(default_factory=dict)
    interactions: list[Interaction]
    profiles: list[Profile] = Field(default_factory=list)
    scope_notes: dict[Key, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def references(self):
        sources = {source.id: source for source in self.sources}
        for collection, key in [(self.sources, "id"), (self.products, "id"),
                                (self.interactions, "id"), (self.profiles, "product")]:
            if len({getattr(row, key) for row in collection}) != len(collection):
                raise ValueError("Повторяющийся идентификатор в расширении")
        for record in [*self.interactions, *self.profiles]:
            for anchor in record.evidence:
                if anchor.source not in sources:
                    raise ValueError(f"Неизвестный источник {anchor.source}")
        if set(self.scope_notes) - sources.keys():
            raise ValueError("Неизвестный источник в описании покрытия")
        return self

    def validate_catalog(self, base):
        products = {p.id: p for p in (*base.products, *self.products)}
        if len(products) != len(base.products) + len(self.products):
            raise ValueError("Расширение не может переопределять позиции основного каталога")
        ingredients = {ingredient for p in products.values() for ingredient in p.ingredients}
        groups = base.groups | self.groups
        if set(self.groups) & set(base.groups) or set(groups) & ingredients:
            raise ValueError("Группы и вещества должны иметь уникальные идентификаторы")
        if any(not members or not set(members) <= ingredients for members in self.groups.values()):
            raise ValueError("Неизвестный состав группы расширения")
        for edge in self.interactions:
            if not set(edge.pair) <= ingredients | groups.keys():
                raise ValueError(f"Неизвестное вещество или группа в {edge.id}")
        for profile in self.profiles:
            matched = products.get(profile.product)
            if (not matched or set(matched.ingredients) != set(profile.strength_mg)
                    or matched.formulation != profile.release):
                raise ValueError("Данные формы расходятся со справочником состава")
        return groups

    def citations(self, anchors):
        sources = {source.id: source for source in self.sources}
        return [
            Evidence(source_id=source.id, edition=source.edition, title=source.title, url=source.url,
                     section=anchor.section, locator=anchor.locator, quote=anchor.quote, snapshot_sha256=source.sha256)
            for anchor in anchors for source in (sources[anchor.source],)
        ]


class ExtendedRequest(AnalysisRequest):
    therapy_version: Key | None = None


class PairResult(Input):
    ingredients: tuple[str, str]
    labels: tuple[str, str]
    medication_ids: list[str]
    within_same_medication: bool
    between_medications: bool
    state: Literal["supported", "insufficient_data", "not_applicable", "not_found", "conflicting_sources"]
    findings: list[dict] = Field(default_factory=list)


class ExtendedReport(Input):
    analysis: Analysis
    therapy_version: str | None
    therapy_sha256: str | None
    clinical_review: str | None
    medication_list_complete: bool
    unresolved_medications: list[str]
    sources: list[dict]
    interactions: list[PairResult]
    pair_count: int
    returned_pair_count: int
    duplicates: list[dict]
    medication_options: list[dict]
    graph: dict


def therapy_directory():
    return Path(os.getenv("VERDICT_THERAPY_DIR", ROOT / ".verdict" / "therapy"))


def stage_files():
    return sorted((*((ROOT / "data" / "therapy").glob("*.json")), *therapy_directory().glob("*.json")),
                  key=lambda path: path.stem)


def compatibility_signature(catalog, bundle):
    families = {source.id.split("_", 1)[0] for source in bundle.sources if source.kind == "guideline"}
    documents = {source.id: source.upstream_sha256 for source in catalog.sources
                 if source.id.split("_", 1)[0] in families}
    data = {"dictionary_version": catalog.dictionary_version,
            "products": [item.model_dump(mode="json") for item in catalog.products],
            "groups": catalog.groups,
            "documents": documents}
    return sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def verified_sources(bundle, reference, source_dir):
    for source in bundle.sources:
        if source.kind == "guideline":
            data = reference.document(source.id)
            if data is None or data[2] == 4:
                raise ValueError(f"Действующая редакция {source.id} отсутствует в локальном справочнике")
            _, raw, _ = data
            document = json.loads(raw)
            sections = {section["id"]: html_text(section.get("content") or "") for section in document["obj"]["sections"]}
        else:
            if source_dir is None:
                raise ValueError("Для инструкций и выгрузки РЛС укажите папку с исходными документами")
            files = [source_dir / (source.id + suffix) for suffix in (".html", ".txt", ".json")]
            files = [path for path in files if path.is_file()]
            if len(files) != 1:
                raise ValueError(f"Для {source.id} нужен один исходный файл")
            raw = files[0].read_bytes()
            if files[0].suffix == ".json":
                def values(value):
                    if isinstance(value, dict):
                        return " ".join(values(item) for item in value.values())
                    if isinstance(value, list):
                        return " ".join(values(item) for item in value)
                    return str(value) if value is not None else ""
                content = values(json.loads(raw))
            else:
                content = raw.decode("utf-8-sig")
            sections = {None: html_text(content)}
        if sha256(raw).hexdigest() != source.sha256:
            raise ValueError(f"Контрольная сумма источника {source.id} не совпадает")
        for record in [*bundle.interactions, *bundle.profiles]:
            for anchor in record.evidence:
                if anchor.source == source.id:
                    section = sections.get(anchor.upstream_section)
                    if section is None or normalize_space(anchor.quote) not in section:
                        raise ValueError(f"Цитата для {source.id} отсутствует в указанном документе")


def read_therapy(path):
    raw = Path(path).read_bytes()
    bundle = TherapyCatalog.model_validate_json(raw)
    canonical = json.dumps(bundle.model_dump(mode="json"), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return bundle, sha256(canonical.encode()).hexdigest()


def select_therapy(catalog, base_digest, requested=None):
    matches = []
    seen = {}
    for path in stage_files():
        bundle, digest = read_therapy(path)
        if path.stem != bundle.version:
            raise ValueError("Имя файла расширения должно совпадать с его версией")
        if bundle.version in seen and seen[bundle.version] != digest:
            raise ValueError("Два разных файла расширения имеют одну версию")
        seen[bundle.version] = digest
        compatible = (bundle.compatible_sha256 == base_digest or
                      (bundle.compatibility_sha256 and compatibility_signature(catalog, bundle) == bundle.compatibility_sha256))
        if requested is not None and bundle.version == requested:
            if not compatible:
                raise ValueError("Версия графа предназначена для другой версии КР")
            matches.append((bundle, digest))
        elif requested is None and compatible:
            matches.append((bundle, digest))
    if requested is not None and not matches:
        raise KeyError(requested)
    return matches[-1] if matches else (None, None)


def occurrences(pair, by_ingredient):
    return [(left, right) for left, right in product(*(by_ingredient[value] for value in pair))]


def applicability(edge, case, clinical, appointment_pairs, ordered):
    missing = set()
    source_facts = {}
    diagnoses = sorted(row.icd10 for row in case.diagnoses or [])
    absent = [code for code in edge.diagnoses if not any(includes(current, code) for current in diagnoses)]
    if absent and case.diagnoses_complete and case.diagnoses is not None:
        return "not_applicable", {}, []
    if absent:
        missing.add("diagnoses")
    if edge.diagnoses:
        source_facts["icd"] = diagnoses
    if edge.when is not None:
        condition = clinical.evaluate(edge.when)
        if condition.value is False:
            return "not_applicable", source_facts | condition.facts, []
        source_facts.update(condition.facts)
        missing.update(condition.missing)
    if edge.unless is not None:
        exception = clinical.evaluate(edge.unless)
        if exception.value is True:
            return "not_applicable", source_facts | exception.facts, []
        source_facts.update(exception.facts)
        missing.update(exception.missing)
    if any(edge.routes) or any(edge.minimum_daily_mg):
        possible = []
        for rows in appointment_pairs:
            unknown = set()
            facts = {}
            matches = True
            for row, ingredient, route, minimum in zip(rows, ordered, edge.routes, edge.minimum_daily_mg):
                regimen = row.regimen
                prefix = f"medications.{row.id}.regimen."
                if route:
                    actual = regimen.route if regimen else None
                    if actual is None:
                        unknown.add(prefix + "route")
                    else:
                        matches &= actual == route
                        facts[prefix + "route"] = actual
                if minimum is not None:
                    doses = ingredient_doses(regimen, clinical.resolutions[row.id], ingredient)
                    amount, needed = daily_dose(doses, regimen.administrations_per_day if regimen else None)
                    if needed:
                        unknown.add(prefix + needed)
                    else:
                        matches &= amount >= minimum
                        facts[prefix + "daily_mg." + ingredient] = str(amount)
            if matches:
                possible.append((unknown, facts))
        if not possible:
            return "not_applicable", source_facts, []
        if known := [facts for unknown, facts in possible if not unknown]:
            for facts in known:
                source_facts.update(facts)
        else:
            missing.update(path for unknown, _ in possible for path in unknown)
    return ("insufficient_data" if missing else "supported"), source_facts, sorted(missing)


def medication_options(case, report, base, bundle, resolved):
    product_map = {p.id: p for p in (*base.products, *(bundle.products if bundle else []))}
    available = defaultdict(list)
    for position in product_map.values():
        if len(position.ingredients) == 1:
            available[position.ingredients[0]].append(position)
    profiles = {p.product: p for p in bundle.profiles} if bundle else {}
    output = []
    checks = {check.rule_id: check for check in report.checks if check.state == "applicable"}
    for row in case.medications or []:
        current = resolved[row.id]
        profile = profiles.get(current.product_id)
        if profile and row.regimen and row.regimen.route not in (None, profile.route):
            profile = None
        exact = []
        if profile:
            for other in profiles.values():
                if other.product == profile.product or (
                    other.form, other.route, other.release, other.strength_mg
                ) != (profile.form, profile.route, profile.release, profile.strength_mg):
                    continue
                exact.append({"product": other.product, "label": product_map[other.product].label,
                              "strength_mg": other.strength_mg, "route": other.route,
                              "evidence": bundle.citations([*profile.evidence, *other.evidence])})
        alternatives = []
        for rule in base.rules:
            if rule.kind not in {"recommend", "consider"} or rule.id not in checks or not current.ingredients:
                continue
            expanded = [[set(base.groups.get(token, [token])) for token in option] for option in rule.alternatives]
            if not any(set(current.ingredients) & set.union(*option) for option in expanded):
                continue
            contained = {ingredient for other in case.medications or [] if other.id != row.id
                         for ingredient in resolved[other.id].ingredients}
            for tokens, groups in zip(rule.alternatives, expanded):
                missing_slots = [group for group in groups if not (group & contained)]
                if len(missing_slots) != 1:
                    if missing_slots:
                        alternatives.append({"rule_id": rule.id, "kind": rule.kind,
                                             "label": checks[rule.id].title, "components": tokens,
                                             "evidence": checks[rule.id].evidence, "facts": checks[rule.id].facts})
                    continue
                for candidate in sorted(missing_slots[0] - set(current.ingredients)):
                    candidates = available[candidate]
                    representative = next((p for p in candidates if p.id == candidate), None)
                    if representative is not None:
                        alternatives.append({"rule_id": rule.id, "kind": rule.kind, "product": representative.id,
                                             "label": representative.label, "components": tokens,
                                             "evidence": checks[rule.id].evidence, "facts": checks[rule.id].facts})
        unique_alternatives = {(item["rule_id"], item.get("product"), tuple(item["components"])): item
                               for item in alternatives}
        output.append({"medication_id": row.id, "label": current.label, "profile_known": profile is not None,
                       "exact": exact, "alternatives": list(unique_alternatives.values())})
    return output


PAIR_LIMIT = 5000
FINDING_ORDER = {"supported": 0, "conflicting_sources": 0, "insufficient_data": 1,
                 "not_applicable": 2, "not_found": 3}


def extended_analysis(case, base, base_digest, bundle, digest):
    groups = bundle.validate_catalog(base) if bundle else base.groups
    lookup = base.model_copy(update={"products": [*base.products, *bundle.products]}) if bundle else base
    resolver = Resolver(lookup)
    resolved = {row.id: resolver.resolve(row) for row in case.medications or []}
    report = analyze(case, base, base_digest, resolutions=resolved)
    clinical = ClinicalContext(case, resolved)
    by_ingredient = defaultdict(list)
    for row in case.medications or []:
        for ingredient in sorted(set(resolved[row.id].ingredients)):
            by_ingredient[ingredient].append(row)
    ingredients = sorted(by_ingredient)
    # Ingredient labels describe the substance independently of a presentation or brand.
    names = {p.id: p.label.split(",", 1)[0] for p in base.products if tuple(p.ingredients) == (p.id,)}
    names.update(base.component_names)
    if bundle:
        names.update({p.ingredients[0]: p.label for p in bundle.products
                      if len(p.ingredients) == 1 and p.id == p.ingredients[0]})
    labeled = lambda key: names.get(key, key)
    findings = defaultdict(list)
    for edge in bundle.interactions if bundle else ():
        left, right = (set(groups.get(token, [token])) & by_ingredient.keys() for token in edge.pair)
        evidence = bundle.citations(edge.evidence)
        for ordered in sorted(product(left, right)):
            if ordered[0] == ordered[1]:
                continue
            if left == right and edge.direction in {"bidirectional", "unspecified"} and edge.routes[0] == edge.routes[1] and edge.minimum_daily_mg[0] == edge.minimum_daily_mg[1] and ordered != tuple(sorted(ordered)):
                continue
            relevant_pairs = occurrences(ordered, by_ingredient)
            if edge.distinct_appointments:
                relevant_pairs = [(a, b) for a, b in relevant_pairs if a.id != b.id]
            if not relevant_pairs:
                continue
            state, facts, missing = applicability(edge, case, clinical, relevant_pairs, ordered)
            findings[tuple(sorted(ordered))].append({
                "rule_id": edge.id, "title": edge.title, "severity": edge.severity, "effect": edge.effect,
                "direction": edge.direction, "effect_change": edge.effect_change, "state": state, "ingredients": ordered, "labels": [labeled(key) for key in ordered],
                "medication_ids": sorted({row.id for pair in relevant_pairs for row in pair}),
                "facts": facts, "missing_fields": missing, "evidence": evidence,
            })
    pair_count = len(ingredients) * (len(ingredients) - 1) // 2

    def pair_result(pair):
        matching = findings.get(pair, [])
        statuses = {record["state"] for record in matching}
        applicable = [item for item in matching if item["state"] == "supported"]
        claims = defaultdict(set)
        for item in applicable:
            direction_key = item["ingredients"]
            if item["direction"] == "right_to_left":
                direction_key = tuple(reversed(direction_key))
            elif item["direction"] in {"bidirectional", "unspecified"}:
                direction_key = tuple(sorted(direction_key)), item["direction"]
            claims[(name_key(item["effect"]), direction_key)].add(item["effect_change"])
        if any({"increases", "decreases"} <= outcomes for outcomes in claims.values()):
            state = "conflicting_sources"
        elif statuses:
            state = min(statuses, key=FINDING_ORDER.__getitem__)
        else:
            state = "not_found"
        left_ids, right_ids = ({row.id for row in by_ingredient[key]} for key in pair)
        return PairResult(ingredients=pair, labels=tuple(labeled(value) for value in pair),
                          medication_ids=sorted(left_ids | right_ids), within_same_medication=bool(left_ids & right_ids),
                          between_medications=len(left_ids | right_ids) > 1, state=state,
                          findings=matching)
    pairs = [pair_result(pair) for pair in sorted(findings)]
    for pair in combinations(ingredients, 2):
        if len(pairs) >= PAIR_LIMIT:
            break
        if pair not in findings:
            pairs.append(pair_result(pair))
    pairs.sort(key=lambda result: (FINDING_ORDER[result.state], result.ingredients))
    duplicates = [
        {"ingredient": ingredient, "label": labeled(ingredient),
         "medication_ids": [row.id for row in by_ingredient[ingredient]],
         "medication_labels": [resolved[row.id].label for row in by_ingredient[ingredient]],
         "facts": {row.id: {"name": row.name, "ingredients": resolved[row.id].ingredients}
                   for row in by_ingredient[ingredient]},
         "evidence": bundle.citations([anchor for profile in bundle.profiles
                         if profile.product in {resolved[row.id].product_id for row in by_ingredient[ingredient]}
                         for anchor in profile.evidence]) if bundle else []}
        for ingredient in ingredients if len(by_ingredient[ingredient]) > 1
    ]
    graph = {
        "medications": [{"id": row.id, "label": resolved[row.id].label,
                         "ingredients": sorted(set(resolved[row.id].ingredients))} for row in case.medications or []],
        "ingredients": [{"id": key, "label": labeled(key)} for key in ingredients],
        "interactions": [{"ingredients": pair.ingredients, "state": pair.state,
                          "rule_ids": [item["rule_id"] for item in pair.findings]}
                         for pair in pairs if pair.findings],
    }
    return ExtendedReport(
        analysis=report, therapy_version=bundle.version if bundle else None, therapy_sha256=digest,
        clinical_review=bundle.review if bundle else None,
        medication_list_complete=case.medications is not None and case.medication_list_complete,
        unresolved_medications=[key for key, value in resolved.items() if not value.ingredients],
        sources=[source.model_dump() | {"note": bundle.scope_notes.get(source.id)} for source in bundle.sources] if bundle else [],
        interactions=pairs, pair_count=pair_count, returned_pair_count=len(pairs), duplicates=duplicates,
        medication_options=medication_options(case, report, base, bundle, resolved), graph=graph,
    )


CYRILLIC = str.maketrans({"а":"a", "б":"b", "в":"v", "г":"g", "д":"d", "е":"e", "ж":"zh",
                        "з":"z", "и":"i", "й":"i", "к":"k", "л":"l", "м":"m", "н":"n",
                        "о":"o", "п":"p", "р":"r", "с":"s", "т":"t", "у":"u", "ф":"f",
                        "х":"h", "ц":"c", "ч":"ch", "ш":"sh", "щ":"sch",
                        "ы":"y", "э":"e", "ю":"yu", "я":"ya", "ь":"", "ъ":""})


def suggestions(query, products, limit=8):
    from difflib import SequenceMatcher

    query = name_key(query).translate(CYRILLIC)
    if len(query) < 2:
        return []
    found = []
    for position in products:
        names = {name_key(value).translate(CYRILLIC) for value in (position.label, *position.aliases)}
        score = max(1 if name == query else .95 if name.startswith(query) else
                    SequenceMatcher(None, query, name).ratio() for name in names)
        if score >= .63:
            found.append((score, position.label))
    return list(dict.fromkeys(label for _, label in sorted(found, key=lambda pair: (-pair[0], pair[1]))))[:limit]
