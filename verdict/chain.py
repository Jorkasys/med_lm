"""
Completion -> verifier: does a better link predictor make a safer assistant?

Contribution 2 (typed graph completion) and Contribution 3 (calibrated abstention)
are argued separately in the plan, but their connection is never measured. It should
be, because it is the load-bearing claim of the whole architecture: the reason to
invest in completing the graph is that a better belief about U shrinks the unknown
zone and therefore buys coverage at a fixed risk budget.

This module holds the verifier, the eval set, the abstention band and the risk budget
FIXED, and swaps only the completion model behind the belief:

    structural  ->  structural + typed  ->  hybrid (features + GNN)

If the chain holds, coverage at a fixed risk budget rises monotonically along that
ladder while risk stays inside budget. That is a direct, quantitative link from
representation quality to clinical safety utility.

Protocol (audit, Sept 2026): every belief follows `link_prediction.build_split_belief`
— trained on the working graph minus a calibration slice, calibrated on that slice
(true edges absent from the fitting graph) vs fresh hard negatives, and never
trained or calibrated on an evaluation pair.
"""
from __future__ import annotations

import random

import numpy as np
import networkx as nx
from sklearn.ensemble import HistGradientBoostingClassifier

from config import RANDOM_SEED
from negatives import sample_hard_negatives
from link_prediction import (FeatureExtractor, STRUCTURAL_FEATURES, TYPE_FEATURES,
                             BELIEF_CLIP)
from graph_build import profiles_from_graph
from gnn import train_gnn, choose_top_effects
from calibration import fit_calibrator, apply_calibrator


class _FeatureScorer:
    def __init__(self, model, fe, feats):
        self.model, self.fe, self.feats = model, fe, feats

    def score(self, pairs):
        pairs = list(pairs)
        if not pairs:
            return np.array([])
        return self.model.predict_proba(self.fe.matrix(pairs, self.feats))[:, 1]


class _HybridScorer:
    def __init__(self, model, fe, feats, gnn_scorer):
        self.model, self.fe, self.feats, self.gnn = model, fe, feats, gnn_scorer

    def score(self, pairs):
        pairs = list(pairs)
        if not pairs:
            return np.array([])
        X = self.fe.matrix(pairs, self.feats)
        X = np.column_stack([X, self.gnn.score(pairs)])
        return self.model.predict_proba(X)[:, 1]


class _CalibratedBelief:
    def __init__(self, scorer, calibrator, clip=BELIEF_CLIP):
        self.scorer, self.calibrator, self.clip = scorer, calibrator, clip

    def __call__(self, pairs):
        p = apply_calibrator(self.calibrator, self.scorer.score(pairs))
        return np.clip(p, self.clip[0], self.clip[1]) if self.clip else p


def _gbdt(seed):
    return HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08,
                                          max_depth=4, random_state=seed,
                                          l2_regularization=1.0)


def build_belief(kind, G_work, edge_types, avoid=None, n_train=20000, n_calib=4000,
                 seed=RANDOM_SEED, gnn_epochs=180):
    """Train a completion model of the given kind on the WORKING graph and return
    a calibrated belief (same leak-free protocol as build_split_belief)."""
    avoid = set(avoid or ())
    rng = random.Random(seed)
    edges = [tuple(e) for e in G_work.edges()]
    rng.shuffle(edges)
    cal_pos = edges[:n_calib]
    cal_set = set(frozenset(e) for e in cal_pos)
    pos = edges[n_calib:n_calib + n_train]

    G_fit = nx.Graph(); G_fit.add_nodes_from(G_work.nodes())
    G_fit.add_edges_from(e for e in edges if frozenset(e) not in cal_set)
    prof_fit, dom_fit = profiles_from_graph(G_fit, edge_types)
    fe_fit = FeatureExtractor(G_fit, prof_fit, dom_fit)
    nodes = list(G_work.nodes())
    neg = sample_hard_negatives(G_fit, len(pos), seed=seed + 2, avoid=avoid | cal_set)

    if kind == "structural":
        feats = STRUCTURAL_FEATURES
        X = fe_fit.matrix(list(pos) + list(neg), feats)
        y = np.array([1] * len(pos) + [0] * len(neg))
        model, gnn = _gbdt(seed).fit(X, y), None
    elif kind == "typed":
        feats = STRUCTURAL_FEATURES + TYPE_FEATURES
        X = fe_fit.matrix(list(pos) + list(neg), feats)
        y = np.array([1] * len(pos) + [0] * len(neg))
        model, gnn = _gbdt(seed).fit(X, y), None
    elif kind == "hybrid":
        feats = STRUCTURAL_FEATURES + TYPE_FEATURES
        half = len(pos) // 2
        gnn = train_gnn(nodes, G_fit, prof_fit, edge_types,
                        pos[:half], neg[:half], epochs=gnn_epochs,
                        top_effects=choose_top_effects(prof_fit), seed=seed,
                        verbose=False)
        pb, nb = pos[half:], neg[half:]           # unseen by the GNN
        X = fe_fit.matrix(list(pb) + list(nb), feats)
        X = np.column_stack([X, gnn.score(list(pb) + list(nb))])
        y = np.array([1] * len(pb) + [0] * len(nb))
        model = _gbdt(seed).fit(X, y)
    else:
        raise ValueError(kind)

    # calibrate on the removed edges (absent from G_fit) vs fresh negatives
    used = avoid | cal_set | set(frozenset(p) for p in neg)
    cal_neg = sample_hard_negatives(G_fit, n_calib, seed=seed + 9, avoid=used)
    fit_scorer = (_HybridScorer(model, fe_fit, feats, gnn) if gnn is not None
                  else _FeatureScorer(model, fe_fit, feats))
    raw = fit_scorer.score(list(cal_pos) + list(cal_neg))
    ycal = np.array([1] * len(cal_pos) + [0] * len(cal_neg))
    calibrator = fit_calibrator(raw, ycal)

    # deploy over the full working graph
    prof_w, dom_w = profiles_from_graph(G_work, edge_types)
    fe_w = FeatureExtractor(G_work, prof_w, dom_w)
    scorer = (_HybridScorer(model, fe_w, feats, gnn) if gnn is not None
              else _FeatureScorer(model, fe_w, feats))
    return _CalibratedBelief(scorer, calibrator)


def run_chain(G, edge_types, kinds=("structural", "typed", "hybrid"),
              n_held=3000, n_each=2000, band=(0.338, 0.662), seed=RANDOM_SEED,
              verbose=True):
    """Fixed verifier + fixed eval set; swap only the completion model."""
    from eval_set import build_eval_set, pairs_of
    from claim_extraction import make_vocab_index, extract_claims, Claim
    from ternary_verifier import TernaryVerifier
    from abstention_policy import evaluate

    edges = [tuple(e) for e in G.edges()]
    random.Random(seed).shuffle(edges)
    held = edges[:n_held]
    held_set = set(frozenset(e) for e in held)
    G_work = nx.Graph(); G_work.add_nodes_from(G.nodes())
    G_work.add_edges_from(e for e in edges if frozenset(e) not in held_set)
    et_work = {k: v for k, v in edge_types.items() if k not in held_set}
    held_eff = {frozenset(e): (edge_types[frozenset(e)][0]["effect"],
                               edge_types[frozenset(e)][0]["direction"]) for e in held}

    items = build_eval_set(G, et_work, held, held_eff, n_in_source=n_each,
                           n_heldout=n_each, n_negative=n_each, seed=seed)
    avoid = pairs_of(items)
    vocab = make_vocab_index(list(G.nodes()))
    def claims_of(it):
        cs = extract_claims(it.text, vocab)
        return cs[0] if cs else Claim(it.drug_a, it.drug_b, it.effect,
                                      it.direction, it.claim_polarity, it.text)

    rows = []
    for kind in kinds:
        belief = build_belief(kind, G_work, edge_types, avoid=avoid, seed=seed)
        res = evaluate(TernaryVerifier(G_work, et_work, belief_lp=belief,
                                       mode="open_world"), items, claims_of, band=band)
        gap = res["per_kind_verdict"].get("heldout_true", {})
        gap_tot = sum(gap.values()) or 1
        rows.append({
            "completion": kind,
            "aurc": res["aurc"],
            "aurc_U": res["aurc_U"],
            "coverage_at_risk05": res["coverage_at_risk05"],
            "coverage_at_risk05_U": res["coverage_at_risk05_U"],
            "coverage_answered": res["coverage_answered"],
            "selective_accuracy": res["selective_accuracy"],
            "selective_accuracy_U": res["selective_accuracy_U"],
            "miss_rate": res["miss_rate"],
            "mean_safety_cost": res["mean_safety_cost"],
            "gap_recovered_frac": gap.get("confirmed", 0) / gap_tot,
            "gap_false_alarm_frac": gap.get("refuted", 0) / gap_tot,
        })
        if verbose:
            r = rows[-1]
            print(f"  {kind:11s} AURC={r['aurc']:.4f} cov@risk5%={r['coverage_at_risk05']:.3f} "
                  f"gap_recovered={r['gap_recovered_frac']:.3f} "
                  f"selacc={r['selective_accuracy']:.3f}")
    return rows


if __name__ == "__main__":
    import pandas as pd
    from graph_build import load
    G, edge_types, *_ = load()
    rows = run_chain(G, edge_types)
    print()
    print(pd.DataFrame(rows).round(4).to_string(index=False))
