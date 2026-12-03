import argparse
import json
from pathlib import Path
import sys

from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from verdict_rls.mis_gateway import GatewayMapping, map_export


def main():
    parser = argparse.ArgumentParser(description="Собрать запрос ВЕРДИКТа из структурированной выгрузки МИС.")
    parser.add_argument("export", type=Path)
    parser.add_argument("mapping", type=Path)
    parser.add_argument("--out", type=Path, help="Сохранить новый файл запроса.")
    args = parser.parse_args()
    try:
        mapping = GatewayMapping.model_validate_json(args.mapping.read_bytes())
        payload = map_export(json.loads(args.export.read_bytes()), mapping)
        result = payload.model_dump_json(indent=2, exclude_none=True) + "\n"
        if args.out:
            with args.out.open("x", encoding="utf-8") as file:
                file.write(result)
        else:
            sys.stdout.write(result)
    except ValidationError as exc:
        for error in exc.errors():
            path = ".".join(str(item) for item in error["loc"])
            print(f"{path}: {error['type']}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
