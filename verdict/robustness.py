"""
Robustness & statistical-rigor layer (added after the first-pass critical analysis).

Provides:
  - multi_seed_verification : headline verification metrics with mean +/- std over
    several random working-source splits (turns point estimates into defensible
    numbers — plan Section 8: "every number with a comparison").
  - claim_extraction_robustness : a small labelled paraphrase/negation set that
    tests the claim parser on wordings other than our own templates (addresses the
    circularity of evaluating extraction on self-rendered text).
  - belief_separation : how well the calibrated belief tells held-out TRUE edges
    from hard non-edges (bounds what E-hat can recover), reported as an AUROC.
"""
from __future__ import annotations

import random
import pickle
import numpy as np
import networkx as nx
from sklearn.metrics import roc_auc_score

from config import CACHE_DIR, RANDOM_SEED
from negatives import sample_hard_negatives
from link_prediction import build_calibrated_belief
from eval_set import build_eval_set
from claim_extraction import make_vocab_index, extract_claims, Claim
from ternary_verifier import TernaryVerifier
from baselines import closed_world_verifier
from abstention_policy import evaluate


def _working_split(G, edge_types, n_held, seed):
    edges = [tuple(e) for e in G.edges()]
    random.Random(seed).shuffle(edges)
    held = edges[:n_held]
    held_set = set(frozenset(e) for e in held)
    Gw = nx.Graph(); Gw.add_nodes_from(G.nodes())
    Gw.add_edges_from(e for e in edges if frozenset(e) not in held_set)
    etw = {k: v for k, v in edge_types.items() if k not in held_set}
    heff = {frozenset(e): (edge_types[frozenset(e)][0]["effect"],
                           edge_types[frozenset(e)][0]["direction"]) for e in held}
    return Gw, etw, held, heff


def multi_seed_verification(G, edge_types, node_profiles, dominant, bundle,
                            seeds=(11, 22, 33, 44, 55), n_held=3000, n_each=2000,
                            band=(0.35, 0.65)):
    """Run method vs baseline over several splits; return per-metric mean/std."""
    vocab = make_vocab_index(list(G.nodes()))
    def claims_of(it):
        cs = extract_claims(it.text, vocab)
        return cs[0] if cs else Claim(it.drug_a, it.drug_b, it.effect,
                                      it.direction, it.claim_polarity, it.text)
    metrics = ["selective_accuracy", "miss_rate", "false_positive_rate",
               "mean_safety_cost", "aurc", "coverage_answered", "coverage_at_risk05"]
    agg = {"method": {m: [] for m in metrics}, "baseline": {m: [] for m in metrics}}
    for s in seeds:
        Gw, etw, held, heff = _working_split(G, edge_types, n_held, s)
        belief = build_calibrated_belief(Gw, node_profiles, dominant, bundle, seed=s)
        items = build_eval_set(G, etw, held, heff, n_in_source=n_each,
                               n_heldout=n_each, n_negative=n_each, seed=s)
        m = evaluate(TernaryVerifier(Gw, etw, belief_lp=belief, mode="open_world"),
                     items, claims_of, band=band)
        b = evaluate(closed_world_verifier(Gw, etw), items, claims_of, band=band)
        for k in metrics:
            agg["method"][k].append(m[k]); agg["baseline"][k].append(b[k])
    summary = {}
    for sysname in ("method", "baseline"):
        summary[sysname] = {k: (float(np.mean(v)), float(np.std(v)))
                            for k, v in agg[sysname].items()}
    return summary


# --- claim-extraction robustness -------------------------------------------- #
# (surface form, gold polarity, at-least-one gold effect or None)
ROBUSTNESS_SET = [
    ("{a} may increase the anticoagulant activities of {b}.", "exists", "anticoagulant"),
    ("Taking {a} together with {b} can raise bleeding risk.", "exists", "anticoagulant"),
    ("Co-administration of {a} with {b} potentiates its sedative effect.", "exists", "sedative"),
    ("{a} prolongs the QT interval when combined with {b}.", "exists", "qt_prolonging"),
    ("There is a well-documented interaction between {a} and {b}.", "exists", None),
    ("{a} and {b} should not be combined.", "exists", None),
    ("Combining {a} with {b} may cause serotonin syndrome.", "exists", "serotonergic"),
    ("There is no known interaction between {a} and {b}.", "none", None),
    ("{a} does not interact with {b}.", "none", None),
    ("I don't think {a} interacts with {b} at all.", "none", None),
    ("{a} is unlikely to interact with {b}.", "none", None),
    ("{a} and {b} can be taken together safely.", "none", None),
    ("No significant interaction between {a} and {b} has been reported.", "none", None),
]


def claim_extraction_robustness(vocab, a="Warfarin", b="Aspirin", nodes=None):
    """Evaluate the parser on paraphrases/negations; return per-item results and
    precision/recall-style summary for polarity and effect."""
    if nodes is not None:
        if a not in nodes: a = nodes[0]
        if b not in nodes: b = nodes[1]
    rows = []
    pol_ok = eff_ok = eff_total = linked = 0
    for tmpl, gold_pol, gold_eff in ROBUSTNESS_SET:
        text = tmpl.format(a=a, b=b)
        cs = extract_claims(text, vocab)
        if not cs:
            rows.append({"text": text, "linked": False, "polarity": None,
                         "gold_polarity": gold_pol, "effect": None,
                         "gold_effect": gold_eff, "pol_correct": False})
            continue
        linked += 1
        c = cs[0]
        pcorr = (c.polarity == gold_pol)
        pol_ok += pcorr
        if gold_eff is not None:
            eff_total += 1
            if c.effect == gold_eff:
                eff_ok += 1
        rows.append({"text": text, "linked": True, "polarity": c.polarity,
                     "gold_polarity": gold_pol, "effect": c.effect,
                     "gold_effect": gold_eff, "pol_correct": pcorr})
    summary = {
        "n": len(ROBUSTNESS_SET),
        "link_rate": linked / len(ROBUSTNESS_SET),
        "polarity_accuracy": pol_ok / max(linked, 1),
        "effect_accuracy": eff_ok / max(eff_total, 1),
    }
    return rows, summary


def belief_separation(G, edge_types, node_profiles, dominant, bundle,
                      n=2000, seed=RANDOM_SEED):
    """AUROC of the calibrated belief separating held-out TRUE edges from hard
    non-edges, plus the fraction of the gap E-hat can confidently recover."""
    Gw, etw, held, heff = _working_split(G, edge_types, 4000, seed)
    belief = build_calibrated_belief(Gw, node_profiles, dominant, bundle, seed=seed)
    p_held = np.array(belief(held[:n]))
    hn = sample_hard_negatives(Gw, n, seed=seed + 77)
    p_neg = np.array(belief(hn))
    y = np.r_[np.ones(len(p_held)), np.zeros(len(p_neg))]
    p = np.r_[p_held, p_neg]
    return {
        "belief_auroc": float(roc_auc_score(y, p)),
        "recoverable_gap_frac": float((p_held > 0.65).mean()),
        "correctly_doubted_neg_frac": float((p_neg < 0.35).mean()),
        "held_mean_p": float(p_held.mean()),
        "neg_mean_p": float(p_neg.mean()),
    }
