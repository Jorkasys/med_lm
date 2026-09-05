"""
End-to-end pipeline: runs every computable stage and writes all paper artifacts
(tables as CSV/JSON, figures as PNG) into artifacts/.

    python pipeline.py            # full run (build graph if needed, LP, verify, ablation)
    python pipeline.py --fast     # smaller samples for a quick pass
    python pipeline.py --skip-lp  # reuse the cached deployable link-prediction bundle

Evaluation protocol (audit, Sept 2026)
  * Every held-out experiment builds its OWN completion belief with
    `link_prediction.build_split_belief`: trained and calibrated on the working
    graph only, with every evaluated pair excluded from training/calibration.
    The cached full-graph scorer (`lp_model.pkl`) is used only by the online
    assistant / demo, where the working graph is the full observed graph.
  * Hard negatives come from the randomised topology-matched sampler
    (`negatives.sample_hard_negatives`), so train / calibration / evaluation pools
    are disjoint.
  * Headline metrics are reported twice: over all claims and over the
    non-trivial U-pair subset (held-out true edges + negatives), because the
    observed-edge claims are answered correctly by construction by both systems.
  * The abstention band is selected on a separate dev split for a risk budget
    over the NON-TRIVIAL claims and then held fixed for every downstream stage.

Artifacts produced
  tables/graph_stats.json, tables/effect_distribution.csv
  tables/extraction_coverage.json, tables/extraction_validation.json,
  tables/extraction_manual_sample.csv, tables/extraction_role_mismatches.csv
  tables/link_prediction.csv, tables/lp_degree_stratified.csv
  tables/operating_points.csv
  tables/verification_summary.csv, tables/per_kind_verdicts.csv
  tables/calibration.json, tables/hard_negative_difficulty.json,
  tables/epistemic_negatives_check.json
  tables/ablation.csv, tables/multiseed_verification.csv, tables/belief_separation.json
  tables/extraction_robustness.csv, tables/extraction_robustness_summary.json
  tables/cost_sensitivity.csv, tables/llm_free_text_eval.csv, ...
  figures/*.png
"""
from __future__ import annotations

import json
import pickle
import argparse
import random

import numpy as np
import pandas as pd
import networkx as nx
import matplotlib.pyplot as plt

import config
from config import CACHE_DIR, TABLE_DIR, FIG_DIR, PALETTE, RANDOM_SEED
config.apply_plot_style()


# --------------------------------------------------------------------------- #
def _load_all():
    from graph_build import load, build_and_cache
    try:
        G, edge_types, stats, degrees, dominant = load()
    except FileNotFoundError:
        G, edge_types, stats, degrees, dominant = build_and_cache()
    with open(CACHE_DIR / "node_effect_profiles.pkl", "rb") as f:
        node_profiles = pickle.load(f)
    return G, edge_types, stats, degrees, dominant, node_profiles


def _claims_of_factory(G):
    from claim_extraction import make_vocab_index, extract_claims, Claim
    vocab = make_vocab_index(list(G.nodes()))
    def claims_of(it):
        cs = extract_claims(it.text, vocab)
        return cs[0] if cs else Claim(it.drug_a, it.drug_b, it.effect,
                                      it.direction, it.claim_polarity, it.text)
    return claims_of


# --------------------------------------------------------------------------- #
def stage_graph(stats, degrees, edge_types):
    with open(TABLE_DIR / "graph_stats.json", "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in stats.items()
                   if k not in ("top_effects", "category_distribution")},
                  f, indent=2, default=str)

    # effect distribution table
    eff = pd.Series(stats["top_effects"]).sort_values(ascending=False)
    eff.to_csv(TABLE_DIR / "effect_distribution.csv", header=["count"])

    # Figure: effect-type distribution (top 18)
    top = eff.head(18)[::-1]
    fig, ax = plt.subplots(figsize=(7.5, 6))
    ax.barh(top.index.str.replace("_", " "), top.values, color=PALETTE["unknown"])
    ax.set_title("Extracted effect types (τ) — top 18 by frequency")
    ax.set_xlabel("number of typed interaction statements")
    fig.savefig(FIG_DIR / "fig_effect_types.png"); plt.close(fig)

    # Figure: category pie
    cats = {k: v for k, v in stats["category_distribution"].items() if k}
    fig, ax = plt.subplots(figsize=(5.5, 5.5))
    colors = [PALETTE["unknown"], PALETTE["gold"], PALETTE["refuted"],
              PALETTE["confirmed"], PALETTE["accent"]]
    ax.pie(list(cats.values()), labels=[c.replace("_", " ") for c in cats],
           autopct="%1.0f%%", colors=colors, startangle=90,
           wedgeprops=dict(width=0.45, edgecolor="white"))
    ax.set_title("Interaction statements by effect category")
    fig.savefig(FIG_DIR / "fig_effect_categories.png"); plt.close(fig)

    # Figure: degree distribution (log-log)
    deg = np.array(degrees)
    fig, ax = plt.subplots(figsize=(6.5, 4.5))
    vals, counts = np.unique(deg, return_counts=True)
    ax.scatter(vals, counts, s=10, color=PALETTE["method"], alpha=0.7)
    ax.set_xscale("log"); ax.set_yscale("log")
    ax.set_xlabel("node degree (number of known interactions)")
    ax.set_ylabel("number of drugs")
    ax.set_title(f"Degree distribution — mean {deg.mean():.0f}, max {deg.max()}")
    fig.savefig(FIG_DIR / "fig_degree_distribution.png"); plt.close(fig)

    # Figure: the incompleteness bar (covered vs uncovered pairs, + higher orders)
    fig, ax = plt.subplots(figsize=(7, 4.2))
    labels = ["pairs\n(observed)", "pairs\n(no record)"]
    vals = [stats["E_unique_pairs"], stats["uncovered_pairs"]]
    ax.bar(labels, vals, color=[PALETTE["confirmed"], PALETTE["grey"]])
    ax.set_ylabel("number of drug pairs")
    ax.set_title("Structural incompleteness: only "
                 f"{stats['covered_pct']:.1f}% of pairs have any record")
    for i, v in enumerate(vals):
        ax.text(i, v, f"{v:,}", ha="center", va="bottom", fontsize=10)
    ax.set_ylim(0, max(vals) * 1.15)
    fig.savefig(FIG_DIR / "fig_incompleteness.png"); plt.close(fig)
    print("  [graph] stats + 4 figures written")


# --------------------------------------------------------------------------- #
def stage_effect_validation(edge_types):
    """Report τ/δ extraction coverage AND an automatic correctness audit."""
    total = sum(len(v) for v in edge_types.values())
    parsed = sum(1 for v in edge_types.values() for s in v if s["template"] != "unparsed")
    row = {"total_statements": total, "parsed": parsed,
           "coverage": parsed / total}
    with open(TABLE_DIR / "extraction_coverage.json", "w") as f:
        json.dump(row, f, indent=2)

    from effect_types import validate_extraction
    from config import INTERACTIONS_CSV
    df = pd.read_csv(INTERACTIONS_CSV)
    summary, sample, mismatches = validate_extraction(df, sample_n=300)
    with open(TABLE_DIR / "extraction_validation.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    sample.to_csv(TABLE_DIR / "extraction_manual_sample.csv", index=False)
    mismatches.to_csv(TABLE_DIR / "extraction_role_mismatches.csv", index=False)
    print(f"  [extract] coverage {row['coverage']:.4f}; roles match drug columns "
          f"{summary['roles_match_drug_columns']:.4f}; direction word present "
          f"{summary['direction_word_present']:.4f}")


# --------------------------------------------------------------------------- #
def stage_link_prediction(G, node_profiles, dominant, fast=False):
    from link_prediction import run_link_prediction, save_bundle
    kw = dict(max_test_pos=6000, max_train_pos=12000) if fast else {}
    results, bundle = run_link_prediction(G, node_profiles, dominant, **kw)
    save_bundle(bundle, results)
    write_lp_artifacts(results)
    print("  [LP] table + figure written")
    return bundle, results


def write_lp_artifacts(results):
    rows = []
    for key, r in results.items():
        if key.startswith("_"):
            continue
        setting = key
        rows.append({"experiment": setting, "auroc": r["auroc"], "aupr": r["aupr"],
                     "P@100": r.get("P@100"), "P@1000": r.get("P@1000")})
    pd.DataFrame(rows).to_csv(TABLE_DIR / "link_prediction.csv", index=False)

    # degree-stratified
    strat = results.get("_degree_stratified", {})
    if strat:
        srows = [{"bucket": k, **v} for k, v in strat.items()]
        pd.DataFrame(srows).to_csv(TABLE_DIR / "lp_degree_stratified.csv", index=False)

    with open(TABLE_DIR / "lp_ablation_delta.json", "w") as f:
        json.dump({"ablation_delta": results["_ablation_delta"],
                   "hard_negative_delta": results.get("_hard_negative_delta"),
                   "feature_importance": results["_feature_importance"]},
                  f, indent=2)

    # Figure: easy vs hard negatives, structural vs typed
    fig, ax = plt.subplots(figsize=(7, 4.5))
    groups = ["structural|gbdt", "structural+typed|gbdt",
              "HARD|structural|gbdt", "HARD|structural+typed|gbdt"]
    labels = ["struct\n(easy neg)", "+typed\n(easy neg)",
              "struct\n(hard neg)", "+typed\n(hard neg)"]
    aurocs = [results[g]["auroc"] for g in groups]
    auprs = [results[g]["aupr"] for g in groups]
    x = np.arange(len(groups)); w = 0.38
    ax.bar(x - w/2, aurocs, w, label="AUROC", color=PALETTE["method"])
    ax.bar(x + w/2, auprs, w, label="AUPR", color=PALETTE["gold"])
    ax.axhline(0.5, ls="--", color=PALETTE["grey"], lw=1)
    ax.set_xticks(x); ax.set_xticklabels(labels, fontsize=9)
    ax.set_ylim(0, 1.05); ax.legend()
    ax.set_title("Link prediction: evaluation difficulty & type-feature lift")
    fig.savefig(FIG_DIR / "fig_link_prediction.png"); plt.close(fig)


# --------------------------------------------------------------------------- #
def _build_working_split(G, edge_types, n_held=3000, seed=RANDOM_SEED):
    edges = [tuple(e) for e in G.edges()]
    random.Random(seed).shuffle(edges)
    held = edges[:n_held]
    held_set = set(frozenset(e) for e in held)
    G_work = nx.Graph(); G_work.add_nodes_from(G.nodes())
    G_work.add_edges_from(e for e in edges if frozenset(e) not in held_set)
    et_work = {k: v for k, v in edge_types.items() if k not in held_set}
    held_eff = {frozenset(e): (edge_types[frozenset(e)][0]["effect"],
                               edge_types[frozenset(e)][0]["direction"]) for e in held}
    return G_work, et_work, held, held_eff


def build_eval_split(G, edge_types, n_each, seed=RANDOM_SEED, n_held=3000):
    """The headline working split + its eval set, built once and shared."""
    from eval_set import build_eval_set
    G_work, et_work, held, held_eff = _build_working_split(G, edge_types, n_held, seed)
    items = build_eval_set(G, et_work, held, held_eff,
                           n_in_source=n_each, n_heldout=min(n_each, len(held)),
                           n_negative=n_each, seed=seed)
    return {"G_work": G_work, "et_work": et_work, "held": held, "held_eff": held_eff,
            "items": items}


def choose_operating_band(G, edge_types, avoid=None, targets=(0.01, 0.05, 0.10),
                          seed=4242, n_train=20000):
    """Select abstention bands on a DEV split (disjoint from the eval split) for a
    set of clinician risk budgets, both over all dev claims and over the
    non-trivial U-pair claims. The default operating band is the U-only band for
    the 5% budget (the conservative choice: observed-edge claims are answered
    correctly by construction and would otherwise dilute the risk).
    Returns (rows, default_band)."""
    from eval_set import build_eval_set, pairs_of
    from abstention_policy import select_band
    from link_prediction import build_split_belief
    Gw, etw, held, heff = _build_working_split(G, edge_types, n_held=3000, seed=seed)
    items = build_eval_set(G, etw, held, heff, n_in_source=1500, n_heldout=1500,
                           n_negative=1500, seed=seed)
    avoid = set(avoid or ()) | pairs_of(items)
    belief = build_split_belief(Gw, edge_types, avoid=avoid, seed=seed, n_train=n_train)
    p_dev = np.array([0.97 if Gw.has_edge(it.drug_a, it.drug_b)
                      else belief([(it.drug_a, it.drug_b)])[0] for it in items])
    truth = np.array([it.interaction_exists for it in items])
    u_mask = np.array([not it.source_knows for it in items])
    rows, default_band = [], (0.2, 0.8)
    for variant, mask in (("all_claims", np.ones(len(items), bool)), ("U_only", u_mask)):
        for t in targets:
            lo, hi, cov, risk = select_band(p_dev[mask], truth[mask], target_risk=t)
            # coverage/risk of that band on the OTHER view, for the table
            other = ~mask if variant == "U_only" else mask
            ans_all = (p_dev <= lo) | (p_dev >= hi)
            cov_all = float(ans_all.mean())
            risk_all = float(1 - ((p_dev[ans_all] >= 0.5) == truth[ans_all]).mean()) if ans_all.any() else float("nan")
            rows.append({"variant": variant, "target_risk": t,
                         "band_lo": round(lo, 3), "band_hi": round(hi, 3),
                         "dev_coverage": round(cov, 3), "dev_risk": round(risk, 3),
                         "dev_coverage_all_claims": round(cov_all, 3),
                         "dev_risk_all_claims": round(risk_all, 3)})
            if variant == "U_only" and abs(t - 0.05) < 1e-9:
                default_band = (lo, hi)
    return rows, default_band


def stage_verification(G, edge_types, split, band=(0.2, 0.8), n_train=20000):
    from eval_set import pairs_of
    from ternary_verifier import TernaryVerifier
    from baselines import closed_world_verifier
    from abstention_policy import evaluate
    from link_prediction import build_split_belief
    from negatives import build_epistemic_negatives, pair_difficulty, sample_lp_negatives
    from calibration import reliability_curve, expected_calibration_error

    G_work, et_work, held, items = split["G_work"], split["et_work"], split["held"], split["items"]
    eval_pairs = pairs_of(items)
    belief = build_split_belief(G_work, edge_types, avoid=eval_pairs, seed=RANDOM_SEED,
                                n_train=n_train)
    assert not (belief.train_pairs & eval_pairs), \
        "leakage: a queried (non-observed) eval pair was used to fit or calibrate the belief"
    claims_of = _claims_of_factory(G)

    method = TernaryVerifier(G_work, et_work, belief_lp=belief, mode="open_world")
    baseline = closed_world_verifier(G_work, et_work)
    m = evaluate(method, items, claims_of, band=band)
    b = evaluate(baseline, items, claims_of, band=band)

    # summary table (all claims + U-only)
    keys = ["coverage_answered", "selective_accuracy", "abstain_rate", "miss_rate",
            "miss_rate_heldout", "recovered_heldout", "false_positive_rate",
            "mean_safety_cost", "aurc", "risk_at_cov50", "risk_at_cov80",
            "coverage_at_risk05", "coverage_answered_U", "selective_accuracy_U",
            "aurc_U", "coverage_at_risk05_U"]
    summ = pd.DataFrame({"metric": keys,
                         "VERDICT (open-world)": [m[k] for k in keys],
                         "baseline (closed-world)": [b[k] for k in keys]})
    summ.to_csv(TABLE_DIR / "verification_summary.csv", index=False)

    # per-kind verdicts
    pk_rows = []
    for tag, res in [("VERDICT", m), ("baseline", b)]:
        for kind, vc in res["per_kind_verdict"].items():
            pk_rows.append({"system": tag, "item_kind": kind,
                            "confirmed": vc.get("confirmed", 0),
                            "refuted": vc.get("refuted", 0),
                            "unknown": vc.get("unknown", 0)})
    pd.DataFrame(pk_rows).to_csv(TABLE_DIR / "per_kind_verdicts.csv", index=False)

    # difficulty profile of the negative class vs the held-out positives
    neg_pairs = [(it.drug_a, it.drug_b) for it in items if it.kind == "negative"]
    held_pairs = [(it.drug_a, it.drug_b) for it in items if it.kind == "heldout_true"]
    easy = sample_lp_negatives(G_work, len(neg_pairs), strategy="degree_matched", seed=3)
    with open(TABLE_DIR / "hard_negative_difficulty.json", "w") as f:
        json.dump({"heldout_true_edges": pair_difficulty(G_work, held_pairs),
                   "hard_negatives_eval": pair_difficulty(G_work, neg_pairs),
                   "degree_matched_negatives_reference": pair_difficulty(G_work, easy),
                   "note": "common-neighbour counts on the working graph; hard negatives "
                           "are drawn at random among each node's top-50 candidates"},
                  f, indent=2)

    # calibration of the method's belief on eval items (existence question)
    p_all = np.array([belief([(it.drug_a, it.drug_b)])[0]
                      if not G_work.has_edge(it.drug_a, it.drug_b) else 0.97
                      for it in items])
    y_all = np.array([1 if it.interaction_exists else 0 for it in items])
    ece, _ = expected_calibration_error(p_all, y_all, n_bins=12)
    centers, conf, acc, counts = reliability_curve(p_all, y_all, n_bins=12)
    u_mask = np.array([not G_work.has_edge(it.drug_a, it.drug_b) for it in items])
    ece_u, _ = expected_calibration_error(p_all[u_mask], y_all[u_mask], n_bins=12) \
        if u_mask.sum() > 20 else (float("nan"), None)

    # E- diagnostic: the heuristic is NOT in the headline belief path; measure it.
    epi_neg, epi_prov = build_epistemic_negatives(G_work, max_pairs=4000)
    held_set = set(frozenset(e) for e in held)
    epi_true = sum(1 for p in epi_neg if frozenset(p) in held_set)
    p_epi = np.array(belief(epi_neg))
    epi_check = {**epi_prov,
                 "fraction_that_are_heldout_TRUE_edges": epi_true / max(len(epi_neg), 1),
                 "n_heldout_true_among_E_minus": epi_true,
                 "belief_mean_on_E_minus": float(p_epi.mean()),
                 "belief_below_band_lo": float((p_epi <= band[0]).mean()),
                 "belief_above_band_hi": float((p_epi >= band[1]).mean()),
                 "note": "E- is excluded from the headline verifier (its fixed belief 0.30 "
                         "lies inside every selected abstention band, so it was inert); "
                         "reported here as a diagnostic of the heuristic."}
    with open(TABLE_DIR / "epistemic_negatives_check.json", "w") as f:
        json.dump(epi_check, f, indent=2)

    with open(TABLE_DIR / "calibration.json", "w") as f:
        json.dump({"ece_all": ece, "ece_completion_only": ece_u,
                   "operating_band": list(band),
                   "belief_clip": list(belief.clip),
                   "n_train_neg": belief.n_train_neg, "n_cal_neg": belief.n_cal_neg,
                   "selective_accuracy_ci95": list(m["selective_accuracy_ci95"]),
                   "selective_accuracy_U_ci95": list(m["selective_accuracy_U_ci95"]),
                   "note_negative_class": (
                       "The 'negative' eval class is hard non-edges treated as "
                       "'no interaction'. Since absence != known-absence (open world), "
                       "some may be true unrecorded edges; the false-positive rate is "
                       "therefore a conservative LOWER bound on hallucination-catching.")},
                  f, indent=2)

    # ---- Figures ----
    from calibration import coverage_at_risk
    fig, ax = plt.subplots(figsize=(6.5, 4.6))
    ax.plot(m["_rc_coverage"], m["_rc_risk"], color=PALETTE["method"], lw=2,
            label=f"VERDICT, all claims (AURC={m['aurc']:.3f})")
    ax.plot(m["_rc_coverage_U"], m["_rc_risk_U"], color=PALETTE["method"], lw=1.6, ls=":",
            label=f"VERDICT, U-pairs only (AURC={m['aurc_U']:.3f})")
    ax.plot(b["_rc_coverage"], b["_rc_risk"], color=PALETTE["baseline"], lw=2,
            ls="--", label=f"closed-world (AURC={b['aurc']:.3f})")
    for tr in (0.01, 0.05, 0.10):
        cov = coverage_at_risk(m["_rc_coverage"], m["_rc_risk"], tr)
        ax.scatter([cov], [tr], color=PALETTE["gold"], zorder=5, s=40)
        ax.annotate(f"{cov:.0%}@{tr:.0%}", (cov, tr), textcoords="offset points",
                    xytext=(6, 4), fontsize=8, color=PALETTE["gold"])
    ax.set_xlabel("coverage (fraction of claims answered)")
    ax.set_ylabel("risk (error rate on answered claims)")
    ax.set_title("Risk–coverage: honest abstention buys low risk")
    ax.legend(fontsize=8.5); ax.set_ylim(-0.02)
    fig.savefig(FIG_DIR / "fig_risk_coverage.png"); plt.close(fig)

    fig, ax = plt.subplots(figsize=(5.2, 5))
    ax.plot([0, 1], [0, 1], ls="--", color=PALETTE["grey"], label="perfect")
    good = ~np.isnan(conf)
    ax.plot(conf[good], acc[good], "o-", color=PALETTE["method"],
            label=f"VERDICT belief (ECE={ece:.3f})")
    ax.set_xlabel("mean predicted P(interaction)")
    ax.set_ylabel("empirical fraction interacting")
    ax.set_title("Reliability diagram of the verifier's belief")
    ax.legend(); fig.savefig(FIG_DIR / "fig_reliability.png"); plt.close(fig)

    _plot_verdict_contrast(m, b)
    print(f"  [verify] selacc={m['selective_accuracy']:.3f} (U-only {m['selective_accuracy_U']:.3f}) "
          f"AURC={m['aurc']:.4f} (U-only {m['aurc_U']:.4f}) vs baseline {b['aurc']:.3f}; "
          f"tables + 3 figures written")
    return m, b


def _plot_verdict_contrast(m, b):
    kinds = ["in_source_true", "heldout_true", "negative"]
    klabels = ["in-source\ntrue", "held-out true\n(the gap)", "no interaction\n(hard neg)"]
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.4), sharey=True)
    for ax, (tag, res) in zip(axes, [("VERDICT (open-world)", m),
                                     ("baseline (closed-world)", b)]):
        conf = [res["per_kind_verdict"].get(k, {}).get("confirmed", 0) for k in kinds]
        refu = [res["per_kind_verdict"].get(k, {}).get("refuted", 0) for k in kinds]
        unk = [res["per_kind_verdict"].get(k, {}).get("unknown", 0) for k in kinds]
        x = np.arange(len(kinds))
        ax.bar(x, conf, label="confirmed", color=PALETTE["confirmed"])
        ax.bar(x, refu, bottom=conf, label="refuted", color=PALETTE["refuted"])
        ax.bar(x, unk, bottom=np.array(conf) + np.array(refu),
               label="unknown", color=PALETTE["unknown"])
        ax.set_xticks(x); ax.set_xticklabels(klabels, fontsize=9)
        ax.set_title(tag)
    axes[0].set_ylabel("number of claims")
    axes[1].legend(loc="upper right", fontsize=9)
    fig.suptitle("Where the two systems disagree: held-out TRUE interactions",
                 fontweight="bold")
    fig.savefig(FIG_DIR / "fig_verdict_contrast.png"); plt.close(fig)


# --------------------------------------------------------------------------- #
def stage_analysis(G, edge_types, band, fast=False, n_train=20000):
    """Statistical rigor + robustness: multi-seed CIs, claim-extraction robustness,
    belief separation, cost-ratio sensitivity."""
    from robustness import (multi_seed_verification, claim_extraction_robustness,
                            belief_separation)
    from claim_extraction import make_vocab_index
    from abstention_policy import cost_sensitivity

    seeds = (11, 22, 33) if fast else (11, 22, 33, 44, 55)
    ms = multi_seed_verification(G, edge_types, seeds=seeds,
                                 n_each=(1200 if fast else 2000), band=band, n_train=n_train)
    rows = []
    for metric in ms["method"]:
        mm, bb = ms["method"][metric], ms["baseline"][metric]
        rows.append({"metric": metric,
                     "method_mean": round(mm["mean"], 4), "method_std": round(mm["std"], 4),
                     "method_ci95": round(mm["ci95"], 4),
                     "baseline_mean": round(bb["mean"], 4), "baseline_std": round(bb["std"], 4),
                     "baseline_ci95": round(bb["ci95"], 4)})
    pd.DataFrame(rows).to_csv(TABLE_DIR / "multiseed_verification.csv", index=False)
    with open(TABLE_DIR / "multiseed_raw.json", "w") as f:
        json.dump(ms, f, indent=2)

    bsep = belief_separation(G, edge_types, band=band)
    with open(TABLE_DIR / "belief_separation.json", "w") as f:
        json.dump(bsep, f, indent=2)

    vocab = make_vocab_index(list(G.nodes()))
    rob_rows, rob_sum = claim_extraction_robustness(vocab, nodes=list(G.nodes()))
    pd.DataFrame(rob_rows).to_csv(TABLE_DIR / "extraction_robustness.csv", index=False)
    with open(TABLE_DIR / "extraction_robustness_summary.json", "w") as f:
        json.dump(rob_sum, f, indent=2)

    # cost-ratio sensitivity (single split, leak-free belief)
    from eval_set import build_eval_set, pairs_of
    from ternary_verifier import TernaryVerifier
    from baselines import closed_world_verifier
    from abstention_policy import evaluate
    from link_prediction import build_split_belief
    G_work, et_work, held, held_eff = _build_working_split(G, edge_types)
    items = build_eval_set(G, et_work, held, held_eff, n_in_source=2000,
                           n_heldout=2000, n_negative=2000, seed=RANDOM_SEED)
    belief = build_split_belief(G_work, edge_types, avoid=pairs_of(items), seed=RANDOM_SEED,
                                n_train=n_train)
    claims_of = _claims_of_factory(G)
    m = evaluate(TernaryVerifier(G_work, et_work, belief_lp=belief, mode="open_world"),
                 items, claims_of, band=band)
    b = evaluate(closed_world_verifier(G_work, et_work), items, claims_of, band=band)
    cs_m = cost_sensitivity(m["_predictions"], m["_truths"])
    cs_b = cost_sensitivity(b["_predictions"], b["_truths"])
    pd.DataFrame([{"ratio": r["miss_to_fp_ratio"], "method": r["mean_cost"],
                   "baseline": bb["mean_cost"]}
                  for r, bb in zip(cs_m, cs_b)]).to_csv(
        TABLE_DIR / "cost_sensitivity.csv", index=False)

    fig, ax = plt.subplots(figsize=(6.2, 4.4))
    ratios = [r["miss_to_fp_ratio"] for r in cs_m]
    ax.plot(ratios, [r["mean_cost"] for r in cs_b], "o--", color=PALETTE["baseline"],
            label="closed-world")
    ax.plot(ratios, [r["mean_cost"] for r in cs_m], "o-", color=PALETTE["method"],
            label="VERDICT")
    ax.set_xlabel("cost ratio (miss : false positive)")
    ax.set_ylabel("mean safety cost")
    ax.set_title("Method advantage holds across cost ratios")
    ax.legend()
    fig.savefig(FIG_DIR / "fig_cost_sensitivity.png"); plt.close(fig)
    print(f"  [analysis] multi-seed (AURC {ms['method']['aurc']['mean']:.4f} ± "
          f"{ms['method']['aurc']['std']:.4f}), belief AUROC {bsep['belief_auroc']:.3f}, "
          f"extraction robustness {rob_sum['accuracy']:.3f}")
    return ms, bsep, rob_sum


# --------------------------------------------------------------------------- #
def stage_ru_linking(G, fast=False):
    """Stage 8 / Track 2: Russian entity linking under noise (paper P1)."""
    from ru_benchmark import (load_ru_dict, build_benchmark, run_ru_ablation,
                              validate_generator)
    nodes = list(G.nodes())
    ru_dict = load_ru_dict()

    gen = validate_generator(ru_dict, nodes)
    with open(TABLE_DIR / "ru_generator_fidelity.json", "w", encoding="utf-8") as f:
        json.dump(gen, f, indent=2, ensure_ascii=False)

    rows, detail, items = run_ru_ablation(nodes, ru_dict,
                                          n_translit=(300 if fast else 600))
    df = pd.DataFrame(rows)
    df.to_csv(TABLE_DIR / "ru_linking_ablation.csv", index=False)
    with open(TABLE_DIR / "ru_benchmark_composition.json", "w", encoding="utf-8") as f:
        comp = {}
        for it in items:
            comp[f"{it['subset']}|{it['perturbation']}"] = \
                comp.get(f"{it['subset']}|{it['perturbation']}", 0) + 1
        json.dump({"n_items": len(items), "composition": comp,
                   "n_curated_pairs": sum(1 for i in items
                                          if i["subset"] == "curated") // 4,
                   "graph_vocabulary": len(nodes)}, f, indent=2, ensure_ascii=False)

    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.5))
    short = ["baseline\n(current app)", "dict only", "+morphology",
             "+transliteration", "+fuzzy\nskeleton"]
    x = np.arange(len(df))
    ax = axes[0]
    ax.bar(x, df.accuracy_all, color=[PALETTE["baseline"]] + [PALETTE["method"]] * 4)
    ax.set_xticks(x); ax.set_xticklabels(short, fontsize=8)
    ax.set_ylabel("linking accuracy (all items)")
    ax.set_title("Cumulative ablation of the cascade")
    for i, v in enumerate(df.accuracy_all):
        ax.text(i, v + 0.01, f"{v:.2f}", ha="center", fontsize=8)
    ax.set_ylim(0, 1.0)

    ax = axes[1]
    noise_cols = ["acc_clean", "acc_morph", "acc_ocr10", "acc_ocr20"]
    labels = ["clean", "inflected", "OCR 10%", "OCR 20%"]
    ax.plot(labels, df.iloc[0][noise_cols].values, "o--",
            color=PALETTE["baseline"], label="baseline (current app)")
    ax.plot(labels, df.iloc[-1][noise_cols].values, "o-",
            color=PALETTE["method"], label="full cascade")
    ax.set_ylabel("linking accuracy"); ax.set_ylim(0, 1.0)
    ax.set_title("Robustness to morphology and OCR noise")
    ax.legend(fontsize=9)
    fig.suptitle("RU drug-entity linking under noise (Track 2 / paper P1)",
                 fontweight="bold")
    fig.savefig(FIG_DIR / "fig_ru_linking.png"); plt.close(fig)

    print(f"  [ru-linking] baseline {df.accuracy_all.iloc[0]:.3f} -> "
          f"full {df.accuracy_all.iloc[-1]:.3f} acc on {len(items)} items; "
          f"generator exact-match {gen['exact_match_rate']:.3f}")
    return rows, gen


# --------------------------------------------------------------------------- #
def stage_encoder_ladder(G, edge_types, band, fast=False):
    """Stage 3 final rung: the full completion ladder, the cold-start experiment,
    and the completion -> verifier chain."""
    from stage3_compare import run_stage3_ladder
    from coldstart import run_coldstart
    from chain import run_chain

    ep = 120 if fast else 220
    res, _, _, _, _ = run_stage3_ladder(G, edge_types,
                                        n_test=(3000 if fast else 6000),
                                        n_train=(10000 if fast else 20000),
                                        gnn_epochs=ep, verbose=False)
    rung_rows = [{"rung": k, "auroc": v["auroc"], "aupr": v["aupr"],
                  "P@1000": v.get("P@1000")}
                 for k, v in res.items() if not k.startswith("_")]
    pd.DataFrame(rung_rows).to_csv(TABLE_DIR / "stage3_ladder.csv", index=False)
    with open(TABLE_DIR / "stage3_deltas.json", "w") as f:
        json.dump({"deltas": res["_deltas"], "setup": res["_setup"]}, f, indent=2)

    fig, ax = plt.subplots(figsize=(7, 4.4))
    labels = [r["rung"].split("_", 1)[1] for r in rung_rows]
    x = np.arange(len(rung_rows)); w = 0.38
    ax.bar(x - w/2, [r["auroc"] for r in rung_rows], w, label="AUROC", color=PALETTE["method"])
    ax.bar(x + w/2, [r["aupr"] for r in rung_rows], w, label="AUPR", color=PALETTE["gold"])
    ax.axhline(0.5, ls="--", lw=1, color=PALETTE["grey"])
    ax.set_xticks(x); ax.set_xticklabels(labels, fontsize=9)
    ax.set_ylim(0.5, 1.0); ax.legend()
    ax.set_title("Completion ladder on hard negatives: does the GNN earn its place?")
    fig.savefig(FIG_DIR / "fig_encoder_ladder.png"); plt.close(fig)

    cs = run_coldstart(G, edge_types, budgets=((0, 3, 10) if fast else (0, 1, 3, 10)),
                       n_cold=(200 if fast else 300), gnn_epochs=(120 if fast else 180),
                       verbose=False)
    cdf = pd.DataFrame(cs)
    cdf.to_csv(TABLE_DIR / "coldstart.csv", index=False)

    lab = cdf[cdf.profile == "label"].sort_values("budget_k")
    ctrl = cdf[cdf.profile == "no_label"]
    fig, ax = plt.subplots(figsize=(7, 4.6))
    ax.plot(lab.budget_k, lab.structural_auroc, "o-", color=PALETTE["grey"],
            label="structural only")
    ax.plot(lab.budget_k, lab.typed_auroc, "o-", color=PALETTE["method"],
            label="+ effect types")
    ax.plot(lab.budget_k, lab.gnn_auroc, "o-", color=PALETTE["confirmed"], label="GNN encoder")
    if len(ctrl):
        ax.scatter([0], [ctrl.typed_auroc.iloc[0]], marker="x", s=70,
                   color=PALETTE["refuted"], zorder=5,
                   label="+types, NO label knowledge (control)")
    ax.axhline(0.5, ls="--", lw=1, color=PALETTE["grey"])
    ax.set_xlabel("interaction records available for the new drug (k)")
    ax.set_ylabel("AUROC on the new drug's interactions")
    ax.set_title("Cold start: type semantics matter most where data is scarcest")
    ax.legend(fontsize=8.5)
    fig.savefig(FIG_DIR / "fig_coldstart.png"); plt.close(fig)

    ch = run_chain(G, edge_types, n_each=(1200 if fast else 2000), band=band, verbose=False)
    chdf = pd.DataFrame(ch)
    chdf.to_csv(TABLE_DIR / "completion_chain.csv", index=False)

    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.3))
    xs = np.arange(len(chdf))
    axes[0].bar(xs, chdf.coverage_at_risk05, color=PALETTE["method"])
    axes[0].set_xticks(xs); axes[0].set_xticklabels(chdf.completion, fontsize=9)
    axes[0].set_ylabel("coverage at risk ≤ 5%")
    axes[0].set_title("Better completion buys coverage")
    axes[1].bar(xs, chdf.gap_recovered_frac, color=PALETTE["confirmed"])
    axes[1].set_xticks(xs); axes[1].set_xticklabels(chdf.completion, fontsize=9)
    axes[1].set_ylabel("fraction of the gap recovered")
    axes[1].set_title("...and shrinks the unknown zone")
    fig.suptitle("Completion → verifier: representation quality becomes safety utility",
                 fontweight="bold")
    fig.savefig(FIG_DIR / "fig_completion_chain.png"); plt.close(fig)
    print("  [ladder] stage3 + coldstart + chain: 3 tables, 3 figures")
    return res, cs, ch


# --------------------------------------------------------------------------- #
def stage_llm_eval(G, edge_types, band, fast=False, n_train=20000):
    """Free-text verifier evaluation: run LLM-style answers (faithful + injected
    hallucinations + dangerous denials) through the supervised pipeline, for the
    open-world method AND the closed-world baseline."""
    from online import SupervisedAssistant, ScriptedBackend
    from llm_eval import build_answers, evaluate_free_text
    from link_prediction import build_split_belief

    n_each = 250 if fast else 400
    G_work, et_work, held, held_eff = _build_working_split(G, edge_types)
    items = build_answers(G, edge_types, held, n_each=n_each, seed=RANDOM_SEED)
    avoid = {frozenset((a, b)) for (_, a, b, *_rest) in items}
    belief = build_split_belief(G_work, edge_types, avoid=avoid, seed=RANDOM_SEED,
                                n_train=n_train)

    method = SupervisedAssistant(G_work, et_work, belief_lp=belief,
                                 backend=ScriptedBackend(), band=band, mode="open_world")
    baseline = SupervisedAssistant(G_work, et_work, belief_lp=None, backend=ScriptedBackend(),
                                   band=band, mode="closed_world")
    m_sum, m_cat = evaluate_free_text(method, items)
    b_sum, b_cat = evaluate_free_text(baseline, items)

    rows = [{"metric": k, "VERDICT": round(m_sum[k], 4), "closed_world": round(b_sum.get(k, float('nan')), 4)}
            for k in m_sum]
    pd.DataFrame(rows).to_csv(TABLE_DIR / "llm_free_text_eval.csv", index=False)
    with open(TABLE_DIR / "llm_free_text_categories.json", "w") as f:
        json.dump({"method": m_cat, "baseline": b_cat}, f, indent=2)

    cats = ["in_source_asserted", "heldout_asserted", "hallucinated", "dangerous_denial"]
    clabels = ["in-source\ntrue", "held-out true\n(gap)", "hallucinated\ninteraction",
               "dangerous\ndenial"]
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.4), sharey=True)
    for ax, (tag, cat) in zip(axes, [("VERDICT (open-world)", m_cat),
                                     ("baseline (closed-world)", b_cat)]):
        conf = [cat.get(k, {}).get("confirmed", 0) for k in cats]
        refu = [cat.get(k, {}).get("refuted", 0) for k in cats]
        unk = [cat.get(k, {}).get("unknown", 0) for k in cats]
        x = np.arange(len(cats))
        ax.bar(x, conf, label="confirmed", color=PALETTE["confirmed"])
        ax.bar(x, refu, bottom=conf, label="refuted", color=PALETTE["refuted"])
        ax.bar(x, unk, bottom=np.array(conf) + np.array(refu), label="unknown",
               color=PALETTE["unknown"])
        ax.set_xticks(x); ax.set_xticklabels(clabels, fontsize=8.5)
        ax.set_title(tag, fontsize=11)
    axes[0].set_ylabel("free-text answers")
    axes[1].legend(loc="upper right", fontsize=8)
    fig.suptitle("Supervising a generative model: verdicts on free-text answers",
                 fontweight="bold")
    fig.savefig(FIG_DIR / "fig_llm_free_text.png"); plt.close(fig)
    print(f"  [llm-eval] catch={m_sum['hallucination_catch_rate']:.3f} "
          f"denial-catch={m_sum['dangerous_denial_catch_rate']:.3f} "
          f"heldout-no-false-alarm: method={m_sum['heldout_no_false_alarm_rate']:.3f} "
          f"baseline={b_sum['heldout_no_false_alarm_rate']:.3f}")
    return m_sum, b_sum


# --------------------------------------------------------------------------- #
def stage_ablation(G, edge_types, band, fast=False, n_train=20000):
    from ablation import run_ablation
    levels = (0.0, 0.2, 0.4, 0.6) if fast else (0.0, 0.1, 0.3, 0.5, 0.7)
    n_each = 1200 if fast else 2000
    rows = run_ablation(G, edge_types, levels=levels, n_eval_each=n_each, band=band,
                        n_train=n_train)
    df = pd.DataFrame(rows)
    df.to_csv(TABLE_DIR / "ablation.csv", index=False)

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.4))
    comp = df["completeness"] * 100
    ax = axes[0]
    ax.plot(comp, df["baseline_cost"], "o--", color=PALETTE["baseline"], label="closed-world")
    ax.plot(comp, df["method_cost"], "o-", color=PALETTE["method"], label="VERDICT")
    ax.set_xlabel("source completeness (% of edges retained)")
    ax.set_ylabel("mean safety cost (lower is better)")
    ax.set_title("Robustness to source incompleteness")
    ax.legend()
    ax = axes[1]
    ax.plot(comp, df["baseline_falsealarm_heldout"] * 100, "o--",
            color=PALETTE["baseline"], label="closed-world")
    ax.plot(comp, df["method_falsealarm_heldout"] * 100, "o-",
            color=PALETTE["method"], label="VERDICT")
    ax.set_xlabel("source completeness (% of edges retained)")
    ax.set_ylabel("% of true interactions called 'hallucination'")
    ax.set_title("False hallucination alarms on real interactions")
    ax.legend()
    fig.savefig(FIG_DIR / "fig_ablation.png"); plt.close(fig)
    print("  [ablation] table + figure written")
    return df


# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--skip-lp", action="store_true",
                    help="reuse cached link-prediction bundle")
    args = ap.parse_args()
    n_train = 10000 if args.fast else 20000

    print("Loading graph ...")
    G, edge_types, stats, degrees, dominant, node_profiles = _load_all()

    print("Stage 0/1: graph stats + effect types (+ extraction audit)")
    stage_graph(stats, degrees, edge_types)
    stage_effect_validation(edge_types)

    if args.skip_lp:
        from link_prediction import load_bundle
        bundle, lp_results = load_bundle()
        write_lp_artifacts(lp_results)
        print("Stage 3: reused cached LP bundle (artifacts written)")
    else:
        print("Stage 3: link prediction (deployable scorer + LP ablations)")
        bundle, lp_results = stage_link_prediction(G, node_profiles, dominant, args.fast)

    print("Building the headline eval split")
    from eval_set import pairs_of
    split = build_eval_split(G, edge_types, n_each=(1500 if args.fast else 2500))
    eval_pairs = pairs_of(split["items"])

    print("Operating point: selecting abstention band for risk budgets (dev split)")
    op_rows, default_band = choose_operating_band(G, edge_types, avoid=eval_pairs,
                                                  n_train=n_train)
    pd.DataFrame(op_rows).to_csv(TABLE_DIR / "operating_points.csv", index=False)
    print(f"  default band (U-only risk<=5%): ({default_band[0]:.3f}, {default_band[1]:.3f})")

    print("Stage 4-7: verification vs baseline")
    stage_verification(G, edge_types, split, band=default_band, n_train=n_train)

    print("Stage 7b: completeness ablation")
    stage_ablation(G, edge_types, default_band, args.fast, n_train=n_train)

    print("Analysis: multi-seed CIs, robustness, cost sensitivity")
    stage_analysis(G, edge_types, default_band, args.fast, n_train=n_train)

    print("Stage 4.2: supervised pipeline over free-text answers")
    stage_llm_eval(G, edge_types, default_band, args.fast, n_train=n_train)

    print("Stage 3 final rung: encoder ladder, cold start, completion->verifier chain")
    stage_encoder_ladder(G, edge_types, default_band, args.fast)

    print("Stage 8 / Track 2: RU entity linking under noise")
    stage_ru_linking(G, args.fast)

    print("\nDone. Artifacts in", config.ARTIFACTS_DIR)


if __name__ == "__main__":
    main()
