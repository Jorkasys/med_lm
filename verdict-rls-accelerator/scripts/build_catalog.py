"""Build the offline catalogue from pinned official Rubricator revisions."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verdict_rls.reference import Reference
from verdict_rls.source_text import html_text, normalize_space


def json_text(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def load_source(cache, revision, fetch, reference=None):
    path = cache / f"{revision}.json"
    if fetch:
        url = f"https://apicr.minzdrav.gov.ru/api.ashx?op=GetClinrec2&id={revision}"
        with urlopen(url, timeout=60) as response:
            raw = response.read()
        if json.loads(raw)["id"] != revision:
            raise ValueError(f"Ответ Рубрикатора не соответствует редакции {revision}")
        cache.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    if reference is not None:
        stored = reference.document(revision)
        if stored is None or stored[2] == 4:
            raise ValueError(f"Действующая редакция {revision} отсутствует в офлайн-справочнике")
        raw = stored[1]
    else:
        raw = path.read_bytes()
    source = json.loads(raw)
    if source["id"] != revision or not source["NPC_approved"]:
        raise ValueError(f"Редакция {revision} не прошла проверку")
    return source, sha256(raw).hexdigest()


def build(spec, cache, fetch, reference=None):
    definitions = spec.pop("passages")
    documents = {}
    sections = {}
    outputs = {}
    for entry in spec["sources"]:
        revision = entry["id"]
        upstream, digest = load_source(cache, revision, fetch, reference)
        sections[revision] = {section["id"]: html_text(section["content"] or "")
                              for section in upstream["obj"]["sections"]}
        entry.update(title=upstream["name"].strip(), upstream_sha256=digest, passages=[],
                     url=f"https://cr.minzdrav.gov.ru/view-cr/{revision}")
        documents[revision] = entry
    for rule in spec["rules"]:
        citations = []
        revision = rule["source"]
        for key in rule["citations"]:
            item = definitions[key]
            block = sections[revision][item["upstream_section"]]
            if "quote" in item:
                exact = normalize_space(item["quote"])
                start = block.find(exact)
                end = start + len(exact)
            else:
                start = block.find(item["start"])
                end = block.find(item["stop"], start + 1)
            if start < 0 or end < 0 or end - start > 1000:
                raise ValueError(f"Фрагмент {key} не найден или неоднозначен [{start}:{end}]")
            quote = block[start:end].strip()
            citation = {"passage": key, "quote": quote, "uur": item.get("uur"), "udd": item.get("udd")}
            citations.append(citation)
            if (revision, key) not in outputs:
                pass_ref = dict(key=key, section=item["section"], locator=item["locator"],
                                text=block[max(0, start - 60):end + 60].strip())
                documents[revision]["passages"].append(pass_ref)
                outputs[revision, key] = pass_ref
        rule["citations"] = citations
    return spec


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path, default=Path("data/catalog_spec.json"))
    parser.add_argument("--cache", type=Path, default=Path(".verdict/upstream"))
    parser.add_argument("--output", type=Path, default=Path("data/catalog.json"))
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--reference-db", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.fetch and args.reference_db:
        parser.error("Выберите либо офлайн-справочник, либо загрузку")
    reference = Reference(args.reference_db) if args.reference_db else None
    rendered = json_text(build(json.loads(args.spec.read_text(encoding="utf-8")), args.cache, args.fetch, reference))
    if args.check:
        if args.output.read_text(encoding="utf-8") != rendered:
            raise SystemExit("Каталог расходится с закреплёнными исходниками")
    else:
        args.output.write_text(rendered, encoding="utf-8")


if __name__ == "__main__":
    main()
