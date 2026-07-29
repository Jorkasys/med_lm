"""
Stage 3, full ladder — one controlled comparison of every completion method.

The plan prescribes an order: structural features -> effect-type features ->
learned embeddings/GNN, with the GNN as the last rung. The scientific question for
that last rung is not "can a GNN score well" but:

    does a learned graph encoder add signal BEYOND the interpretable hand-crafted
    features, on the regime that actually matters (hard, topology-matched negatives)?

All four variants below are trained and evaluated on *identical* splits, identical
positives and identical hard negatives, so the differences are attributable to the
representation alone:

    1. structural              — common neighbours, Adamic-Adar, degrees, ...
    2. structural + typed      — plus effect-type overlap features
    3. GNN                     — 2-layer GraphSAGE encoder (gnn.py), features only
    4. hybrid                  — hand-crafted features + the GNN score as one feature

Leakage control: effect-type profiles and the propagation adjacency are both derived
from the REDUCED graph (held-out edges removed). For the hybrid, the GNN is fit on
one half of the training pairs and supplies scores for the other half, so the GBDT
never sees GNN scores on pairs the GNN was fit on.
"""
from __future__ import annotations

import random

import numpy as np
import networkx as nx
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score, average_precision_score

from config import RANDOM_SEED
from negatives import sample_hard_negatives
from link_prediction import (FeatureExtractor, STRUCTURAL_FEATURES, TYPE_FEATURES,
                             _precision_at_k)
from graph_build import profiles_from_graph
from gnn import train_gnn, choose_top_effects


def _gbdt(seed):
    return HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08,
                                          max_depth=4, random_state=seed,
                                          l2_regularization=1.0)


def _metrics(y, p):
    r = {"auroc": float(roc_auc_score(y, p)),
         "aupr": float(average_precision_score(y, p))}
    r.update(_precision_at_k(np.asarray(y), np.asarray(p)))
    return r


def run_stage3_ladder(G, edge_types, n_test=6000, n_train=20000,
                      seed=RANDOM_SEED, gnn_epochs=220, verbose=True):
    rng = random.Random(seed)
    edges = [tuple(e) for e in G.edges()]
    rng.shuffle(edges)

    test_pos = edges[:n_test]
    train_pos_all = edges[n_test:]
    train_pos = train_pos_all[:n_train]

    G_train = nx.Graph()
    G_train.add_nodes_from(G.nodes())
    G_train.add_edges_from(train_pos_all)

    # leak-free typed information
    profiles, dominant = profiles_from_graph(G_train, edge_types)

    hard = sample_hard_negatives(G, 2 * n_test + n_train, seed=seed + 3)
    hard_test = hard[:n_test]
    hard_train = hard[n_test:n_test + n_train]

    fe = FeatureExtractor(G_train, profiles, dominant)
    nodes = list(G.nodes())

    def xy(pos, neg, feats):
        pairs = list(pos) + list(neg)
        y = np.array([1] * len(pos) + [0] * len(neg))
        return fe.matrix(pairs, feats), y, pairs

    results = {}

    # ---- rungs 1 & 2: hand-crafted features ------------------------------- #
    for name, feats in [("1_structural", STRUCTURAL_FEATURES),
                        ("2_structural+typed", STRUCTURAL_FEATURES + TYPE_FEATURES)]:
        Xtr, ytr, _ = xy(train_pos, hard_train, feats)
        Xte, yte, _ = xy(test_pos, hard_test, feats)
        m = _gbdt(seed).fit(Xtr, ytr)
        results[name] = _metrics(yte, m.predict_proba(Xte)[:, 1])
        if verbose:
            print(f"  {name:22s} AUROC={results[name]['auroc']:.4f} "
                  f"AUPR={results[name]['aupr']:.4f}")

    # ---- rung 3: GNN encoder ---------------------------------------------- #
    top_eff = choose_top_effects(profiles)
    half = len(train_pos) // 2
    gnn_pos_a, gnn_pos_b = train_pos[:half], train_pos[half:]
    gnn_neg_a, gnn_neg_b = hard_train[:half], hard_train[half:]

    # full-training-set GNN, for the standalone rung
    scorer_full = train_gnn(nodes, G_train, profiles, edge_types,
                            train_pos, hard_train, epochs=gnn_epochs,
                            top_effects=top_eff, seed=seed, verbose=verbose)
    te_pairs = list(test_pos) + list(hard_test)
    yte = np.array([1] * len(test_pos) + [0] * len(hard_test))
    results["3_gnn"] = _metrics(yte, scorer_full.score(te_pairs))
    if verbose:
        print(f"  {'3_gnn':22s} AUROC={results['3_gnn']['auroc']:.4f} "
              f"AUPR={results['3_gnn']['aupr']:.4f}")

    # ---- rung 4: hybrid (features + GNN score), cross-fitted --------------- #
    scorer_a = train_gnn(nodes, G_train, profiles, edge_types,
                         gnn_pos_a, gnn_neg_a, epochs=gnn_epochs,
                         top_effects=top_eff, seed=seed + 1, verbose=False)
    all_feats = STRUCTURAL_FEATURES + TYPE_FEATURES
    Xb, yb, pairs_b = xy(gnn_pos_b, gnn_neg_b, all_feats)      # unseen by scorer_a
    Xb = np.column_stack([Xb, scorer_a.score(pairs_b)])
    Xte_h, yte_h, pairs_te = xy(test_pos, hard_test, all_feats)
    Xte_h = np.column_stack([Xte_h, scorer_a.score(pairs_te)])
    mh = _gbdt(seed).fit(Xb, yb)
    results["4_hybrid"] = _metrics(yte_h, mh.predict_proba(Xte_h)[:, 1])
    if verbose:
        print(f"  {'4_hybrid':22s} AUROC={results['4_hybrid']['auroc']:.4f} "
              f"AUPR={results['4_hybrid']['aupr']:.4f}")

    results["_deltas"] = {
        "typed_over_structural_auroc": results["2_structural+typed"]["auroc"]
                                       - results["1_structural"]["auroc"],
        "gnn_over_typed_auroc": results["3_gnn"]["auroc"]
                                - results["2_structural+typed"]["auroc"],
        "hybrid_over_typed_auroc": results["4_hybrid"]["auroc"]
                                   - results["2_structural+typed"]["auroc"],
        "hybrid_over_gnn_auroc": results["4_hybrid"]["auroc"] - results["3_gnn"]["auroc"],
    }
    results["_setup"] = {"n_test_pos": len(test_pos), "n_test_neg": len(hard_test),
                         "n_train_pos": len(train_pos), "negatives": "hard (topology-matched)",
                         "leak_free_profiles": True}
    return results, scorer_full, G_train, profiles, dominant


if __name__ == "__main__":
    import json
    from graph_build import load
    G, edge_types, *_ = load()
    res, scorer, G_train, profiles, dominant = run_stage3_ladder(G, edge_types)
    printable = {k: v for k, v in res.items() if not k.startswith("_")}
    print(json.dumps(printable, indent=2))
    print("\nDeltas:", json.dumps(res["_deltas"], indent=2))
