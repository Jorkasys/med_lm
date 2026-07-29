"""
Stage 0 — Build the typed interaction graph G = (V, E, tau, delta) and compute
the structural statistics that ground the incompleteness argument (Section 1.3).

The graph is stored as:
    - an undirected networkx.Graph `G` for structural analysis (link prediction,
      neighbourhoods). Interaction *existence* is symmetric.
    - a per-edge attribute dict carrying the *directed* semantics extracted in
      Stage 1: subject -> object, effect (tau), direction (delta). An unordered
      pair may carry several typed statements; we keep the multiset.

Everything is cached to `artifacts/cache` so downstream stages and the report
notebook load in seconds.
"""
from __future__ import annotations

import math
import pickle
from collections import Counter, defaultdict

import networkx as nx
import pandas as pd

from config import INTERACTIONS_CSV, MEDICINE_CSV, CACHE_DIR
from effect_types import extract


# ---------------------------------------------------------------------------
def _canon(name: str) -> str:
    return str(name).strip()


def build_graph(interactions_csv=INTERACTIONS_CSV):
    """Return (G, edge_types) where G is an undirected networkx graph over drug
    nodes and edge_types maps frozenset({a,b}) -> list of typed statements."""
    df = pd.read_csv(interactions_csv)
    G = nx.Graph()
    edge_types: dict[frozenset, list] = defaultdict(list)

    for d1, d2, desc in zip(df["Drug 1"], df["Drug 2"], df["Interaction Description"]):
        a, b = _canon(d1), _canon(d2)
        if not a or not b or a == b:
            continue
        G.add_edge(a, b)
        e = extract(desc)
        key = frozenset((a, b))
        if e is not None:
            edge_types[key].append({
                "subject": e.subject, "object": e.object,
                "effect": e.effect, "category": e.category,
                "direction": e.direction, "template": e.template,
            })
        else:
            edge_types[key].append({"subject": a, "object": b, "effect": None,
                                    "category": None, "direction": None,
                                    "template": "unparsed"})
    return G, dict(edge_types)


def profiles_from_graph(G, edge_types):
    """Effect-type profiles computed ONLY from the edges present in `G`.

    Why this exists (leakage fix): the cached `node_effect_profiles.pkl` is derived
    from the FULL graph. Using it to build typed features in a held-out-edge
    experiment leaks information about the held-out edges into the features (the
    removed edge still contributes to its endpoints' effect profiles). For any
    experiment with held-out edges, profiles must be recomputed from the reduced
    graph. Returns (profiles, dominant)."""
    node_pd_effects = defaultdict(Counter)
    for u, v in G.edges():
        for s in edge_types.get(frozenset((u, v)), []):
            if s["category"] == "pharmacodynamic" and s["effect"]:
                node_pd_effects[u][s["effect"]] += 1
                node_pd_effects[v][s["effect"]] += 1
    profiles = {n: dict(node_pd_effects.get(n, {})) for n in G.nodes()}
    dominant = {}
    for n in G.nodes():
        c = node_pd_effects.get(n)
        dominant[n] = c.most_common(1)[0][0] if c else None
    return profiles, dominant


def dominant_effect_per_node(G, edge_types):
    """For each node, the most frequent pharmacodynamic effect it participates in.
    Used as a type feature in link prediction and for interpretability."""
    node_pd_effects = defaultdict(Counter)
    for key, stmts in edge_types.items():
        a, b = tuple(key)
        for s in stmts:
            if s["category"] == "pharmacodynamic" and s["effect"]:
                node_pd_effects[a][s["effect"]] += 1
                node_pd_effects[b][s["effect"]] += 1
    dominant = {}
    for n in G.nodes():
        c = node_pd_effects.get(n)
        dominant[n] = c.most_common(1)[0][0] if c else None
    return dominant, {n: dict(c) for n, c in node_pd_effects.items()}


def compute_stats(G, edge_types, medicine_csv=MEDICINE_CSV):
    """All the numbers behind Section 1.3 (incompleteness) and 3.1 (graph model)."""
    V = G.number_of_nodes()
    E_unique = G.number_of_edges()          # unique unordered interacting pairs
    E_rows = sum(len(v) for v in edge_types.values())  # typed statements (raw rows)
    pairs = V * (V - 1) // 2
    density = E_unique / pairs
    mean_deg = 2 * E_unique / V

    degrees = [d for _, d in G.degree()]
    degrees_sorted = sorted(degrees)

    # combinatorial explosion of higher-order polypharmacy
    triples = math.comb(V, 3)
    quintuples = math.comb(V, 5)

    # category / effect distribution across statements
    cat_counter = Counter()
    eff_counter = Counter()
    dir_counter = Counter()
    for stmts in edge_types.values():
        for s in stmts:
            cat_counter[s["category"]] += 1
            eff_counter[s["effect"]] += 1
            dir_counter[s["direction"]] += 1

    # coverage of the medicine reference (Argument 4: sample as illustration)
    med_coverage = None
    try:
        med_df = pd.read_csv(medicine_csv)
        import re
        dosage = re.compile(r"\s*\([^)]*?(?:mg|ml|mcg|g|iu|%|units?|mmol|mEq)[^)]*?\)", re.I)
        subs = set()
        for comp in med_df["Composition"].dropna().astype(str):
            txt = dosage.sub("", comp)
            for part in txt.split("+"):
                p = re.sub(r"\s+", " ", part).strip()
                if p:
                    subs.add(p.lower())
        graph_nodes_lower = {n.lower() for n in G.nodes()}
        in_graph = sum(1 for s in subs if s in graph_nodes_lower)
        med_coverage = {
            "unique_substances_in_reference": len(subs),
            "substances_with_graph_node": in_graph,
            "substances_without_node": len(subs) - in_graph,
            "fraction_without_node": (len(subs) - in_graph) / max(len(subs), 1),
        }
    except Exception as exc:  # pragma: no cover
        med_coverage = {"error": str(exc)}

    stats = {
        "V": V,
        "E_unique_pairs": E_unique,
        "E_typed_statements": E_rows,
        "possible_pairs": pairs,
        "density": density,
        "covered_pct": 100 * density,
        "uncovered_pairs": pairs - E_unique,
        "uncovered_pct": 100 * (pairs - E_unique) / pairs,
        "mean_degree": mean_deg,
        "median_degree": degrees_sorted[len(degrees_sorted) // 2],
        "max_degree": max(degrees),
        "min_degree": min(degrees),
        "triples_possible": triples,
        "quintuples_possible": quintuples,
        "category_distribution": dict(cat_counter),
        "direction_distribution": dict(dir_counter),
        "top_effects": dict(eff_counter.most_common(30)),
        "n_distinct_effects": len([e for e in eff_counter if e]),
        "medicine_reference_coverage": med_coverage,
    }
    return stats, degrees


def save(G, edge_types, stats, degrees, dominant):
    with open(CACHE_DIR / "graph.pkl", "wb") as f:
        pickle.dump(G, f)
    with open(CACHE_DIR / "edge_types.pkl", "wb") as f:
        pickle.dump(edge_types, f)
    with open(CACHE_DIR / "graph_stats.pkl", "wb") as f:
        pickle.dump({"stats": stats, "degrees": degrees, "dominant": dominant}, f)


def load():
    with open(CACHE_DIR / "graph.pkl", "rb") as f:
        G = pickle.load(f)
    with open(CACHE_DIR / "edge_types.pkl", "rb") as f:
        edge_types = pickle.load(f)
    with open(CACHE_DIR / "graph_stats.pkl", "rb") as f:
        extra = pickle.load(f)
    return G, edge_types, extra["stats"], extra["degrees"], extra["dominant"]


def build_and_cache():
    print("Building typed interaction graph ...")
    G, edge_types = build_graph()
    print(f"  |V|={G.number_of_nodes()}  |E|={G.number_of_edges()}")
    dominant, node_effect_profiles = dominant_effect_per_node(G, edge_types)
    stats, degrees = compute_stats(G, edge_types)
    save(G, edge_types, stats, degrees, dominant)
    with open(CACHE_DIR / "node_effect_profiles.pkl", "wb") as f:
        pickle.dump(node_effect_profiles, f)
    print("  cached to", CACHE_DIR)
    return G, edge_types, stats, degrees, dominant


if __name__ == "__main__":
    import json
    G, edge_types, stats, degrees, dominant = build_and_cache()
    printable = {k: v for k, v in stats.items()
                 if k not in ("top_effects", "category_distribution")}
    print(json.dumps(printable, indent=2, default=str))
    print("\nCategory distribution:", stats["category_distribution"])
    print("\nTop effects:")
    for e, c in list(stats["top_effects"].items())[:15]:
        print(f"  {c:7d}  {e}")
