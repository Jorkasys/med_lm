"""Empirical check of Propositions 2 and 3 of the framework article on the headline split.

Rebuilds the split and the per-split belief exactly as make_article_figures.compute_rc_curves
(pipeline protocol), evaluates the belief once per claim and then compares, without
re-running the verifier, the mean asymmetric cost of the verdict rule for
  (a) the band chosen by the 5 % selective-risk budget on dev (calibration.json),
  (b) the cost-derived band (c_a/c_m, 1 - c_a/c_fp) of Proposition 2,
  (c) the empirical minimum over a grid of bands (lo, hi);
and evaluates the selective-risk bound of Proposition 3 on the non-trivial subset U.
Writes ../artifacts/tables/cost_band_check.json.

Run:  PYTHONHASHSEED=0 python check_cost_band.py      (several minutes, no GPU)
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
TAB = ROOT / "artifacts" / "tables"
OUT = TAB / "cost_band_check.json"


def ece_binned(p, y, bins=15):
    """Expected calibration error with equal-width bins (Guo et al., 2017)."""
    p = np.asarray(p, float)
    y = np.asarray(y, float)
    idx = np.minimum((p * bins).astype(int), bins - 1)
    e = 0.0
    for b in range(bins):
        m = idx == b
        if m.any():
            e += m.mean() * abs(p[m].mean() - y[m].mean())
    return float(e)


def main():
    sys.path.insert(0, str(ROOT / "verdict"))
    os.chdir(ROOT / "verdict")
    import pipeline
    from eval_set import pairs_of
    from link_prediction import build_split_belief
    from ternary_verifier import TernaryVerifier, S_OBSERVED
    from abstention_policy import COST_MISS, COST_FALSE_POSITIVE, COST_ABSTAIN
    from config import RANDOM_SEED

    t0 = time.time()
    G, edge_types, *_ = pipeline._load_all()
    split = pipeline.build_eval_split(G, edge_types, n_each=2500)
    items = split["items"]
    belief = build_split_belief(split["G_work"], edge_types, avoid=pairs_of(items),
                                seed=RANDOM_SEED, n_train=20000)
    claims_of = pipeline._claims_of_factory(G)
    ver = TernaryVerifier(split["G_work"], split["et_work"], belief_lp=belief, mode="open_world")

    p, pol, down, truth, in_u = [], [], [], [], []
    for it in items:
        c = claims_of(it)
        a = ver.assess(c.drug_a, c.drug_b, c.effect, getattr(c, "direction", None))
        p.append(a.p_interaction)
        pol.append(c.polarity == "exists")
        down.append(a.source_state == S_OBSERVED and (a.type_supported is False or a.direction_supported is False))
        truth.append(bool(it.interaction_exists))
        in_u.append(not getattr(it, "source_knows", False))
    p, pol, down = np.array(p), np.array(pol), np.array(down)
    truth, in_u = np.array(truth), np.array(in_u)
    print(f"beliefs ready in {time.time() - t0:.0f} s; n = {len(p)}, U = {int(in_u.sum())}")

    def outcome(lo, hi):
        abst = (p > lo) & (p < hi)
        exists = p >= 0.5
        abst = abst | (~abst & exists & pol & down)
        cost = np.where(abst, COST_ABSTAIN,
                        np.where(exists == truth, 0.0,
                                 np.where(truth & ~exists, COST_MISS, COST_FALSE_POSITIVE)))
        return abst, exists, cost

    def summary(lo, hi):
        abst, exists, cost = outcome(lo, hi)
        ans_u = in_u & ~abst
        return {
            "band": [round(float(lo), 4), round(float(hi), 4)],
            "mean_cost": float(cost.mean()),
            "mean_cost_U": float(cost[in_u].mean()),
            "coverage_U": float(ans_u.sum() / in_u.sum()),
            "risk_U": float((exists[ans_u] != truth[ans_u]).mean()) if ans_u.any() else None,
        }

    cal = json.load(open(TAB / "calibration.json"))
    risk_band = tuple(cal["operating_band"])
    chow_band = (COST_ABSTAIN / COST_MISS, 1 - COST_ABSTAIN / COST_FALSE_POSITIVE)

    grid_lo = np.round(np.arange(0.01, 0.50, 0.01), 2)
    grid_hi = np.round(np.arange(0.51, 1.00, 0.01), 2)
    best = None
    for lo in grid_lo:
        for hi in grid_hi:
            c = outcome(lo, hi)[2].mean()
            if best is None or c < best[0] - 1e-12:
                best = (float(c), float(lo), float(hi))

    eps_u = ece_binned(p[in_u], truth[in_u])
    rb = summary(*risk_band)
    bound = max(risk_band[0], 1 - risk_band[1]) + eps_u / rb["coverage_U"]
    res = {
        "costs": {"c_m": COST_MISS, "c_fp": COST_FALSE_POSITIVE, "c_a": COST_ABSTAIN},
        "risk_budget_band": rb,
        "cost_optimal_band_prop2": summary(*chow_band),
        "grid_minimum": dict(summary(best[1], best[2]), grid_step=0.01),
        "prop3": {"ece_U_15bins": eps_u, "bound_U": bound, "observed_risk_U": rb["risk_U"]},
        "n_items": int(len(p)), "n_U": int(in_u.sum()),
        "note": "single headline split; PYTHONHASHSEED affects set iteration in samplers",
        "pythonhashseed": os.environ.get("PYTHONHASHSEED"),
    }
    OUT.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps(res, indent=2))
    print(f"done in {time.time() - t0:.0f} s -> {OUT}")


if __name__ == "__main__":
    main()
