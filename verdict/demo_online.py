"""
Hands-on demo of the supervised online pipeline ("LLM under supervision").

    python demo_online.py                      # canned demo (faithful + hallucinated)
    python demo_online.py --template Aspirin Warfarin  # verify without a model server
    python demo_online.py --real Aspirin Warfarin   # force the fine-tuned Qwen backend

Without drug names, the demo uses scripted answers. For a named pair it selects
a backend automatically unless --template or --real is supplied.
"""
from __future__ import annotations

import argparse
import pickle

from graph_build import load
from config import CACHE_DIR
from link_prediction import load_bundle, build_calibrated_belief
from negatives import sample_hard_negatives
from online import (SupervisedAssistant, ScriptedBackend, FactTemplateBackend,
                    TransformersBackend, auto_backend)


def operating_band(default=(0.30, 0.70)):
    """The abstention band selected by the pipeline for the 5% risk budget on
    non-trivial claims (artifacts/tables/calibration.json), else a default."""
    import json
    from config import TABLE_DIR
    try:
        with open(TABLE_DIR / "calibration.json", encoding="utf-8") as f:
            lo, hi = json.load(f)["operating_band"]
        return (float(lo), float(hi))
    except Exception:
        return default


def build_assistant(backend):
    """The deployable assistant: the full observed graph is the working source, so
    the cached full-graph scorer is legitimate here (no held-out edges exist).
    The heuristic E- class is NOT used: the audit showed it disagrees with the
    data (see artifacts/tables/epistemic_negatives_check.json)."""
    G, edge_types, stats, degrees, dominant = load()
    with open(CACHE_DIR / "node_effect_profiles.pkl", "rb") as f:
        node_profiles = pickle.load(f)
    bundle, _ = load_bundle()
    belief = build_calibrated_belief(G, node_profiles, dominant, bundle, seed=1)
    asst = SupervisedAssistant(G, edge_types, belief_lp=belief,
                               backend=backend, band=operating_band())
    return G, edge_types, asst


def _print(sa, asst):
    print(f"\nBackend: {sa.backend}")
    print(f"Drugs identified: {sa.drugs}")
    print("Deterministic facts from the graph:")
    for f in sa.facts:
        print("   -", f)
    print("\nRaw model answer:\n  ", sa.raw_answer)
    print("\nVerification map:")
    print("  ", sa.annotated_answer.replace("\n", "\n   "))
    print(f"\nSafety flag: {sa.safety_flag}")
    print("Response served to the user:\n")
    print(asst.safe_response(sa))


def canned_demo(asst, edge_types, G):
    def one_word(p):
        a, b = tuple(p); return " " not in a and " " not in b
    real = next(tuple(k) for k in edge_types if one_word(k))
    fake = next((a, b) for a, b in sample_hard_negatives(G, 8, seed=5)
                if " " not in a and " " not in b)

    print("=" * 70); print("DEMO 1 — faithful answer about a REAL interaction")
    asst.backend = ScriptedBackend(
        f"Yes, {real[0]} interacts with {real[1]}; use caution when combining them.")
    _print(asst.answer("can I combine them?", drugs=list(real)), asst)

    print("\n" + "=" * 70); print("DEMO 2 — scripted claim about a pair without a recorded interaction")
    asst.backend = ScriptedBackend(
        f"{fake[0]} strongly interacts with {fake[1]} and can cause severe bleeding.")
    _print(asst.answer("is this dangerous?", drugs=list(fake)), asst)


def main():
    parser = argparse.ArgumentParser(description="Verify drug-interaction claims against the cached graph.")
    parser.add_argument("drugs", nargs="*", metavar="DRUG",
                        help="two drug names, or none for the scripted examples")
    backends = parser.add_mutually_exclusive_group()
    backends.add_argument("--template", action="store_true",
                          help="use the deterministic template for a named pair")
    backends.add_argument("--real", action="store_true",
                          help="use the local Qwen2.5 + LoRA backend for a named pair")
    args = parser.parse_args()
    if len(args.drugs) not in (0, 2):
        parser.error("provide two drug names, or omit both to run the scripted examples")

    if not args.drugs:
        backend = ScriptedBackend()
    elif args.real:
        backend = TransformersBackend()
    elif args.template:
        backend = FactTemplateBackend()
    else:
        backend = auto_backend()

    G, edge_types, asst = build_assistant(backend)

    if args.drugs:
        resolved = []
        for name in args.drugs:
            node, how = asst.resolve(name)
            if node is None:
                print(f"[!] '{name}' не найден среди {G.number_of_nodes()} веществ графа. "
                      f"Попробуйте международное непатентованное наименование.")
                return
            if node.lower() != name.lower():
                print(f"[i] '{name}' -> '{node}' (сопоставление: {how})")
            resolved.append(node)
        a, b = resolved
        sa = asst.answer(f"Is there an interaction between {a} and {b}?", drugs=[a, b])
        _print(sa, asst)
    else:
        canned_demo(asst, edge_types, G)


if __name__ == "__main__":
    main()
