from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
from typing import Literal

from pydantic import Field, model_validator

from .models import Context, Evidence, Input, Key
from .source_text import normalize_space

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = re.compile(r"https://cr\.minzdrav\.gov\.ru/view-cr/\d+_\d+")
LEAF = {"icd", "age_years", "sex", "diagnosis.stage", "diagnosis.grade", "derived.hba1c_above_target"}
LEAF_PREFIXES = ("observation.", "context.", "therapy.", "term.")


class Condition(Input):
    all: list["Condition"] | None = None
    any: list["Condition"] | None = None
    negate: "Condition | None" = None
    field: str | None = None
    op: Literal["eq", "in", "lt", "lte", "gt", "gte"] = "eq"
    value: str | list[str] | bool | int | float | None = None
    max_age_days: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def proper_expression(self):
        forms = [self.all, self.any, self.negate, self.field]
        if sum(item is not None for item in forms) != 1 or self.all == [] or self.any == []:
            raise ValueError("Условие должно содержать одну непустую операцию")
        if self.field is not None:
            if self.field not in LEAF and not self.field.startswith(LEAF_PREFIXES):
                raise ValueError(f"Неизвестный путь условия {self.field}")
            if self.value is None or (self.op == "in") != isinstance(self.value, list):
                raise ValueError("Некорректное значение в условии")
            observed = self.field.startswith("observation.") or self.field == "derived.hba1c_above_target"
            numeric = observed or self.field in {"age_years", "context.child_pugh", "context.hba1c_target"}
            if self.max_age_days is not None and not observed:
                raise ValueError("Срок актуальности задаётся только для измерения")
            if self.field.startswith("context.") and self.field[8:] not in Context.model_fields:
                raise ValueError(f"Неизвестное поле контекста {self.field}")
            if self.op in {"lt", "lte", "gt", "gte"} and (not numeric or type(self.value) not in {int, float}):
                raise ValueError("Для сравнения нужны числовое поле и числовое значение")
            if self.field == "icd" and (
                self.op not in {"eq", "in"} or
                not all(isinstance(code, str) and re.fullmatch(r"[A-Z][0-9]{2}(?:\.[0-9A-Z]{1,4})?", code)
                        for code in (self.value if self.op == "in" else [self.value]))
            ):
                raise ValueError("Для условия МКБ-10 укажите код или список кодов")
        return self


class RegimenRule(Input):
    ingredient: Key
    daily_mg_max: float | None = Field(default=None, gt=0)
    daily_mg_min: float | None = Field(default=None, gt=0)
    single_mg_min: float | None = Field(default=None, gt=0)
    single_mg_max: float | None = Field(default=None, gt=0)
    administrations_per_day: float | None = Field(default=None, gt=0)
    route: Key | None = None
    duration_days: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def proper_ranges(self):
        for lower, upper in ((self.daily_mg_min, self.daily_mg_max), (self.single_mg_min, self.single_mg_max)):
            if lower is not None and upper is not None and lower > upper:
                raise ValueError("Нижняя граница дозы превышает верхнюю")
        return self


class Passage(Input):
    key: Key
    section: str
    locator: str
    text: str


class Source(Input):
    id: Key
    edition: str
    title: str
    url: str
    upstream_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    diagnoses: list[str] = Field(min_length=1)
    passages: list[Passage] = Field(min_length=1)


class Citation(Input):
    passage: Key
    quote: str = Field(min_length=12)
    uur: str | None = None
    udd: int | None = Field(default=None, ge=1, le=5)


class Rule(Input):
    id: Key
    source: Key
    title: str
    kind: Literal["recommend", "consider", "avoid", "regimen", "lifestyle", "target", "strategy"]
    when: Condition
    unless: Condition | None = None
    citations: list[Citation] = Field(min_length=1)
    alternatives: list[list[Key]] = Field(default_factory=list)
    regimen: RegimenRule | None = None
    target: Key | None = None
    bounds: tuple[float, float] | None = None
    supersedes: list[Key] = Field(default_factory=list)
    medication_phase: Literal["start", "continue"] | None = None

    @model_validator(mode="after")
    def action_shape(self):
        if self.kind in {"recommend", "consider", "avoid"} and (
            not self.alternatives or any(not option for option in self.alternatives)
        ):
            raise ValueError("Правило терапии должно задавать непустые альтернативы")
        if self.kind == "regimen" and self.regimen is None:
            raise ValueError("Отсутствует режим")
        if self.kind == "target" and (
            not self.target or self.bounds is None or self.bounds[0] > self.bounds[1]
        ):
            raise ValueError("Некорректный диапазон")
        return self


class Product(Input):
    id: Key
    label: str
    aliases: list[str]
    ingredients: list[Key] = Field(min_length=1)
    formulation: Key | None = None
    rls_substance_id: int | None = None
    rls_form_id: int | None = None
    esklp_klp: Key | None = None
    esklp_smnn: Key | None = None


class IdentifierMapping(Input):
    system: Literal["esklp_klp", "esklp_smnn", "rls_substance_id"]
    code: Key
    product: Key
    source: str = Field(min_length=1, max_length=250)


class Catalog(Input):
    version: Key
    dictionary_version: Key
    clinical_review: Literal["prototype", "expert_reviewed"]
    sources: list[Source]
    rules: list[Rule]
    products: list[Product]
    groups: dict[Key, list[Key]]
    component_names: dict[Key, str] = Field(default_factory=dict)
    identifiers: list[IdentifierMapping] = Field(default_factory=list)

    @model_validator(mode="after")
    def verified_graph(self):
        sources = unique(self.sources, "id")
        rules = unique(self.rules, "id")
        products = unique(self.products, "id")
        passages = {key: unique(source.passages, "key") for key, source in sources.items()}
        for entry in sources.values():
            if not UPSTREAM.fullmatch(entry.url) or not entry.url.endswith("/" + entry.id):
                raise ValueError(f"Непроверенный URL источника {entry.id}")
        for mapping in self.identifiers:
            if mapping.product not in products:
                raise ValueError(f"Неизвестная позиция для кода {mapping.code}")
            if mapping.system == "rls_substance_id" and not re.fullmatch(r"[1-9][0-9]*", mapping.code):
                raise ValueError(f"Некорректный числовой код РЛС {mapping.code}")
        ingredients = {ingredient for product in products.values() for ingredient in product.ingredients}
        if ingredients.intersection(self.groups):
            raise ValueError("Идентификаторы групп и МНН должны различаться")
        if any(not members or not set(members) <= ingredients for members in self.groups.values()):
            raise ValueError("Некорректное членство в группе")
        for rule in rules.values():
            available = passages.get(rule.source, {})
            for citation in rule.citations:
                passage = available.get(citation.passage)
                if passage is None or normalize_space(citation.quote) not in normalize_space(passage.text):
                    raise ValueError(f"Фрагмент {citation.passage} отсутствует в источнике {rule.source}")
            targets = {item for option in rule.alternatives for item in option}
            if not targets <= ingredients | self.groups.keys():
                raise ValueError(f"Неизвестное МНН или группа в {rule.id}")
            if rule.regimen and rule.regimen.ingredient not in ingredients:
                raise ValueError(f"Неизвестное МНН режима в {rule.id}")
            for other in rule.supersedes:
                if other not in rules or rules[other].supersedes or other == rule.id:
                    raise ValueError(f"Некорректное исключение {rule.id} → {other}")
        return self

    def evidence(self, rule):
        source = next(item for item in self.sources if item.id == rule.source)
        passages = {item.key: item for item in source.passages}
        return [
            Evidence(
                source_id=source.id, edition=source.edition, title=source.title, url=source.url,
                section=passages[c.passage].section, locator=passages[c.passage].locator,
                quote=c.quote, uur=c.uur, udd=c.udd, snapshot_sha256=source.upstream_sha256,
                passage_key=c.passage,
            )
            for c in rule.citations
        ]


def unique(items, field):
    result = {getattr(item, field): item for item in items}
    if len(result) != len(items):
        raise ValueError(f"Повторяющийся {field}")
    return result


def condition_paths(node):
    if node is None:
        return
    if node.field:
        yield node.field
    elif node.negate:
        yield from condition_paths(node.negate)
    else:
        for branch in node.all or node.any:
            yield from condition_paths(branch)


def read_catalog(path):
    return Catalog.model_validate_json(Path(path).read_bytes())


def canonical(catalog):
    payload = catalog.model_dump(mode="json")
    # Keep the canonical bytes of snapshots shipped before per-administration bounds existed.
    for rule in payload["rules"]:
        if regimen := rule.get("regimen"):
            for key in ("single_mg_min", "single_mg_max"):
                if regimen[key] is None:
                    regimen.pop(key)
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class Repository:
    def __init__(self, path):
        self.path = Path(path)

    def connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return closing(sqlite3.connect(self.path, timeout=15))

    def initialize(self, seed):
        with self.connect() as conn, conn:
            conn.execute("CREATE TABLE IF NOT EXISTS versions (id TEXT PRIMARY KEY, digest TEXT NOT NULL, payload TEXT NOT NULL)")
            conn.execute("CREATE TABLE IF NOT EXISTS active_catalog (slot INTEGER PRIMARY KEY CHECK(slot = 1), version TEXT NOT NULL REFERENCES versions(id))")
            conn.execute("CREATE TABLE IF NOT EXISTS graph (version TEXT, src TEXT, relation TEXT, dst TEXT, PRIMARY KEY(version, src, relation, dst))")
            conn.execute("CREATE TABLE IF NOT EXISTS rule_reviews (version TEXT, rule_id TEXT, attestation TEXT, PRIMARY KEY(version, rule_id))")
        self.install(seed, initialize=True)

    def install(self, catalog, initialize=False, *, review=None):
        catalog = Catalog.model_validate(catalog.model_dump(mode="json"))
        payload = canonical(catalog)
        digest = sha256(payload.encode()).hexdigest()
        edges = set()
        for rule in catalog.rules:
            edges.add((catalog.version, rule.id, "source", rule.source))
            edges.update((catalog.version, rule.id, "uses_fact", path) for path in condition_paths(rule.when))
            edges.update((catalog.version, rule.id, "exception_fact", path) for path in condition_paths(rule.unless))
            edges.update((catalog.version, rule.id, "target", target) for option in rule.alternatives for target in option)
            edges.update((catalog.version, rule.id, "exception_to", other) for other in rule.supersedes)
            if rule.regimen:
                edges.add((catalog.version, rule.id, "regimen_for", rule.regimen.ingredient))
        for group, members in catalog.groups.items():
            edges.update((catalog.version, group, "has_member", member) for member in members)
        with self.connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute("SELECT digest FROM versions WHERE id = ?", (catalog.version,)).fetchone()
            if existing and existing[0] != digest:
                raise ValueError(f"Версия {catalog.version} уже имеет другое содержимое")
            if not existing:
                conn.execute("INSERT INTO versions VALUES (?, ?, ?)", (catalog.version, digest, payload))
            conn.executemany("INSERT OR IGNORE INTO graph VALUES (?, ?, ?, ?)", sorted(edges))
            if review:
                attestation = json.dumps(review, ensure_ascii=False, sort_keys=True)
                registered = conn.execute("SELECT attestation FROM rule_reviews WHERE version=? AND rule_id=?",
                                          (catalog.version, review["rule_id"])).fetchone()
                if registered and registered[0] != attestation:
                    raise ValueError("Для правила в этой версии уже записано другое подтверждение")
                conn.execute("INSERT OR IGNORE INTO rule_reviews VALUES (?, ?, ?)",
                             (catalog.version, review["rule_id"], attestation))
            if initialize:
                conn.execute("INSERT OR IGNORE INTO active_catalog VALUES (1, ?)", (catalog.version,))
        return digest

    def get(self, version=None):
        with self.connect() as conn:
            if version is None:
                row = conn.execute("SELECT digest, payload FROM versions JOIN active_catalog ON versions.id = active_catalog.version").fetchone()
            else:
                row = conn.execute("SELECT digest, payload FROM versions WHERE id = ?", (version,)).fetchone()
        if row is None:
            raise KeyError(version)
        digest, payload = row
        if sha256(payload.encode()).hexdigest() != digest:
            raise ValueError("Нарушена целостность базы")
        return Catalog.model_validate_json(payload), digest

    def activate(self, version, expected_digest):
        with self.connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT digest FROM versions WHERE id = ?", (version,)).fetchone()
            if row is None or row[0] != expected_digest:
                raise ValueError("Указанная версия или SHA-256 не совпадает с установленной базой")
            conn.execute("UPDATE active_catalog SET version = ? WHERE slot = 1", (version,))

    def diff(self, old, new):
        before, _ = self.get(old)
        after, _ = self.get(new)
        left = {r.id: (r, before.evidence(r)) for r in before.rules}
        right = {r.id: (r, after.evidence(r)) for r in after.rules}
        return {
            "added": sorted(right.keys() - left.keys()),
            "removed": sorted(left.keys() - right.keys()),
            "changed": sorted(key for key in left.keys() & right.keys() if left[key] != right[key]),
            "dictionary_changed": (before.products, before.groups, before.component_names,
                                   before.dictionary_version, before.identifiers) !=
                                  (after.products, after.groups, after.component_names,
                                   after.dictionary_version, after.identifiers),
        }
