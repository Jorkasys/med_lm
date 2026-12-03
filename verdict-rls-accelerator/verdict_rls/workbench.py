
"""Build and check draft rules from revision-pinned reference documents."""
from collections import defaultdict
from datetime import date
from hashlib import sha256
from itertools import combinations
import json
import re
from typing import Literal
from urllib.request import Request, urlopen

from pydantic import Field

from .catalog import Catalog, Passage, Product, Rule, Source, canonical
from .engine import analyze
from .models import Input, Key, PatientCase
from .source_text import html_text, normalize_space


class Selection(Input):
    section: Key
    locator: str = Field(min_length=1, max_length=250)
    quote: str = Field(min_length=12, max_length=3000)
    uur: str | None = None
    udd: int | None = Field(default=None, ge=1, le=5)


class Trial(Input):
    name: str
    kind: Literal["applies", "outside", "exception", "missing", "boundary"]
    patient: PatientCase
    state: Literal["applicable", "not_applicable", "insufficient_data"]
    finding: str | None = None


class Draft(Input):
    revision: Key
    catalog_version: Key | None = None
    source_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    fragments: list[Selection] = Field(min_length=1, max_length=20)
    rule: dict
    products: list[Product] = Field(default_factory=list, max_length=50)
    groups: dict[Key, list[Key]] = Field(default_factory=dict)
    trials: list[Trial] = Field(default_factory=list, max_length=50)


class Review(Input):
    draft_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    reviewer: str = Field(min_length=3, max_length=160)
    role: Literal["physician", "clinical_pharmacologist"]
    reviewed_on: date
    decision: Literal["approved"]


def source_parts(reference, revision):
    data = reference.document(revision)
    if data is None:
        raise ValueError("Исходный JSON этой редакции отсутствует в офлайн-справочнике")
    digest, raw, status = data
    document = json.loads(raw)
    sections = {}
    for section in document["obj"]["sections"]:
        if section.get("id") and section.get("content"):
            sections[section["id"]] = {
                "id": section["id"], "title": section["title"], "text": html_text(section["content"])
            }
    return digest, document, sections, status


def source_info(reference, revision, section=None):
    digest, document, sections, status = source_parts(reference, revision)
    if section and section not in sections:
        raise ValueError("Раздел отсутствует в этой редакции")
    return {"revision": revision, "title": document["name"], "sha256": digest, "archived": status == 4,
            "sections": [{key: value for key, value in item.items() if key != "text" or section == item["id"]}
                         for item in sections.values()]}


def source_codes(document):
    raw = [(item.get("MkbCode") or item.get("code") or "") for item in document.get("mkbs") or []
           if isinstance(item, dict)]
    if not raw:
        raw = re.findall(r"[A-Z]\d{2}(?:\.[0-9A-Z]{1,4})?", str(document.get("mkb") or ""), re.I)
    return sorted({code.upper() for code in raw if re.fullmatch(r"[A-Z]\d{2}(?:\.[0-9A-Z]{1,4})?", code, re.I)})


def build_draft(reference, active, draft, version=None):
    if not re.fullmatch(r"\d+_\d+", draft.revision):
        raise ValueError("Укажите ID редакции Рубрикатора")
    digest, document, sections, status = source_parts(reference, draft.revision)
    if digest != draft.source_sha256:
        raise ValueError("Контрольная сумма редакции изменилась. Выберите фрагменты заново")
    previous = next((source for source in active.sources if source.id == draft.revision), None)
    if previous and previous.upstream_sha256 != digest:
        raise ValueError("Эта редакция отличается от снимка действующего каталога")
    passages = {p.key: p for p in previous.passages} if previous else {}
    citations = []
    for selection in draft.fragments:
        section = sections.get(selection.section)
        quote = normalize_space(selection.quote)
        if section is None or quote not in section["text"]:
            raise ValueError(f"Цитата не найдена в разделе {selection.section}")
        key = "draft." + sha256((digest + selection.section + selection.locator + quote).encode()).hexdigest()[:24]
        index = section["text"].index(quote)
        passages[key] = Passage(key=key, section=section["title"], locator=selection.locator,
                                text=section["text"][max(0, index-100):index+len(quote)+100])
        citations.append({"passage": key, "quote": quote, "uur": selection.uur, "udd": selection.udd})
    source = Source(id=draft.revision, edition=previous.edition if previous else draft.revision,
                    title=document["name"], url=f"https://cr.minzdrav.gov.ru/view-cr/{draft.revision}",
                    upstream_sha256=digest, diagnoses=previous.diagnoses if previous else source_codes(document),
                    passages=list(passages.values()))
    rule = Rule.model_validate(draft.rule | {"source": source.id, "citations": citations})
    sources = [entry for entry in active.sources if entry.id != source.id] + [source]
    rules = [entry for entry in active.rules if entry.id != rule.id] + [rule]
    if draft.groups.keys() & active.groups.keys():
        raise ValueError("Черновик может добавить новые группы, существующие меняются отдельным выпуском словаря")
    candidate = Catalog.model_validate(active.model_dump(mode="json") | {
        "version": version or "draft", "clinical_review": "prototype",
        "rules": [item.model_dump(mode="json") for item in rules],
        "groups": active.groups | draft.groups,
        "products": [item.model_dump(mode="json") for item in [*active.products, *draft.products]],
        "dictionary_version": (active.dictionary_version if not draft.products and not draft.groups else
                               "draft-" + sha256(json.dumps(draft.model_dump(mode="json"), ensure_ascii=False,
                                                           sort_keys=True).encode()).hexdigest()[:20]),
        "sources": [item.model_dump(mode="json") for item in sources],
    })
    return candidate, rule, status == 4


def digest_for(draft, base, candidate):
    pinned = (canonical(base) + "\n" + canonical(candidate.model_copy(update={"version": "draft"})) + "\n" +
              json.dumps(draft.model_dump(mode="json"), ensure_ascii=False, sort_keys=True))
    return sha256(pinned.encode()).hexdigest()


def preview(reference, active, draft, version=None):
    candidate, rule, archived = build_draft(reference, active, draft, version)
    fingerprint = digest_for(draft, active, candidate)
    runs = []
    verified_overrides = set()
    for trial in draft.trials:
        report = analyze(trial.patient, candidate, fingerprint)
        check = next((item for item in report.checks if item.rule_id == rule.id), None)
        findings = [item for name in ("gaps", "lifestyle", "conflicts", "missing_data", "applicable_recommendations")
                    for item in getattr(report, name)] + [item for med in report.medications for item in med.findings]
        codes = sorted({item.code for item in findings if rule.id in item.rule_ids})
        missing = check.missing_fields if check else []
        if trial.kind == "exception" and check and check.state == trial.state == "applicable":
            verified_overrides.update(other.rule_id for other in report.checks
                                      if other.facts.get("superseded_by") == rule.id)
        runs.append({"name": trial.name, "kind": trial.kind, "state": check.state if check else None,
                     "findings": codes, "facts": check.facts if check else {}, "missing_fields": missing,
                     "passed": bool(check and check.state == trial.state and
                                    (trial.finding is None or trial.finding in codes))})
    required = {"applies", "outside", "missing"}
    if rule.unless:
        required.add("exception")
    if rule.regimen:
        required.add("boundary")
    expected = {"applies": "applicable", "outside": "not_applicable", "exception": "not_applicable",
                "missing": "insufficient_data"}
    accounted = {trial.kind for trial, run in zip(draft.trials, runs)
                 if run["passed"] and expected.get(trial.kind, trial.state) == trial.state
                 and (trial.kind != "boundary" or trial.finding is not None)}
    if "exception" in required and rule.unless and "exception" in accounted:
        without = rule.model_copy(update={"unless": None})
        alternate = candidate.model_copy(update={"rules": [without if entry.id == rule.id else entry
                                                          for entry in candidate.rules]})
        matching = [trial for trial, run in zip(draft.trials, runs) if trial.kind == "exception" and run["passed"]]
        if not any(any(check.rule_id == rule.id and check.state == "applicable"
                       for check in analyze(trial.patient, alternate, fingerprint).checks) for trial in matching):
            accounted.remove("exception")
    missing_kinds = required - accounted
    if set(rule.supersedes) - verified_overrides:
        missing_kinds.add("supersedes")
    outcome = {"draft_sha256": fingerprint, "rule": rule, "evidence": candidate.evidence(rule), "archived": archived,
               "trials": runs, "missing_trial_kinds": sorted(missing_kinds),
               "ready_for_review": bool(not archived and not missing_kinds and all(run["passed"] for run in runs))}
    return outcome, candidate


def compare_revision(reference, draft, new_revision):
    _, _, old_sections, _ = source_parts(reference, draft.revision)
    digest, doc, sections, status = source_parts(reference, new_revision)
    compared = []
    for selection in draft.fragments:
        quote = normalize_space(selection.quote)
        original = old_sections.get(selection.section, {}).get("text", "")
        current = sections.get(selection.section, {}).get("text", "")
        offset = original.find(quote)
        context = original[max(0, offset-100):offset+len(quote)+100] if offset >= 0 else ""
        if context and context in current:
            state = "same_context"
        elif any(quote in item["text"] for item in sections.values()):
            state = "needs_context_review"
        else:
            state = "changed_or_missing"
        compared.append({"locator": selection.locator, "section": selection.section, "state": state})
    return {"revision": new_revision, "title": doc["name"], "sha256": digest, "archived": status == 4,
            "fragments": compared}


def graph_candidates(base, bundle):
    if bundle is None:
        return []
    groups = bundle.validate_catalog(base)
    adjacent = defaultdict(set)
    for edge in bundle.interactions:
        left, right = (groups.get(token, [token]) for token in edge.pair)
        for a in left:
            for b in right:
                if a != b:
                    adjacent[a].add(b)
                    adjacent[b].add(a)
    out = []
    for left, right in combinations(sorted(adjacent), 2):
        mutual = sorted(adjacent[left] & adjacent[right])
        if right not in adjacent[left] and mutual:
            out.append({"ingredients": [left, right], "shared_neighbours": mutual,
                        "shared_count": len(mutual), "method": "common_neighbors"})
    return sorted(out, key=lambda row: (-row["shared_count"], row["ingredients"]))[:50]


class ModelDraftRequest(Input):
    revision: Key
    source_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    fragment: Selection
    model: str = Field(min_length=1, max_length=100)


def model_draft(reference, request):
    digest, _, sections, _ = source_parts(reference, request.revision)
    section = sections.get(request.fragment.section)
    excerpt = normalize_space(request.fragment.quote)
    if digest != request.source_sha256 or not section or excerpt not in section["text"]:
        raise ValueError("Текст не совпадает с указанной редакцией")
    keys = ["title", "conditions", "action", "quote", "exceptions"]
    contract = {"type": "object", "required": keys,
                "properties": {key: {"type": "string"} for key in keys}, "additionalProperties": False}
    start = section["text"].index(excerpt)
    fragment = section["text"][max(0, start-250):start+len(excerpt)+500]
    payload = {"model": request.model, "format": contract, "stream": False, "options": {"temperature": 0},
               "prompt": "Извлеки проверяемый тезис из следующего фрагмента клинических рекомендаций. "
                         "Верни условия, действие, исключения и дословную цитату. Если данных нет, отметь это.\n\n"
                         + fragment}
    with urlopen(Request("http://127.0.0.1:11434/api/generate", json.dumps(payload).encode(),
                        {"Content-Type": "application/json"}), timeout=70) as response:
        result = json.loads(json.load(response)["response"])
    if (not isinstance(result, dict) or set(result) != set(keys) or
            any(not isinstance(value, str) or not value.strip() for value in result.values())):
        raise ValueError("Ответ локальной модели не соответствует формату черновика")
    quote = normalize_space(result["quote"])
    if len(quote) < 12 or quote not in fragment:
        raise ValueError("Предложенная моделью цитата отсутствует в источнике")
    return {"draft": result, "revision": request.revision, "section": request.fragment.section}
