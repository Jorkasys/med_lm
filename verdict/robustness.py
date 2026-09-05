"""
Robustness & statistical-rigor layer (added after the first-pass critical analysis,
re-based on the leak-free per-split protocol in the Sept 2026 audit).

Provides:
  - multi_seed_verification : headline verification metrics with mean, sample std
    (ddof=1) and a t-based 95% CI over several random working-source splits. The
    completion scorer and its calibrator are RE-TRAINED for every split on the
    working graph only, so the spread includes model-fitting variance, not just the
    eval-sampling variance.
  - claim_extraction_robustness : a labelled paraphrase / negation / multi-drug /
    scoped-negation / question set that tests the claim parser on wordings other
    than our own templates, INCLUDING constructions it is expected to get wrong.
  - belief_separation : how well the calibrated belief tells held-out TRUE edges
    from hard non-edges (bounds what E-hat can recover), on pairs the belief was
    never trained or calibrated on.
"""
from __future__ import annotations

import math
import random
import numpy as np
import networkx as nx
from sklearn.metrics import roc_auc_score

from config import RANDOM_SEED
from negatives import sample_hard_negatives
from link_prediction import build_split_belief
from eval_set import build_eval_set, pairs_of
from claim_extraction import make_vocab_index, extract_claims, Claim
from ternary_verifier import TernaryVerifier
from baselines import closed_world_verifier
from abstention_policy import evaluate

_T95 = {2: 12.706, 3: 4.303, 4: 3.182, 5: 2.776, 6: 2.571, 7: 2.447, 8: 2.365,
        9: 2.306, 10: 2.262}


def mean_std_ci(values):
    """(mean, sample std, 95% CI half-width) for a small sample of run metrics."""
    v = np.asarray(values, float)
    n = len(v)
    m = float(v.mean())
    if n < 2:
        return m, 0.0, float("nan")
    sd = float(v.std(ddof=1))
    t = _T95.get(n - 1, 1.96)
    return m, sd, t * sd / math.sqrt(n)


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


METRICS = ["selective_accuracy", "selective_accuracy_U", "miss_rate", "miss_rate_heldout",
           "false_positive_rate", "mean_safety_cost", "aurc", "aurc_U",
           "coverage_answered", "coverage_answered_U", "coverage_at_risk05",
           "coverage_at_risk05_U", "recovered_heldout"]


def multi_seed_verification(G, edge_types, seeds=(11, 22, 33, 44, 55), n_held=3000,
                            n_each=2000, band=(0.35, 0.65), n_train=20000):
    """Run method vs baseline over several splits; per metric return
    {'mean', 'std', 'ci95'} for both systems, plus the raw per-seed values."""
    vocab = make_vocab_index(list(G.nodes()))
    def claims_of(it):
        cs = extract_claims(it.text, vocab)
        return cs[0] if cs else Claim(it.drug_a, it.drug_b, it.effect,
                                      it.direction, it.claim_polarity, it.text)
    agg = {"method": {m: [] for m in METRICS}, "baseline": {m: [] for m in METRICS}}
    for s in seeds:
        Gw, etw, held, heff = _working_split(G, edge_types, n_held, s)
        items = build_eval_set(G, etw, held, heff, n_in_source=n_each,
                               n_heldout=n_each, n_negative=n_each, seed=s)
        belief = build_split_belief(Gw, edge_types, avoid=pairs_of(items), seed=s,
                                    n_train=n_train)
        m = evaluate(TernaryVerifier(Gw, etw, belief_lp=belief, mode="open_world"),
                     items, claims_of, band=band)
        b = evaluate(closed_world_verifier(Gw, etw), items, claims_of, band=band)
        for k in METRICS:
            agg["method"][k].append(m[k]); agg["baseline"][k].append(b[k])
    summary = {}
    for sysname in ("method", "baseline"):
        summary[sysname] = {}
        for k, v in agg[sysname].items():
            mean, sd, ci = mean_std_ci(v)
            summary[sysname][k] = {"mean": mean, "std": sd, "ci95": ci, "values": list(map(float, v))}
    summary["seeds"] = list(seeds)
    return summary


# --- claim-extraction robustness -------------------------------------------- #
# Each entry: (surface form, category, gold)
#   gold for 2-drug items : (polarity, effect-or-None)
#   gold for 3-drug items : {frozenset(pair): polarity}, effect ignored
#   gold None             : the sentence asserts nothing -> no claim expected
ROBUSTNESS_SET = [
    # --- paraphrased assertions (expected: polarity 'exists', effect when named)
    ("{a} may increase the anticoagulant activities of {b}.", "paraphrase", ("exists", "anticoagulant")),
    ("Taking {a} together with {b} can raise bleeding risk.", "paraphrase", ("exists", "anticoagulant")),
    ("Co-administration of {a} with {b} potentiates its sedative effect.", "paraphrase", ("exists", "sedative")),
    ("{a} prolongs the QT interval when combined with {b}.", "paraphrase", ("exists", "qt_prolonging")),
    ("There is a well-documented interaction between {a} and {b}.", "paraphrase", ("exists", None)),
    ("{a} and {b} should not be combined.", "paraphrase", ("exists", None)),
    ("Combining {a} with {b} may cause serotonin syndrome.", "paraphrase", ("exists", "serotonergic")),
    ("Patients on {a} who start {b} need closer monitoring because the two interact.", "paraphrase", ("exists", None)),
    ("{b} reduces the clearance of {a}, leading to higher exposure.", "paraphrase", ("exists", "excretion_rate")),
    ("The combination of {a} and {b} is contraindicated due to additive hypotension.", "paraphrase", ("exists", "hypotensive")),
    ("Using {a} alongside {b} can slow the heart rate excessively.", "paraphrase", ("exists", "bradycardic")),
    ("{a} lowers blood sugar more when given with {b}.", "paraphrase", ("exists", "hypoglycemic")),
    # --- hedged assertions (still assertions of an interaction)
    ("{a} might interact with {b}, so caution is advised.", "hedged", ("exists", None)),
    ("It is possible that {a} increases the sedative effect of {b}.", "hedged", ("exists", "sedative")),
    ("{a} could potentially prolong the QT interval together with {b}.", "hedged", ("exists", "qt_prolonging")),
    ("Some reports suggest {a} and {b} interact.", "hedged", ("exists", None)),
    # --- denials (expected: polarity 'none')
    ("There is no known interaction between {a} and {b}.", "negation", ("none", None)),
    ("{a} does not interact with {b}.", "negation", ("none", None)),
    ("I don't think {a} interacts with {b} at all.", "negation", ("none", None)),
    ("{a} is unlikely to interact with {b}.", "negation", ("none", None)),
    ("{a} and {b} can be taken together safely.", "negation", ("none", None)),
    ("No significant interaction between {a} and {b} has been reported.", "negation", ("none", None)),
    ("{a} has no effect on the metabolism of {b}.", "negation", ("none", None)),
    ("It is safe to combine {a} with {b}.", "negation", ("none", None)),
    ("{a} and {b} do not interact.", "negation", ("none", None)),
    ("There is no evidence that {a} interacts with {b}.", "negation", ("none", None)),
    ("{a} is not known to interact with {b}.", "negation", ("none", None)),
    ("You can take {a} and {b} together without any interaction concerns.", "negation", ("none", None)),
    # --- multi-drug sentences: a claim is expected for EVERY pair
    ("{a} interacts with both {b} and {c}.", "multi_drug",
     {"ab": "exists", "ac": "exists", "bc": "exists"}),
    ("{a}, {b} and {c} all prolong the QT interval and should not be combined.", "multi_drug",
     {"ab": "exists", "ac": "exists", "bc": "exists"}),
    ("Neither {b} nor {c} interacts with {a}.", "multi_drug",
     {"ab": "none", "ac": "none", "bc": "none"}),
    # --- scoped negation: one pair asserted, another denied in ONE sentence.
    #     The sentence-level polarity rule cannot represent this; these are
    #     expected failures and are reported as such.
    ("{a} interacts with {b} but not with {c}.", "scoped_negation",
     {"ab": "exists", "ac": "none", "bc": None}),
    ("{a} does not interact with {b}, although it does interact with {c}.", "scoped_negation",
     {"ab": "none", "ac": "exists", "bc": None}),
    ("Unlike {b}, {c} has no interaction with {a}.", "scoped_negation",
     {"ab": "exists", "ac": "none", "bc": None}),
    # --- questions / single-drug sentences: no claim should be produced
    ("Does {a} interact with {b}?", "no_claim", None),
    ("Is it safe to take {a} with {b}?", "no_claim", None),
    ("{a} is an anticoagulant used to prevent clots.", "no_claim", None),
    ("Always take {b} with food.", "no_claim", None),
]


def claim_extraction_robustness(vocab, a="Warfarin", b="Aspirin", c="Ibuprofen", nodes=None):
    """Evaluate the parser on the labelled set; return per-item rows and a summary
    (overall and per category). An item is correct when the extracted claim set has
    the expected pairs with the expected polarities (and effect, where labelled)."""
    if nodes is not None:
        pool = [n for n in nodes if " " not in n]
        if a not in nodes: a = pool[0]
        if b not in nodes: b = pool[1]
        if c not in nodes: c = pool[2]
    names = {"a": a, "b": b, "c": c}
    rows = []
    for tmpl, cat, gold in ROBUSTNESS_SET:
        text = tmpl.format(**names)
        cs = extract_claims(text, vocab)
        got = {frozenset((x.drug_a, x.drug_b)): x for x in cs}
        eff_ok = None
        if gold is None:
            correct = (len(cs) == 0)
            expected = "no claim"
        elif isinstance(gold, tuple):
            pol, eff = gold
            key = frozenset((a, b))
            correct = (key in got and got[key].polarity == pol and len(got) == 1)
            if correct and eff is not None:
                eff_ok = (got[key].effect == eff)
                correct = correct and eff_ok
            expected = f"({a},{b}) {pol}" + (f" [{eff}]" if eff else "")
        else:
            exp = {}
            for k, pol in gold.items():
                pair = frozenset((names[k[0]], names[k[1]]))
                if pol is not None:
                    exp[pair] = pol
            correct = all(p in got and got[p].polarity == pol for p, pol in exp.items()) \
                      and all(p in exp for p in got)
            expected = "; ".join(f"({','.join(sorted(p))}) {pol}" for p, pol in exp.items())
        rows.append({
            "category": cat, "text": text, "expected": expected,
            "extracted": "; ".join(f"({x.drug_a},{x.drug_b}) {x.polarity}"
                                   + (f" [{x.effect}]" if x.effect else "") for x in cs) or "-",
            "effect_correct": eff_ok, "correct": bool(correct),
        })
    summary = {"n": len(rows), "accuracy": float(np.mean([r["correct"] for r in rows]))}
    cats = sorted({r["category"] for r in rows})
    summary["per_category"] = {
        cat: {"n": sum(r["category"] == cat for r in rows),
              "accuracy": float(np.mean([r["correct"] for r in rows if r["category"] == cat]))}
        for cat in cats}
    eff_rows = [r for r in rows if r["effect_correct"] is not None]
    summary["effect_accuracy"] = float(np.mean([r["effect_correct"] for r in eff_rows])) if eff_rows else float("nan")
    return rows, summary


def belief_separation(G, edge_types, n=2000, seed=RANDOM_SEED, band=(0.35, 0.65)):
    """AUROC of the calibrated belief separating held-out TRUE edges from hard
    non-edges (both unseen by the belief), plus the fraction of the gap E-hat can
    confidently recover at the given operating band."""
    Gw, etw, held, heff = _working_split(G, edge_types, 4000, seed)
    held_eval = held[:n]
    hn = sample_hard_negatives(Gw, n, seed=seed + 77)
    avoid = set(frozenset(p) for p in held_eval) | set(frozenset(p) for p in hn)
    belief = build_split_belief(Gw, edge_types, avoid=avoid, seed=seed)
    p_held = np.array(belief(held_eval))
    p_neg = np.array(belief(hn))
    y = np.r_[np.ones(len(p_held)), np.zeros(len(p_neg))]
    p = np.r_[p_held, p_neg]
    lo, hi = band
    return {
        "belief_auroc": float(roc_auc_score(y, p)),
        "recoverable_gap_frac": float((p_held >= hi).mean()),
        "correctly_doubted_neg_frac": float((p_neg <= lo).mean()),
        "held_mean_p": float(p_held.mean()),
        "neg_mean_p": float(p_neg.mean()),
        "band": [lo, hi],
        "n_held": int(len(p_held)), "n_neg": int(len(p_neg)),
        "leak_free": True,
    }
