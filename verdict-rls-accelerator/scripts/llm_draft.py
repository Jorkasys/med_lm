"""Ask a local Ollama model to propose a draft rule for a frozen source excerpt."""
import argparse
import json
from pathlib import Path
import sys
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verdict_rls.catalog import read_catalog
from verdict_rls.source_text import normalize_space

FORMAT = {
    "type": "object",
    "required": ["title", "conditions", "action", "quote", "exceptions"],
    "properties": {key: {"type": "string"} for key in ["title", "conditions", "action", "quote", "exceptions"]},
    "additionalProperties": False,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("passage")
    parser.add_argument("--model", required=True)
    parser.add_argument("--catalog", type=Path, default=Path("data/catalog.json"))
    args = parser.parse_args()
    catalog = read_catalog(args.catalog)
    source = next((row for row in catalog.sources if row.id == args.source), None)
    if source is None:
        parser.error("Источник отсутствует в базе")
    passage = next((row for row in source.passages if row.key == args.passage), None)
    if passage is None:
        parser.error("Фрагмент отсутствует в источнике")
    prompt = ("Извлеки один тезис КР. Укажи условия, действие, исключения и дословную цитату. "
              "Используй только текст ниже и явно обозначай пробелы.\n\n" + passage.text)
    body = {"model": args.model, "prompt": prompt, "format": FORMAT, "stream": False,
            "options": {"temperature": 0}}
    request = Request("http://127.0.0.1:11434/api/generate", json.dumps(body).encode("utf-8"),
                      {"Content-Type": "application/json"})
    with urlopen(request, timeout=90) as response:
        draft = json.loads(json.load(response)["response"])
    if not isinstance(draft, dict) or draft.keys() != set(FORMAT["required"]) or any(
        not isinstance(value, str) or not value.strip() for value in draft.values()
    ):
        raise SystemExit("Ответ модели не соответствует схеме черновика")
    quote = normalize_space(draft["quote"])
    if len(quote) < 12 or quote not in normalize_space(passage.text):
        raise SystemExit("Цитата модели отсутствует в сохранённом фрагменте")
    output = {"status": "needs_expert_review", "source": source.id, "passage": passage.key, "draft": draft}
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
