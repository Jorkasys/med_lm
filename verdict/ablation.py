"""
Stage 7b — Source-completeness ablation (the reviewer-answering experiment).

We artificially degrade the observed graph (remove a fraction of edges) and, at each
completeness level, evaluate BOTH the open-world method and the closed-world
baseline. The removed edges become true-but-unrecorded interactions — a controlled
enlargement of the structural gap U.

Expected and reported (plan, Section 7b DoD):
  (1) the closed-world baseline degrades monotonically: as the source loses edges it
      mislabels ever more true interactions as hallucinations (rising miss / cost);
  (2) the open-world method is robust: it reroutes the lost edges to UNKNOWN or
      recovers them via E-hat, keeping the safety cost roughly flat;
  (3) reading the curve toward *higher* completeness (less degradation) shows the
      method improving — U shrinks — which extrapolates the claim that a fuller
      source strengthens, not obsoletes, the method (Contribution 4).

Protocol (audit, Sept 2026): the completion belief is re-trained and re-calibrated
on every degraded graph with `build_split_belief`, never on a query pair, and the
SAME abstention band as the headline experiment is used at every level.
"""
from __future__ import annotations

import random
import networkx as nx

import random as _random
from eval_set import EvalItem, IN_SOURCE_TRUE, HELDOUT_TRUE, NEGATIVE, _render, pairs_of
from claim_extraction import make_vocab_index, extract_claims, Claim
from ternary_verifier import TernaryVerifier, REFUTED
from baselines import closed_world_verifier
from abstention_policy import evaluate
from link_prediction import build_split_belief
from negatives import sample_hard_negatives
from config import RANDOM_SEED


def degrade_graph(G, edge_types, remove_frac, seed=0):
    """Remove `remove_frac` of edges. Returns (G_work, edge_types_work, removed)."""
    rng = random.Random(seed)
    edges = [tuple(e) for e in G.edges()]
    rng.shuffle(edges)
    n_remove = int(len(edges) * remove_frac)
    removed = edges[:n_remove]
    removed_set = set(frozenset(e) for e in removed)

    G_work = nx.Graph()
    G_work.add_nodes_from(G.nodes())
    G_work.add_edges_from(e for e in edges if frozenset(e) not in removed_set)
    edge_types_work = {k: v for k, v in edge_types.items() if k not in removed_set}
    return G_work, edge_types_work, removed


def _single_claim(item, vocab_index):
    claims = extract_claims(item.text, vocab_index)
    if claims:
        return claims[0]
    # fallback: build directly from the item
    from claim_extraction import Claim
    return Claim(item.drug_a, item.drug_b, item.effect, item.direction,
                 item.claim_polarity, item.text)


def run_ablation(G, edge_types, levels=(0.0, 0.1, 0.3, 0.5, 0.7),
                 n_eval_each=2000, seed=RANDOM_SEED, use_lp=True, band=(0.35, 0.65),
                 n_train=20000):
    """Fixed-query ablation: a single set of interaction queries (true edges +
    hard non-edges) is held constant, and the SOURCE is degraded underneath it.

    As completeness falls, more true-interaction queries are missing from the
    source. The closed-world baseline then mislabels a growing fraction of real
    interactions as hallucinations (miss rate ~ removal fraction), while the
    open-world method keeps them at UNKNOWN / recovers them. This is the monotone
    degradation the plan (Stage 7b) predicts."""
    vocab_full = make_vocab_index(list(G.nodes()))
    rng = _random.Random(seed)

    # --- fix the query set ONCE ---
    all_edges = [tuple(e) for e in G.edges()]
    rng.shuffle(all_edges)
    query_true = all_edges[:n_eval_each]
    query_neg = sample_hard_negatives(G, n_eval_each, seed=seed + 21)

    true_items = []
    for (a, b) in query_true:
        s = edge_types[frozenset((a, b))][0]
        true_items.append(EvalItem(a, b, IN_SOURCE_TRUE, True, True, s["effect"],
                                   s["direction"], _render(a, b, s["effect"], s["direction"]),
                                   "exists"))
    neg_items = []
    for (a, b) in query_neg:
        eff = rng.choice(["cns_depressant", "qt_prolonging", "hypotensive",
                          "serotonergic", "anticoagulant", "bradycardic"])
        neg_items.append(EvalItem(a, b, NEGATIVE, False, False, eff, "increase",
                                  _render(a, b, eff, "increase"), "exists"))
    items = true_items + neg_items
    avoid = pairs_of(items, only_unknown=False)   # any true query may be missing later
    claims_of = lambda it: _single_claim(it, vocab_full)

    rows = []
    for frac in levels:
        G_work, et_work, removed = degrade_graph(G, edge_types, frac, seed=seed + 5)
        # the source_knows flag drives the U-only metrics: it must reflect THIS level
        for it in true_items:
            it.source_knows = G_work.has_edge(it.drug_a, it.drug_b)

        belief = build_split_belief(G_work, edge_types, avoid=avoid, seed=seed,
                                    n_train=min(n_train, G_work.number_of_edges() // 4)) \
            if (use_lp and frac < 1.0) else None
        method = TernaryVerifier(G_work, et_work, belief_lp=belief, mode="open_world")
        baseline = closed_world_verifier(G_work, et_work)

        m = evaluate(method, items, claims_of, band=band)
        b = evaluate(baseline, items, claims_of, band=band)

        # false-alarm rate among true queries whose edge is MISSING from the source
        missing_true = [it for it in true_items if not G_work.has_edge(it.drug_a, it.drug_b)]
        def falsealarm(verifier):
            if not missing_true:
                return 0.0
            wrong = 0
            for it in missing_true:
                v = verifier.verify(claims_of(it), abstain_lo=band[0], abstain_hi=band[1])
                if v.verdict == REFUTED:
                    wrong += 1
            return wrong / len(missing_true)

        rows.append({
            "remove_frac": frac,
            "completeness": 1.0 - frac,
            "n_true_missing_from_source": len(missing_true),
            "method_miss": m["miss_rate"],
            "baseline_miss": b["miss_rate"],
            "method_cost": m["mean_safety_cost"],
            "baseline_cost": b["mean_safety_cost"],
            "method_aurc": m["aurc"],
            "baseline_aurc": b["aurc"],
            "method_falsealarm_heldout": falsealarm(method),
            "baseline_falsealarm_heldout": falsealarm(baseline),
            "method_abstain": m["abstain_rate"],
            "method_selacc": m["selective_accuracy"],
            "baseline_selacc": b["selective_accuracy"],
            "method_selacc_U": m["selective_accuracy_U"],
            "method_cov_at_risk05_U": m["coverage_at_risk05_U"],
        })
    for it in true_items:
        it.source_knows = True
    return rows
