"""
Invariant tests for the VERDICT package.

    python tests.py

These are not unit tests for their own sake — each one guards a property that, if
it silently broke, would invalidate a reported result. They are cheap (no model
training) and run against the cached graph.
"""
from __future__ import annotations

import math
import sys

import numpy as np

_FAILS = []
_PASSES = 0


def check(name, cond, detail=""):
    global _PASSES
    if cond:
        _PASSES += 1
        print(f"  PASS  {name}")
    else:
        _FAILS.append(name)
        print(f"  FAIL  {name}  {detail}")


# --------------------------------------------------------------------------- #
def test_effect_extraction():
    print("\n[effect_types] parsing invariants")
    from effect_types import extract
    e = extract("Aspirin may increase the anticoagulant activities of Warfarin.")
    check("PD template: subject/object/effect/direction",
          e and e.subject == "Aspirin" and e.object == "Warfarin"
          and e.effect == "anticoagulant" and e.direction == "increase"
          and e.category == "pharmacodynamic", str(e))

    # PK template inverts the roles: the *victim* is named first in the sentence
    e = extract("The metabolism of Simvastatin can be decreased when combined with Clarithromycin.")
    check("PK template: perpetrator is the 'combined with' drug",
          e and e.subject == "Clarithromycin" and e.object == "Simvastatin"
          and e.direction == "decrease", str(e))

    e = extract("The risk or severity of adverse effects can be increased when "
                "Tramadol is combined with Sertraline.")
    check("risk template -> adverse_effect_risk",
          e and e.effect == "adverse_effect_risk" and e.category == "adverse_risk", str(e))

    check("unparseable input returns None", extract("Hello world.") is None)
    check("empty input returns None", extract("") is None)

    # direction vocabulary must normalise to exactly two values
    from effect_types import _norm_dir
    check("direction normalisation", _norm_dir("reduced") == "decrease"
          and _norm_dir("elevated") == "increase")


def test_skeleton_properties():
    print("\n[ru_linking] transliteration skeleton invariants")
    from ru_linking import skeleton, en_to_ru, add_ocr_noise, morph_variants
    pairs = [("Warfarin", "Варфарин"), ("Metformin", "Метформин"),
             ("Cefalexin", "Цефалексин"), ("Heparin", "Гепарин"),
             ("Azithromycin", "Азитромицин"), ("Diclofenac", "Диклофенак")]
    bad = [(e, r) for e, r in pairs if skeleton(e) != skeleton(r)]
    check("EN and real RU spellings share a skeleton", not bad, str(bad))

    check("skeleton is idempotent",
          all(skeleton(skeleton(e)) == skeleton(e) for e, _ in pairs))
    check("skeleton of empty string is empty", skeleton("") == "")
    check("generator output round-trips through the skeleton",
          all(skeleton(en_to_ru(e)) == skeleton(e) for e, _ in pairs))

    noisy = add_ocr_noise("аспирин", severity=0.3, seed=1)
    check("OCR noise returns a non-empty string", isinstance(noisy, str) and noisy)
    check("morph_variants includes the original token",
          "аспирином" in morph_variants("аспирином"))
    check("morph_variants strips the instrumental ending",
          "аспирин" in morph_variants("аспирином"), str(morph_variants("аспирином")))


def test_verifier_truth_table():
    print("\n[ternary_verifier] verdict truth table")
    import networkx as nx
    from ternary_verifier import TernaryVerifier, CONFIRMED, REFUTED, UNKNOWN
    from claim_extraction import Claim

    G = nx.Graph(); G.add_edge("A", "B"); G.add_nodes_from(["C", "D"])
    et = {frozenset(("A", "B")): [{"subject": "A", "object": "B",
                                   "effect": "qt_prolonging",
                                   "category": "pharmacodynamic",
                                   "direction": "increase", "template": "pd_activity"}]}

    # belief that is certain there is NO edge between C and D
    ow = TernaryVerifier(G, et, belief_lp=lambda pairs: np.array([0.02] * len(pairs)),
                         mode="open_world")
    c_exists = Claim("A", "B", None, None, "exists", "")
    check("observed edge + 'exists' -> CONFIRMED",
          ow.verify(c_exists).verdict == CONFIRMED)
    c_none = Claim("A", "B", None, None, "none", "")
    check("observed edge + 'no interaction' -> REFUTED",
          ow.verify(c_none).verdict == REFUTED)
    c_fake = Claim("C", "D", None, None, "exists", "")
    check("confident non-edge + 'exists' -> REFUTED",
          ow.verify(c_fake).verdict == REFUTED)

    # a belief sitting inside the abstention band must abstain
    mid = TernaryVerifier(G, et, belief_lp=lambda pairs: np.array([0.5] * len(pairs)),
                          mode="open_world")
    check("belief inside the band -> UNKNOWN",
          mid.verify(c_fake).verdict == UNKNOWN)

    # closed world never abstains
    cw = TernaryVerifier(G, et, belief_lp=None, mode="closed_world")
    verdicts = {cw.verify(c).verdict for c in (c_exists, c_none, c_fake)}
    check("closed-world never returns UNKNOWN", UNKNOWN not in verdicts, str(verdicts))
    check("closed-world calls an unrecorded pair REFUTED",
          cw.verify(c_fake).verdict == REFUTED)

    # type mismatch on an observed edge must not fully confirm
    c_wrongtype = Claim("A", "B", "anticoagulant", None, "exists", "")
    check("wrong effect type on a real edge -> not CONFIRMED",
          ow.verify(c_wrongtype).verdict != CONFIRMED)
    # direction mismatch on the right type must not fully confirm either
    c_wrongdir = Claim("A", "B", "qt_prolonging", "decrease", "exists", "")
    check("wrong direction on a real typed edge -> not CONFIRMED",
          ow.verify(c_wrongdir).verdict != CONFIRMED)
    c_rightdir = Claim("A", "B", "qt_prolonging", "increase", "exists", "")
    check("right type + direction on a real edge -> CONFIRMED",
          ow.verify(c_rightdir).verdict == CONFIRMED)
    check("every verdict carries an explanation",
          all(ow.verify(c).explanation for c in (c_exists, c_fake, c_rightdir)))
    check("predicted-edge explanation names common neighbours",
          "common neighbours" in ow.verify(c_fake).explanation)


def test_calibration_and_rc():
    print("\n[calibration] risk-coverage and ECE invariants")
    from calibration import (risk_coverage_curve, area_under_rc, expected_calibration_error,
                             coverage_at_risk, risk_at_coverage)
    conf = np.array([0.9, 0.8, 0.7, 0.6])
    correct = np.array([True, True, False, False])
    cov, risk = risk_coverage_curve(conf, correct)
    check("coverage runs from 1/N to 1", math.isclose(cov[0], 0.25) and math.isclose(cov[-1], 1.0))
    check("risk at full coverage equals the overall error rate",
          math.isclose(risk[-1], 0.5), f"{risk[-1]}")
    check("perfect prefix has zero risk", math.isclose(risk[0], 0.0))
    check("AURC is within [0,1]", 0.0 <= area_under_rc(cov, risk) <= 1.0)

    # a perfectly-ordered ranker must have AURC <= a randomly-ordered one
    cov_r, risk_r = risk_coverage_curve(np.array([0.6, 0.7, 0.8, 0.9]), correct)
    check("better confidence ordering yields lower AURC",
          area_under_rc(cov, risk) <= area_under_rc(cov_r, risk_r))

    ece_perfect, _ = expected_calibration_error(np.array([0.0, 1.0, 0.0, 1.0]),
                                                np.array([0.0, 1.0, 0.0, 1.0]), n_bins=5)
    check("ECE of a perfectly calibrated predictor is 0", math.isclose(ece_perfect, 0.0, abs_tol=1e-9))
    ece_worst, _ = expected_calibration_error(np.array([1.0, 1.0]), np.array([0.0, 0.0]), n_bins=5)
    check("ECE of a maximally wrong predictor is 1", math.isclose(ece_worst, 1.0, abs_tol=1e-9))
    check("coverage_at_risk is monotone in the budget",
          coverage_at_risk(cov, risk, 0.1) <= coverage_at_risk(cov, risk, 0.5))


def test_abstention_costs():
    print("\n[abstention_policy] asymmetric cost invariants")
    from abstention_policy import (item_cost, COST_MISS, COST_FALSE_POSITIVE,
                                   COST_ABSTAIN, select_band)
    check("a miss costs more than a false positive", COST_MISS > COST_FALSE_POSITIVE)
    check("a false positive costs more than abstaining", COST_FALSE_POSITIVE > COST_ABSTAIN)
    check("correct answers are free", item_cost("exists", True) == 0.0
          and item_cost("none", False) == 0.0)
    check("missing a real interaction is the most expensive outcome",
          item_cost("none", True) == COST_MISS)
    check("abstention costs the same either way",
          item_cost("abstain", True) == item_cost("abstain", False) == COST_ABSTAIN)

    p = np.array([0.99, 0.98, 0.5, 0.02, 0.01])
    truth = np.array([True, True, False, False, False])
    lo, hi, cov, risk = select_band(p, truth, target_risk=0.0)
    check("select_band respects the risk budget", risk <= 1e-9, f"risk={risk}")
    check("select_band returns a band around 0.5", lo <= 0.5 <= hi, f"({lo},{hi})")


def test_negatives_and_graph():
    print("\n[graph/negatives] structural invariants")
    from graph_build import load, profiles_from_graph
    from negatives import sample_hard_negatives, sample_lp_negatives
    G, edge_types, stats, degrees, dominant = load()

    check("|V| matches the reported value", G.number_of_nodes() == 1701, str(G.number_of_nodes()))
    check("|E| matches the reported value", G.number_of_edges() == 191135, str(G.number_of_edges()))
    check("density matches the reported 13.2%", abs(stats["covered_pct"] - 13.2) < 0.1)
    check("C(V,2) is consistent", stats["possible_pairs"] == 1701 * 1700 // 2)

    hn = sample_hard_negatives(G, 300, seed=5)
    check("hard negatives are genuinely non-edges",
          all(not G.has_edge(u, v) for u, v in hn))
    check("hard negatives are distinct pairs", len({frozenset(p) for p in hn}) == len(hn))
    # the randomised sampler must honour `avoid` and not be node-order deterministic
    hn_avoid = sample_hard_negatives(G, 300, seed=6, avoid={frozenset(p) for p in hn})
    check("sample_hard_negatives honours `avoid`",
          not ({frozenset(p) for p in hn} & {frozenset(p) for p in hn_avoid}))
    big_a = {frozenset(p) for p in sample_hard_negatives(G, 20000, seed=1)}
    big_b = {frozenset(p) for p in sample_hard_negatives(G, 20000, seed=2)}
    check("hard-negative universe is larger than one draw (randomised pool)",
          len(big_a | big_b) > 1.25 * len(big_a), f"{len(big_a)} vs {len(big_a | big_b)}")
    adj = {n: set(G.neighbors(n)) for n in G.nodes()}
    med_cn = np.median([len(adj[u] & adj[v]) for u, v in hn])
    ln = sample_lp_negatives(G, 300, strategy="degree_matched", seed=5)
    med_cn_easy = np.median([len(adj[u] & adj[v]) for u, v in ln])
    check("hard negatives share more neighbours than degree-matched ones",
          med_cn > med_cn_easy, f"hard={med_cn} easy={med_cn_easy}")
    check("lp negatives are non-edges too", all(not G.has_edge(u, v) for u, v in ln))

    # leak-free profiles must not see removed edges
    import networkx as nx
    sub = nx.Graph(); sub.add_nodes_from(G.nodes())
    some = list(G.edges())[:500]
    sub.add_edges_from(some)
    prof, dom = profiles_from_graph(sub, edge_types)
    total_sub = sum(sum(p.values()) for p in prof.values())
    total_full = sum(sum(p.values()) for p in
                     profiles_from_graph(G, edge_types)[0].values())
    check("profiles from a subgraph are strictly smaller", total_sub < total_full,
          f"{total_sub} vs {total_full}")


def test_claim_extraction():
    print("\n[claim_extraction] parsing and polarity")
    from claim_extraction import make_vocab_index, extract_claims
    vocab = make_vocab_index(["Warfarin", "Aspirin"])
    c = extract_claims("Warfarin may increase the anticoagulant effect of Aspirin.", vocab)
    check("asserted interaction -> polarity 'exists'",
          c and c[0].polarity == "exists" and c[0].effect == "anticoagulant", str(c))
    c = extract_claims("There is no known interaction between Warfarin and Aspirin.", vocab)
    check("denial -> polarity 'none'", c and c[0].polarity == "none", str(c))
    c = extract_claims("I don't think Warfarin interacts with Aspirin.", vocab)
    check("negated belief -> polarity 'none'", c and c[0].polarity == "none", str(c))
    check("a sentence with one drug yields no claim",
          extract_claims("Warfarin is an anticoagulant.", vocab) == [])
    check("a question yields no claim",
          extract_claims("Does Warfarin interact with Aspirin?", vocab) == [])
    vocab3 = make_vocab_index(["Warfarin", "Aspirin", "Ibuprofen"])
    c3 = extract_claims("Warfarin interacts with both Aspirin and Ibuprofen.", vocab3)
    check("a three-drug sentence yields a claim per pair",
          {frozenset((x.drug_a, x.drug_b)) for x in c3} ==
          {frozenset(("Warfarin", "Aspirin")), frozenset(("Warfarin", "Ibuprofen")),
           frozenset(("Aspirin", "Ibuprofen"))}, str(c3))


def test_split_belief_protocol():
    print("\n[link_prediction] leak-free per-split belief")
    import random
    import networkx as nx
    from graph_build import load
    from link_prediction import build_split_belief, BELIEF_CLIP
    from negatives import sample_hard_negatives
    G, edge_types, *_ = load()
    edges = [tuple(e) for e in G.edges()]
    random.Random(3).shuffle(edges)
    held = edges[:400]
    Gw = nx.Graph(); Gw.add_nodes_from(G.nodes())
    Gw.add_edges_from(edges[400:])
    negs = sample_hard_negatives(Gw, 400, seed=9)
    avoid = {frozenset(p) for p in held} | {frozenset(p) for p in negs}
    belief = build_split_belief(Gw, edge_types, avoid=avoid, n_train=3000, n_calib=1000, seed=3)
    check("no evaluated pair is used for training or calibration",
          not (belief.train_pairs & avoid))
    check("training pairs are never held-out edges",
          not (belief.train_pairs & {frozenset(p) for p in held}))
    p = belief(held + negs)
    check("beliefs are clipped inside BELIEF_CLIP",
          p.min() >= BELIEF_CLIP[0] - 1e-12 and p.max() <= BELIEF_CLIP[1] + 1e-12)
    check("predicted beliefs stay below the observed-edge belief",
          p.max() < 0.97)
    from sklearn.metrics import roc_auc_score
    y = [1] * len(held) + [0] * len(negs)
    check("belief separates held-out edges from hard negatives (AUROC > 0.7)",
          roc_auc_score(y, p) > 0.7, f"{roc_auc_score(y, p):.3f}")


def test_extraction_validation():
    print("\n[effect_types] extraction audit on a sample")
    import pandas as pd
    from config import INTERACTIONS_CSV
    from effect_types import validate_extraction
    df = pd.read_csv(INTERACTIONS_CSV).sample(3000, random_state=1)
    summary, sample, mism = validate_extraction(df, sample_n=30)
    check("parsed subject/object match the CSV drug columns in >= 99% of rows",
          summary["roles_match_drug_columns"] >= 0.99, str(summary["roles_match_drug_columns"]))
    check("direction word is present in >= 99% of rows",
          summary["direction_word_present"] >= 0.99, str(summary["direction_word_present"]))
    check("manual-review sample is produced", len(sample) >= 25)


def test_gnn_gradients():
    print("\n[gnn] analytic gradients vs finite differences")
    from gnn import gradient_check
    err, ok = gradient_check()
    check(f"gradient check (max rel err {err:.2e})", ok)


def main():
    for fn in (test_effect_extraction, test_skeleton_properties, test_verifier_truth_table,
               test_calibration_and_rc, test_abstention_costs, test_claim_extraction,
               test_negatives_and_graph, test_gnn_gradients, test_split_belief_protocol,
               test_extraction_validation):
        try:
            fn()
        except Exception as exc:
            _FAILS.append(f"{fn.__name__} raised {type(exc).__name__}: {exc}")
            print(f"  ERROR {fn.__name__}: {type(exc).__name__}: {exc}")
    print("\n" + "=" * 62)
    print(f"  {_PASSES} passed, {len(_FAILS)} failed")
    for f in _FAILS:
        print("   -", f)
    return 1 if _FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
