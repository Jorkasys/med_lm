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
"""
from __future__ import annotations

import random

import numpy as np
import networkx as nx
from sklearn.ensemble import HistGradientBoostingClassifier

from config import RANDOM_SEED
from negatives import sample_hard_negatives
from link_prediction import FeatureExtractor, STRUCTURAL_FEATURES, TYPE_FEATURES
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
    def __init__(self, scorer, calibrator):
        self.scorer, self.calibrator = scorer, calibrator

    def __call__(self, pairs):
        return apply_calibrator(self.calibrator, self.scorer.score(pairs))


def _gbdt(seed):
    return HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08,
                                          max_depth=4, random_state=seed,
                                          l2_regularization=1.0)


def build_belief(kind, G_work, edge_types, n_train=20000, n_calib=4000,
                 seed=RANDOM_SEED, gnn_epochs=180):
    """Train a completion model on the WORKING graph and return a calibrated belief.

    All observed (working-graph) edges are legitimately known at deployment, so
    training the belief on them is not leakage; the eval set's held-out edges are
    absent from G_work by construction."""
    profiles, dominant = profiles_from_graph(G_work, edge_types)
    fe = FeatureExtractor(G_work, profiles, dominant)
    nodes = list(G_work.nodes())

    edges = [tuple(e) for e in G_work.edges()]
    random.Random(seed).shuffle(edges)
    pos = edges[:n_train]
    neg = sample_hard_negatives(G_work, len(pos), seed=seed + 2)

    if kind == "structural":
        feats = STRUCTURAL_FEATURES
        X = fe.matrix(list(pos) + list(neg), feats)
        y = np.array([1] * len(pos) + [0] * len(neg))
        scorer = _FeatureScorer(_gbdt(seed).fit(X, y), fe, feats)
    elif kind == "typed":
        feats = STRUCTURAL_FEATURES + TYPE_FEATURES
        X = fe.matrix(list(pos) + list(neg), feats)
        y = np.array([1] * len(pos) + [0] * len(neg))
        scorer = _FeatureScorer(_gbdt(seed).fit(X, y), fe, feats)
    elif kind == "hybrid":
        feats = STRUCTURAL_FEATURES + TYPE_FEATURES
        half = len(pos) // 2
        gnn = train_gnn(nodes, G_work, profiles, edge_types,
                        pos[:half], neg[:half], epochs=gnn_epochs,
                        top_effects=choose_top_effects(profiles), seed=seed,
                        verbose=False)
        pb, nb = pos[half:], neg[half:]           # unseen by the GNN
        X = fe.matrix(list(pb) + list(nb), feats)
        X = np.column_stack([X, gnn.score(list(pb) + list(nb))])
        y = np.array([1] * len(pb) + [0] * len(nb))
        scorer = _HybridScorer(_gbdt(seed).fit(X, y), fe, feats, gnn)
    else:
        raise ValueError(kind)

    # calibrate on a fresh sample from the working graph
    cal_edges = edges[-n_calib:]
    cal_neg = sample_hard_negatives(G_work, n_calib, seed=seed + 9)
    raw = scorer.score(list(cal_edges) + list(cal_neg))
    ycal = np.array([1] * len(cal_edges) + [0] * len(cal_neg))
    return _CalibratedBelief(scorer, fit_calibrator(raw, ycal))


def run_chain(G, edge_types, kinds=("structural", "typed", "hybrid"),
              n_held=3000, n_each=2000, band=(0.338, 0.662), seed=RANDOM_SEED,
              verbose=True):
    """Fixed verifier + fixed eval set; swap only the completion model."""
    from eval_set import build_eval_set
    from claim_extraction import make_vocab_index, extract_claims, Claim
    from ternary_verifier import TernaryVerifier
    from abstention_policy import evaluate
    from calibration import coverage_at_risk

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
    vocab = make_vocab_index(list(G.nodes()))
    def claims_of(it):
        cs = extract_claims(it.text, vocab)
        return cs[0] if cs else Claim(it.drug_a, it.drug_b, it.effect,
                                      it.direction, it.claim_polarity, it.text)

    rows = []
    for kind in kinds:
        belief = build_belief(kind, G_work, edge_types, seed=seed)
        res = evaluate(TernaryVerifier(G_work, et_work, belief_lp=belief,
                                       mode="open_world"), items, claims_of, band=band)
        gap = res["per_kind_verdict"].get("heldout_true", {})
        gap_tot = sum(gap.values()) or 1
        rows.append({
            "completion": kind,
            "aurc": res["aurc"],
            "coverage_at_risk05": res["coverage_at_risk05"],
            "coverage_answered": res["coverage_answered"],
            "selective_accuracy": res["selective_accuracy"],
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
