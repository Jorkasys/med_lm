"""
Stage 3 — Type-aware graph completion (E-hat).

We predict missing edges of the incomplete graph and attach a probability p(u,v)
to each. The scientific question (plan, 3.3) is NOT "beat SOTA GNN on DrugBank" but:
    does effect-type structure add predictive signal beyond pure topology,
    while staying interpretable?

Method: hand-crafted features + a calibrated classifier (logistic regression and
gradient boosting). Two feature sets are compared in an ablation:
    structural  : common neighbours, Jaccard, Adamic-Adar, resource allocation,
                  preferential attachment, endpoint (log-)degrees
    + typed     : shared dominant pharmacodynamic effect, size / Jaccard of shared
                  effect profiles, strength of the strongest shared effect motif

Evaluation follows a held-out-edge protocol: a fraction of observed edges is
removed, features are computed on the *reduced* graph, and the classifier must
rank held-out true edges above sampled non-edges (AUROC, AUPR, precision@k).
"""
from __future__ import annotations

import math
import pickle
import random

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score, average_precision_score
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline

from config import CACHE_DIR, RANDOM_SEED
from negatives import sample_lp_negatives, sample_hard_negatives

STRUCTURAL_FEATURES = [
    "common_neighbors", "jaccard", "adamic_adar", "resource_alloc",
    "pref_attachment_log", "deg_u_log", "deg_v_log", "deg_min_log", "deg_max_log",
]
TYPE_FEATURES = [
    "shared_dominant", "n_shared_effects", "shared_effect_jaccard",
    "max_shared_motif_log",
]


class FeatureExtractor:
    """Computes link-prediction features for arbitrary pairs against a fixed graph
    snapshot (adjacency + degrees + node effect profiles)."""

    def __init__(self, G, node_profiles, dominant):
        self.adj = {n: set(G.neighbors(n)) for n in G.nodes()}
        self.deg = {n: len(s) for n, s in self.adj.items()}
        self.logdeg = {n: math.log(d + 1.0) for n, d in self.deg.items()}
        self.profiles = node_profiles          # node -> {effect: count}
        self.dominant = dominant               # node -> dominant PD effect or None

    def _pair_features(self, u, v):
        au = self.adj.get(u, set())
        av = self.adj.get(v, set())
        cn = au & av
        union = au | av
        n_cn = len(cn)
        jacc = n_cn / len(union) if union else 0.0
        aa = sum(1.0 / math.log(self.deg[w] + 1.0) for w in cn if self.deg[w] > 1)
        ra = sum(1.0 / self.deg[w] for w in cn if self.deg[w] > 0)
        du, dv = self.deg.get(u, 0), self.deg.get(v, 0)
        pa_log = math.log((du * dv) + 1.0)

        # type features
        pu = self.profiles.get(u, {})
        pv = self.profiles.get(v, {})
        ku, kv = set(pu), set(pv)
        shared = ku & kv
        shared_union = ku | kv
        shared_jacc = len(shared) / len(shared_union) if shared_union else 0.0
        dom_u, dom_v = self.dominant.get(u), self.dominant.get(v)
        shared_dom = 1.0 if (dom_u is not None and dom_u == dom_v) else 0.0
        max_motif = max((min(pu[e], pv[e]) for e in shared), default=0)

        return {
            "common_neighbors": n_cn,
            "jaccard": jacc,
            "adamic_adar": aa,
            "resource_alloc": ra,
            "pref_attachment_log": pa_log,
            "deg_u_log": self.logdeg.get(u, 0.0),
            "deg_v_log": self.logdeg.get(v, 0.0),
            "deg_min_log": math.log(min(du, dv) + 1.0),
            "deg_max_log": math.log(max(du, dv) + 1.0),
            "shared_dominant": shared_dom,
            "n_shared_effects": float(len(shared)),
            "shared_effect_jaccard": shared_jacc,
            "max_shared_motif_log": math.log(max_motif + 1.0),
        }

    def matrix(self, pairs, feature_names):
        X = np.empty((len(pairs), len(feature_names)), dtype=float)
        for i, (u, v) in enumerate(pairs):
            f = self._pair_features(u, v)
            for j, name in enumerate(feature_names):
                X[i, j] = f[name]
        return X


def _precision_at_k(y_true, scores, ks=(50, 100, 500, 1000)):
    order = np.argsort(-scores)
    out = {}
    for k in ks:
        k = min(k, len(order))
        out[f"P@{k}"] = float(np.mean(y_true[order[:k]]))
    return out


def run_link_prediction(G, node_profiles, dominant,
                        test_frac=0.15, neg_ratio=1.0,
                        max_test_pos=15000, max_train_pos=30000,
                        seed=RANDOM_SEED, neg_strategy="degree_matched",
                        edge_types_ref=None):
    """Held-out-edge link-prediction experiment with a with/without-types ablation.
    Returns a results dict and a trained (extractor, model, feature_names) bundle
    fit on the FULL graph for downstream scoring of U.

    The whole edge set defines the held-out split, but the classifier is trained on
    a capped subsample of training positives/negatives (`max_train_pos`) — more than
    enough for these low-dimensional feature sets and keeps feature computation on a
    dense 191k-edge graph tractable."""
    rng = random.Random(seed)
    edges = [tuple(e) for e in G.edges()]
    rng.shuffle(edges)

    n_test = min(int(len(edges) * test_frac), max_test_pos)
    test_pos = edges[:n_test]
    train_pos_full = edges[n_test:]                       # excluded from graph
    train_pos = train_pos_full[:max_train_pos]            # subsample for fitting

    # reduced graph for feature computation (no leakage of held-out positives)
    import networkx as nx
    G_train = nx.Graph()
    G_train.add_nodes_from(G.nodes())
    G_train.add_edges_from(train_pos_full)

    n_train_neg = int(len(train_pos) * neg_ratio)
    n_test_neg = int(n_test * neg_ratio)

    train_neg = sample_lp_negatives(G, n_train_neg, strategy=neg_strategy, seed=seed)
    test_neg = sample_lp_negatives(G, n_test_neg, strategy=neg_strategy, seed=seed + 1,
                                   avoid=set(frozenset(p) for p in train_neg))

    # LEAKAGE FIX: typed features must be derived from the REDUCED graph, otherwise a
    # held-out edge still contributes to its endpoints' effect profiles and the typed
    # ablation is optimistically biased. (The deployable scorer below legitimately uses
    # full-graph profiles, since at deploy time all observed edges are known.)
    from graph_build import profiles_from_graph
    train_profiles, train_dominant = profiles_from_graph(G_train, edge_types_ref) \
        if edge_types_ref is not None else (node_profiles, dominant)
    fe = FeatureExtractor(G_train, train_profiles, train_dominant)

    def build_xy(pos, neg, feats):
        pairs = list(pos) + list(neg)
        y = np.array([1] * len(pos) + [0] * len(neg))
        X = fe.matrix(pairs, feats)
        return X, y, pairs

    # min endpoint degree (on the reduced graph) of every test pair, for stratification
    test_pairs_all = list(test_pos) + list(test_neg)
    test_mindeg = np.array([min(fe.deg.get(u, 0), fe.deg.get(v, 0))
                            for (u, v) in test_pairs_all])

    results = {}
    test_proba = {}          # setting|model -> proba on test set (aligned to test_pairs_all)
    yte_ref = None
    for setting, feats in [("structural", STRUCTURAL_FEATURES),
                           ("structural+typed", STRUCTURAL_FEATURES + TYPE_FEATURES)]:
        Xtr, ytr, _ = build_xy(train_pos, train_neg, feats)
        Xte, yte, _ = build_xy(test_pos, test_neg, feats)
        yte_ref = yte

        models = {
            "logreg": make_pipeline(StandardScaler(),
                                    LogisticRegression(max_iter=1000, C=1.0)),
            "gbdt": HistGradientBoostingClassifier(
                max_iter=300, learning_rate=0.08, max_depth=4,
                random_state=seed, l2_regularization=1.0),
        }
        for mname, model in models.items():
            model.fit(Xtr, ytr)
            proba = model.predict_proba(Xte)[:, 1]
            test_proba[f"{setting}|{mname}"] = proba
            res = {
                "auroc": float(roc_auc_score(yte, proba)),
                "aupr": float(average_precision_score(yte, proba)),
                "n_test_pos": int(yte.sum()),
                "n_test_neg": int((1 - yte).sum()),
            }
            res.update(_precision_at_k(yte, proba))
            results[f"{setting}|{mname}"] = res

    # --- HARD-NEGATIVE link prediction: the discriminating regime --------------
    # Train AND test against topology-matched hard negatives (unconnected pairs
    # sharing many neighbours). Here common-neighbour count no longer separates the
    # classes, so this is the honest test of whether ANY signal — and in particular
    # effect-type semantics — recovers missing edges among plausible pairs.
    hard_all = sample_hard_negatives(G, 2 * n_test, seed=seed + 3,
                                     avoid=set(frozenset(p) for p in train_neg))
    n_hard_test = min(n_test, len(hard_all) // 2)
    hard_test = hard_all[:n_hard_test]
    hard_train = hard_all[n_hard_test:]
    for setting, feats in [("structural", STRUCTURAL_FEATURES),
                           ("structural+typed", STRUCTURAL_FEATURES + TYPE_FEATURES)]:
        Xtr, ytr, _ = build_xy(train_pos, hard_train, feats)
        model = HistGradientBoostingClassifier(
            max_iter=300, learning_rate=0.08, max_depth=4,
            random_state=seed, l2_regularization=1.0).fit(Xtr, ytr)
        Xte_h, yte_h, _ = build_xy(test_pos, hard_test, feats)
        proba = model.predict_proba(Xte_h)[:, 1]
        res = {
            "auroc": float(roc_auc_score(yte_h, proba)),
            "aupr": float(average_precision_score(yte_h, proba)),
            "n_test_pos": int(yte_h.sum()),
            "n_test_neg": int((1 - yte_h).sum()),
        }
        res.update(_precision_at_k(yte_h, proba))
        results[f"HARD|{setting}|gbdt"] = res
    results["_hard_negative_delta"] = {
        "aupr_gain_typed": results["HARD|structural+typed|gbdt"]["aupr"]
                           - results["HARD|structural|gbdt"]["aupr"],
        "auroc_gain_typed": results["HARD|structural+typed|gbdt"]["auroc"]
                            - results["HARD|structural|gbdt"]["auroc"],
    }

    # --- degree-stratified evaluation (cold-start hypothesis, plan Argument 2) ---
    # Type semantics should matter most where topology is weak: low-degree endpoints.
    edges_q = np.quantile(test_mindeg, [0.25, 0.5, 0.75])
    buckets = [
        ("cold (min-deg <=Q1)", test_mindeg <= edges_q[0]),
        ("low (Q1-Q2)",  (test_mindeg > edges_q[0]) & (test_mindeg <= edges_q[1])),
        ("mid (Q2-Q3)",  (test_mindeg > edges_q[1]) & (test_mindeg <= edges_q[2])),
        ("high (>Q3)",   test_mindeg > edges_q[2]),
    ]
    strat = {}
    for bname, mask in buckets:
        if mask.sum() < 20 or yte_ref[mask].sum() == 0:
            continue
        row = {"n": int(mask.sum()),
               "median_min_degree": float(np.median(test_mindeg[mask]))}
        for setting in ("structural", "structural+typed"):
            p = test_proba[f"{setting}|gbdt"][mask]
            row[f"aupr_{setting}"] = float(average_precision_score(yte_ref[mask], p))
        row["typed_lift"] = row["aupr_structural+typed"] - row["aupr_structural"]
        strat[bname] = row
    results["_degree_stratified"] = strat

    # feature importance (permutation-free proxy: standardised logreg coefs on full set)
    Xtr_full, ytr_full, _ = build_xy(train_pos, train_neg,
                                     STRUCTURAL_FEATURES + TYPE_FEATURES)
    lr = make_pipeline(StandardScaler(),
                       LogisticRegression(max_iter=1000)).fit(Xtr_full, ytr_full)
    coefs = lr.named_steps["logisticregression"].coef_[0]
    importance = dict(sorted(
        zip(STRUCTURAL_FEATURES + TYPE_FEATURES, coefs.tolist()),
        key=lambda kv: -abs(kv[1])))

    # --- train the deployable scorer on the FULL graph (best model) ---
    # Fit on a capped subsample of edges (features computed against the full G so
    # the scorer can score any U pair at deploy time). The negatives here are HARD
    # (topology-matched): at deployment the pairs the verifier must judge are
    # exactly plausible-looking U pairs, not random ones, so a scorer trained on
    # easy negatives is useless there (it cannot separate true edges from plausible
    # non-edges). This choice is what makes E-hat contribute at verification time.
    all_feats = STRUCTURAL_FEATURES + TYPE_FEATURES
    fe_full = FeatureExtractor(G, node_profiles, dominant)
    scorer_pos = edges[:max(max_train_pos, 40000)]
    scorer_neg = sample_hard_negatives(G, len(scorer_pos), seed=seed + 7)
    Xall = fe_full.matrix(list(scorer_pos) + list(scorer_neg), all_feats)
    yall = np.array([1] * len(scorer_pos) + [0] * len(scorer_neg))
    scorer = HistGradientBoostingClassifier(
        max_iter=300, learning_rate=0.08, max_depth=4,
        random_state=seed, l2_regularization=1.0).fit(Xall, yall)

    bundle = {"model": scorer, "features": all_feats}
    results["_ablation_delta"] = {
        "aupr_gain_logreg": results["structural+typed|logreg"]["aupr"]
                            - results["structural|logreg"]["aupr"],
        "aupr_gain_gbdt": results["structural+typed|gbdt"]["aupr"]
                          - results["structural|gbdt"]["aupr"],
        "auroc_gain_gbdt": results["structural+typed|gbdt"]["auroc"]
                           - results["structural|gbdt"]["auroc"],
    }
    results["_feature_importance"] = importance
    return results, bundle


class Scorer:
    """Deployable link scorer: a trained model + a feature extractor over a graph
    snapshot. Rebuilt from the cached graph so nothing graph-sized is pickled."""

    def __init__(self, model, features, extractor):
        self.model = model
        self.features = features
        self.extractor = extractor

    def score(self, pairs):
        pairs = list(pairs)
        if not pairs:
            return np.array([])
        X = self.extractor.matrix(pairs, self.features)
        return self.model.predict_proba(X)[:, 1]


def build_scorer(bundle, G, node_profiles, dominant):
    """Wrap a saved {model, features} bundle with a fresh extractor over G."""
    fe = FeatureExtractor(G, node_profiles, dominant)
    return Scorer(bundle["model"], bundle["features"], fe)


def score_pairs(scorer, pairs):
    """Probability that each (u,v) pair is a (missing) edge."""
    return scorer.score(pairs)


# Calibrated beliefs on non-observed pairs are clipped to this range. Isotonic
# regression is a step function that saturates at exactly 0 / 1 in its outer bins
# (a finite-sample artefact); clipping keeps every predicted edge strictly below the
# observed-edge belief (0.97), so a completion can never outrank an observation in
# the risk-coverage ordering, and never claims certainty.
BELIEF_CLIP = (0.02, 0.95)


class CalibratedBelief:
    """Calibrated P(interaction) for non-observed pairs over a given working graph.
    Wraps a link scorer with an isotonic calibrator."""

    def __init__(self, scorer, calibrator, clip=BELIEF_CLIP):
        self.scorer = scorer
        self.calibrator = calibrator
        self.clip = clip
        self.train_pairs = set()     # pairs used to fit/calibrate (for leakage checks)

    def __call__(self, pairs):
        from calibration import apply_calibrator
        raw = self.scorer.score(pairs)
        p = apply_calibrator(self.calibrator, raw)
        if self.clip is not None:
            p = np.clip(p, self.clip[0], self.clip[1])
        return p


def build_calibrated_belief(G_work, node_profiles, dominant, bundle,
                            n_calib=4000, seed=RANDOM_SEED, avoid=None):
    """Wrap the cached deployable scorer (trained on the FULL graph) with a
    calibrator fit on `G_work`. Intended for the online assistant / demo, where
    G_work IS the full observed graph. For held-out experiments use
    `build_split_belief`, which trains on the working graph only."""
    from calibration import fit_calibrator
    from negatives import sample_hard_negatives
    import random as _random

    scorer = build_scorer(bundle, G_work, node_profiles, dominant)
    edges = [tuple(e) for e in G_work.edges()]
    rng = _random.Random(seed)
    rng.shuffle(edges)
    pos = edges[:n_calib]
    neg = sample_hard_negatives(G_work, n_calib, seed=seed + 5, avoid=avoid)
    calib_pairs = list(pos) + list(neg)
    y = np.array([1] * len(pos) + [0] * len(neg))
    raw = scorer.score(calib_pairs)
    calibrator = fit_calibrator(raw, y)
    return CalibratedBelief(scorer, calibrator)


def _default_gbdt(seed):
    return HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08, max_depth=4,
                                          random_state=seed, l2_regularization=1.0)


def build_split_belief(G_work, edge_types, avoid=None, n_train=20000, n_calib=4000,
                       seed=RANDOM_SEED, features=None, clip=BELIEF_CLIP,
                       model_factory=None):
    """Leak-free calibrated belief for ONE working split (audit protocol, Sept 2026).

    Everything the belief learns from is derived from `G_work` alone, and every pair
    in `avoid` (the evaluation pairs) is excluded from training and calibration:

      1. `n_calib` edges are removed from G_work -> G_fit. The scorer is trained on
         G_fit edges vs hard negatives sampled on G_fit (features and effect-type
         profiles computed on G_fit; `avoid` and the removed edges excluded).
      2. The calibrator is fit on the REMOVED edges — true interactions that are
         absent from G_fit, i.e. exactly the regime of a held-out edge at evaluation
         time — vs fresh hard negatives disjoint from everything above.
      3. At deployment the same model scores pairs with features computed on the
         full working graph G_work (all observed edges are legitimately known).

    Compared with the earlier design (one scorer trained on the FULL graph, with
    hard negatives drawn from a ~17k-pair deterministic universe), this removes the
    pair-level overlap between the scorer's training set and the evaluation set on
    both classes."""
    import random as _random
    import networkx as nx
    from calibration import fit_calibrator
    from negatives import sample_hard_negatives
    from graph_build import profiles_from_graph

    avoid = set(avoid or ())
    feats = list(features or (STRUCTURAL_FEATURES + TYPE_FEATURES))
    rng = _random.Random(seed)
    edges = [tuple(e) for e in G_work.edges()]
    rng.shuffle(edges)
    cal_pos = edges[:n_calib]
    cal_set = set(frozenset(e) for e in cal_pos)
    train_pos = edges[n_calib:n_calib + n_train]

    G_fit = nx.Graph()
    G_fit.add_nodes_from(G_work.nodes())
    G_fit.add_edges_from(e for e in edges if frozenset(e) not in cal_set)
    prof_fit, dom_fit = profiles_from_graph(G_fit, edge_types)
    fe_fit = FeatureExtractor(G_fit, prof_fit, dom_fit)

    train_neg = sample_hard_negatives(G_fit, len(train_pos), seed=seed + 7,
                                      avoid=avoid | cal_set)
    X = fe_fit.matrix(list(train_pos) + list(train_neg), feats)
    y = np.array([1] * len(train_pos) + [0] * len(train_neg))
    model = (model_factory or _default_gbdt)(seed).fit(X, y)

    used = avoid | cal_set | set(frozenset(p) for p in train_neg)
    cal_neg = sample_hard_negatives(G_fit, n_calib, seed=seed + 5, avoid=used)
    raw = model.predict_proba(fe_fit.matrix(list(cal_pos) + list(cal_neg), feats))[:, 1]
    y_cal = np.array([1] * len(cal_pos) + [0] * len(cal_neg))
    calibrator = fit_calibrator(raw, y_cal)

    prof_w, dom_w = profiles_from_graph(G_work, edge_types)
    scorer = Scorer(model, feats, FeatureExtractor(G_work, prof_w, dom_w))
    belief = CalibratedBelief(scorer, calibrator, clip=clip)
    belief.train_pairs = (set(frozenset(p) for p in train_pos) | cal_set
                          | set(frozenset(p) for p in train_neg)
                          | set(frozenset(p) for p in cal_neg))
    belief.n_train_neg = len(train_neg)
    belief.n_cal_neg = len(cal_neg)
    return belief


def save_bundle(bundle, results):
    with open(CACHE_DIR / "lp_model.pkl", "wb") as f:
        pickle.dump(bundle, f)
    with open(CACHE_DIR / "lp_results.pkl", "wb") as f:
        pickle.dump(results, f)


def load_bundle():
    with open(CACHE_DIR / "lp_model.pkl", "rb") as f:
        bundle = pickle.load(f)
    with open(CACHE_DIR / "lp_results.pkl", "rb") as f:
        results = pickle.load(f)
    return bundle, results


if __name__ == "__main__":
    import json
    from graph_build import load
    G, edge_types, stats, degrees, dominant = load()
    with open(CACHE_DIR / "node_effect_profiles.pkl", "rb") as f:
        node_profiles = pickle.load(f)
    results, bundle = run_link_prediction(G, node_profiles, dominant,
                                          edge_types_ref=edge_types)
    save_bundle(bundle, results)
    printable = {k: v for k, v in results.items() if not k.startswith("_")}
    print(json.dumps(printable, indent=2))
    print("\nAblation delta:", json.dumps(results["_ablation_delta"], indent=2))
    print("\nFeature importance (|coef|):")
    for k, v in results["_feature_importance"].items():
        print(f"  {v:+.3f}  {k}")
