import argparse
import json
import os
from pathlib import Path
import sys
from urllib.error import URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from verdict_rls.mis_gateway import GatewayMapping, map_export

EXAMPLES = ROOT / "examples"
DEMO = EXAMPLES / "integrations"


def read(location, name):
    return json.loads((location / name).read_bytes())


def request(base, path, body=None):
    raw = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    headers = {"Accept": "application/json"}
    if raw is not None:
        headers["Content-Type"] = "application/json"
    key = os.getenv("VERDICT_MIS_KEY")
    if key:
        headers["X-Verdict-MIS-Key"] = key
    with urlopen(Request(base + path, data=raw, headers=headers), timeout=10) as result:
        return json.load(result)


def main():
    parser = argparse.ArgumentParser(description="Сквозной показ обмена с МИС на синтетических данных.")
    parser.add_argument("--url", default="http://127.0.0.1:8000", help="Адрес тестового ВЕРДИКТа.")
    args = parser.parse_args()
    base = args.url.rstrip("/")
    prefix = "/api/v1/integrations"
    try:
        discovery = request(base, f"{prefix}/profiles")
        if discovery["fhir_mapping_version"] != "fhir-demo.1":
            print("Для этого примера запустите сервер с VERDICT_FHIR_MAP=examples/integrations/fhir-mapping.json.",
                  file=sys.stderr)
            return 2
        expected = request(base, "/api/v1/analyses/extended", read(EXAMPLES, "patient.json"))
        for profile in ("onec", "fhir-r4"):
            result = request(base, f"{prefix}/{profile}/analyses", read(DEMO, f"{profile}.json"))
            if result["report"] != expected:
                print(f"{profile}: отчёт отличается от исходного запроса.", file=sys.stderr)
                return 1
            findings = len(result["report"]["analysis"]["checks"])
            print(f"{profile}: HTTP 200 | {findings} проверок | отчёт и цитаты совпали")

        source = read(DEMO, "partner-export.json")
        mapping = GatewayMapping.model_validate(read(DEMO, "partner-fields.json"))
        mapped = map_export(source, mapping)
        result = request(base, f"{prefix}/json/analyses", mapped.model_dump(mode="json"))
        if result["report"] != expected:
            print("json: отчёт отличается от исходного запроса.", file=sys.stderr)
            return 1
        print("json: HTTP 200 | настраиваемый шлюз | отчёт и цитаты совпали")

        sample = read(EXAMPLES, "dmt.json")
        dmt = request(base, f"{prefix}/rls-dmt/analyses", sample)
        original = request(base, "/api/v1/rls-dmt/analyses", sample)
        if (dmt["report"]["analysis"] != original["analysis"]
                or [notice["message"] for notice in dmt["warnings"]] != original["warnings"]):
            print("rls-dmt: результат публичного примера изменился.", file=sys.stderr)
            return 1
        print(f"rls-dmt: HTTP 200 | публичный пример РЛС | предупреждений: {len(dmt['warnings'])}")
    except (URLError, OSError, ValueError, KeyError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
