"""
Cold-start experiment — an empirical test of the plan's Argument 2.

Section 1.3 of the plan argues that a source is emptiest exactly where risk is
highest: a newly approved drug has almost no recorded interactions, and they only
accumulate over years of post-marketing surveillance. In the plan this is a
rhetorical argument. Here it becomes a measurement.

PROTOCOL. Pick N drugs and delete all but `k` of their edges from the working graph,
simulating a drug at a chosen point on the post-approval timeline (k = 0 is approval
day). Train completion on the remaining warm graph; then predict the deleted edges of
the cold drugs against degree-matched non-partners of the same drugs.

WHAT KNOWLEDGE IS AVAILABLE AT k = 0. A new drug has no interaction records, but its
*pharmacology is characterised before approval* — that it prolongs QT, or is a CYP3A4
inhibitor, is known from its label. We model this by supplying the cold drug's
effect-type profile from the full source (`label_profiles=True`) while withholding all
its pairwise interaction records. This is an assumption, and it is exactly the
assumption the typed method needs, so we also report the `label_profiles=False`
control, where the drug is a pure isolate and nothing is knowable.

EXPECTED AND OBSERVED. Structural features are computed from a node's neighbourhood,
so at k = 0 they are identically zero and prediction collapses to chance — the
purely topological approach has nothing to say precisely in the highest-risk regime.
Type semantics survive, because they do not require the drug to have any recorded
partner. This is the strongest available argument for Contribution 2.
"""
from __future__ import annotations

import random
from collections import defaultdict

import numpy as np
import networkx as nx
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score, average_precision_score

from config import RANDOM_SEED
from link_prediction import FeatureExtractor, STRUCTURAL_FEATURES, TYPE_FEATURES
from graph_build import profiles_from_graph
from gnn import train_gnn, choose_top_effects
from negatives import sample_hard_negatives


def pick_cold_drugs(G, n_cold=150, min_degree=20, max_degree=400, seed=RANDOM_SEED):
    """Candidate 'new' drugs: enough true partners to evaluate, not mega-hubs."""
    cand = [n for n in G.nodes() if min_degree <= G.degree(n) <= max_degree]
    rng = random.Random(seed)
    rng.shuffle(cand)
    return cand[:n_cold]


def sample_cold_negatives(G_full, cold_nodes, true_partners, seed=RANDOM_SEED):
    """For each cold drug, sample non-partners degree-matched to its true partners,
    so difficulty is comparable and a model cannot win by 'pair it with a hub'."""
    rng = random.Random(seed)
    nodes = list(G_full.nodes())
    deg = {n: G_full.degree(n) for n in nodes}
    by_deg = sorted(nodes, key=lambda n: deg[n])
    pos_of = {n: i for i, n in enumerate(by_deg)}
    negs = []
    for c in cold_nodes:
        nbrs = set(G_full.neighbors(c))
        used = set()
        for p in true_partners[c]:
            target = pos_of[p]
            for _ in range(60):
                j = min(len(by_deg) - 1, max(0, target + rng.randint(-40, 40)))
                cand = by_deg[j]
                if cand != c and cand not in nbrs and cand not in used:
                    used.add(cand)
                    negs.append((c, cand))
                    break
    return negs


def build_cold_graph(G, cold_nodes, k, seed=RANDOM_SEED):
    """Remove all but `k` edges of each cold drug. Returns (G_cold, removed_by_node)."""
    rng = random.Random(seed)
    G_cold = G.copy()
    removed = defaultdict(list)
    for c in cold_nodes:
        nbrs = list(G.neighbors(c))
        rng.shuffle(nbrs)
        keep = set(nbrs[:k])
        for nb in nbrs:
            if nb in keep:
                continue
            if G_cold.has_edge(c, nb):
                G_cold.remove_edge(c, nb)
                removed[c].append(nb)
    return G_cold, removed


def _gbdt(seed):
    return HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08,
                                          max_depth=4, random_state=seed,
                                          l2_regularization=1.0)


def _cap(pairs_by_node, cap, seed):
    """Cap positives per cold drug so high-degree drugs cannot dominate the metric."""
    rng = random.Random(seed)
    out = {}
    for c, ps in pairs_by_node.items():
        ps = list(ps)
        rng.shuffle(ps)
        out[c] = ps[:cap]
    return out


def run_coldstart(G, edge_types, budgets=(0, 1, 3, 10), n_cold=300, per_drug_cap=40,
                  seed=RANDOM_SEED, gnn_epochs=180,
                  include_no_label_control=True, verbose=True):
    """
    Design note (important). A model fitted on warm pairs cannot simply be applied to
    cold pairs: one endpoint having degree ~0 is a severe covariate shift, and the
    fitted function is undefined there (empirically it scores at or below chance).
    That would measure distribution shift, not cold-start predictability.

    So we train FOR the cold regime: the cold drugs are split into a disjoint fit set
    and evaluation set, BOTH masked in the working graph. The model is fitted on
    (cold-fit drug, partner) pairs and evaluated on (cold-eval drug, partner) pairs, so
    train and test share the same regime and no cold-eval edge is ever seen.
    """
    rows = []
    nodes = list(G.nodes())
    full_profiles, _ = profiles_from_graph(G, edge_types)
    cold_all = pick_cold_drugs(G, n_cold=n_cold, seed=seed)
    half = len(cold_all) // 2
    cold_fit, cold_eval_pool = cold_all[:half], cold_all[half:]

    for k in budgets:
        G_cold, removed = build_cold_graph(G, cold_all, k, seed=seed)

        def make_pairs(cold_subset, tag_seed):
            tp = {c: removed[c] for c in cold_subset if removed[c]}
            tp = _cap(tp, per_drug_cap, seed + tag_seed)
            drugs = [c for c in cold_subset if tp.get(c)]
            pos = [(c, p) for c in drugs for p in tp[c]]
            neg = sample_cold_negatives(G, drugs, tp, seed=seed + tag_seed)
            return pos, neg, drugs

        fit_pos, fit_neg, _ = make_pairs(cold_fit, 11)
        ev_pos, ev_neg, ev_drugs = make_pairs(cold_eval_pool, 21)
        y_fit = np.array([1] * len(fit_pos) + [0] * len(fit_neg))
        y_ev = np.array([1] * len(ev_pos) + [0] * len(ev_neg))
        fit_pairs, ev_pairs = fit_pos + fit_neg, ev_pos + ev_neg

        variants = [("label", True)] + ([("no_label", False)]
                                        if (include_no_label_control and k == 0) else [])
        for vname, use_label in variants:
            profiles, dominant = profiles_from_graph(G_cold, edge_types)
            if use_label:
                for c in cold_all:
                    profiles[c] = dict(full_profiles.get(c, {}))
                    dominant[c] = (max(profiles[c], key=profiles[c].get)
                                   if profiles[c] else None)
            fe = FeatureExtractor(G_cold, profiles, dominant)

            row = {"budget_k": k, "profile": vname, "n_eval_pos": len(ev_pos),
                   "n_eval_neg": len(ev_neg), "n_cold_eval_drugs": len(ev_drugs)}
            for name, feats in [("structural", STRUCTURAL_FEATURES),
                                ("typed", STRUCTURAL_FEATURES + TYPE_FEATURES)]:
                m = _gbdt(seed).fit(fe.matrix(fit_pairs, feats), y_fit)
                p = m.predict_proba(fe.matrix(ev_pairs, feats))[:, 1]
                row[f"{name}_auroc"] = float(roc_auc_score(y_ev, p))
                row[f"{name}_aupr"] = float(average_precision_score(y_ev, p))

            sc = train_gnn(nodes, G_cold, profiles, edge_types, fit_pos, fit_neg,
                           epochs=gnn_epochs, top_effects=choose_top_effects(profiles),
                           seed=seed, verbose=False)
            pg = sc.score(ev_pairs)
            row["gnn_auroc"] = float(roc_auc_score(y_ev, pg))
            row["gnn_aupr"] = float(average_precision_score(y_ev, pg))
            rows.append(row)
            if verbose:
                print(f"  k={k:<3d} [{vname:8s}] struct={row['structural_auroc']:.3f} "
                      f"typed={row['typed_auroc']:.3f} gnn={row['gnn_auroc']:.3f} "
                      f"(eval pos={len(ev_pos)}, cold drugs={len(ev_drugs)})")
    return rows


if __name__ == "__main__":
    from graph_build import load
    G, edge_types, *_ = load()
    rows = run_coldstart(G, edge_types)
    import pandas as pd
    print(pd.DataFrame(rows).round(4).to_string(index=False))
