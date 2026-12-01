"""Measure local end-to-end HTTP latency on the synthetic demo."""
import argparse
import json
from pathlib import Path
import platform
from time import perf_counter
from urllib.request import Request, urlopen

from evaluate import case_latency

DEFAULT_DEMO = Path(__file__).resolve().parents[1] / "examples" / "patient.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--runs", type=int, default=100)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("Число запросов должно быть положительным")
    request = Request(args.url.rstrip("/") + "/api/v1/analyses", DEFAULT_DEMO.read_bytes(),
                      {"Content-Type": "application/json"})
    samples = []
    first = None
    for index in range(args.runs + 1):
        start = perf_counter()
        with urlopen(request, timeout=10) as response:
            payload = json.load(response)
        elapsed = (perf_counter() - start) * 1000
        if index == 0:
            first = payload
        elif payload != first:
            raise RuntimeError("Результат изменился при повторении одного запроса")
        else:
            samples.append(elapsed)
    print(json.dumps({"platform": platform.platform(), "source": "synthetic_demo_http",
                      "catalog": first["catalog_version"], **case_latency(samples)}, indent=2))


if __name__ == "__main__":
    main()
