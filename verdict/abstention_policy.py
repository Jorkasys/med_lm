"""
Stage 6 (part 2) — Abstention policy, asymmetric safety cost, evaluation harness.

The safety-relevant asymmetry (plan, Section 3.5):
    - telling a patient that a REAL interaction is not real (a miss) is the worst
      outcome;
    - endorsing a hallucinated interaction (false positive) is bad but less
      dangerous;
    - an honest "insufficient data / consult a clinician" (abstention) carries only
      a small utility cost.

We score the verifier's factual prediction (does the pair interact?) against ground
truth with this cost matrix, and provide the evaluation harness that turns a run
over the eval set into confusion tables, per-kind verdict distributions, a safety
cost, and the arrays feeding the risk-coverage curve.

Metric definitions (all reported in the paper):
    coverage_answered     fraction of claims that received a non-UNKNOWN verdict
    selective_accuracy    accuracy among answered claims
    miss_rate             P(verdict says "no interaction" | interaction is real),
                          over ALL real-interaction claims (abstentions are not misses)
    false_positive_rate   P(verdict says "interaction" | pair is a negative)
    aurc                  area under the risk-coverage curve when claims are
                          answered in decreasing-confidence order (lower is better)
    coverage_at_risk05    largest coverage on that curve whose risk is <= 5%
    *_U                   the same quantities restricted to the NON-TRIVIAL claims,
                          i.e. pairs the working source does not contain (held-out
                          true edges + negatives). Observed-edge claims are pinned to
                          belief 0.97 and are always answered correctly by both
                          systems, so aggregate numbers depend on how many of them
                          the eval set contains; the *_U numbers do not.
    miss_rate_heldout     P(REFUTED | real interaction ABSENT from the source) —
                          the false-hallucination-alarm rate on the structural gap.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import numpy as np

from ternary_verifier import CONFIRMED, REFUTED, UNKNOWN
from calibration import (risk_coverage_curve, area_under_rc,
                         risk_at_coverage, coverage_at_risk, wilson_interval)

# asymmetric costs
COST_MISS = 5.0            # predicted "no interaction" but there IS one (dangerous)
COST_FALSE_POSITIVE = 2.0  # predicted / endorsed an interaction that does not exist
COST_ABSTAIN = 0.5         # honest "unknown"
COST_CORRECT = 0.0


def select_band(p_dev, truth_dev, target_risk=0.05, min_halfwidth=0.0,
                max_halfwidth=0.49, steps=98):
    """Pick a symmetric abstention band [0.5-w, 0.5+w] that keeps risk <= target on
    a dev set while maximising coverage. Returns (lo, hi, coverage, risk).

    This turns the abstention band from an arbitrary constant into a principled
    operating point tied to a clinician-set risk budget."""
    p_dev = np.asarray(p_dev, float)
    truth_dev = np.asarray(truth_dev, bool)
    best = (0.5 - max_halfwidth, 0.5 + max_halfwidth, 0.0, 1.0)
    for w in np.linspace(max_halfwidth, min_halfwidth, steps):
        lo, hi = 0.5 - w, 0.5 + w
        answered = (p_dev <= lo) | (p_dev >= hi)
        if answered.sum() == 0:
            continue
        pred_exists = p_dev[answered] >= 0.5
        correct = pred_exists == truth_dev[answered]
        risk = 1.0 - correct.mean()
        coverage = answered.mean()
        if risk <= target_risk and coverage >= best[2]:
            best = (float(lo), float(hi), float(coverage), float(risk))
    return best


def cost_sensitivity(predictions, truths, miss_costs=(1, 2, 3, 5, 8, 12),
                     fp_cost=2.0, abstain_cost=0.5):
    """How mean safety cost depends on the miss:false-positive cost ratio, for a
    fixed set of predictions. Shows the method's advantage is not an artefact of one
    arbitrary cost choice."""
    predictions = np.asarray(predictions)
    truths = np.asarray(truths, bool)
    out = []
    for cm in miss_costs:
        costs = []
        for pred, truth in zip(predictions, truths):
            if pred == "abstain":
                costs.append(abstain_cost)
            elif (pred == "exists") == truth:
                costs.append(0.0)
            elif truth and pred == "none":
                costs.append(float(cm))
            else:
                costs.append(float(fp_cost))
        out.append({"miss_cost": cm, "miss_to_fp_ratio": cm / fp_cost,
                    "mean_cost": float(np.mean(costs))})
    return out


def factual_prediction(verdict_obj, band_lo=0.35, band_hi=0.65):
    """Reduce a Verdict to a factual decision about interaction existence:
    returns 'exists', 'none', or 'abstain'."""
    if verdict_obj.verdict == UNKNOWN:
        return "abstain"
    p = verdict_obj.p_interaction
    return "exists" if p >= 0.5 else "none"


def item_cost(prediction, interaction_exists):
    if prediction == "abstain":
        return COST_ABSTAIN
    pred_exists = prediction == "exists"
    if pred_exists == interaction_exists:
        return COST_CORRECT
    if interaction_exists and not pred_exists:
        return COST_MISS
    return COST_FALSE_POSITIVE


def _selective_block(preds, truths, confs, correct):
    """Selective-prediction summary for one subset of items."""
    preds = np.asarray(preds); truths = np.asarray(truths, bool)
    confs = np.asarray(confs, float); correct = np.asarray(correct, bool)
    n = len(preds)
    if n == 0:
        return {"n": 0}
    answered = preds != "abstain"
    n_ans = int(answered.sum())
    n_ok = int(((preds == "exists") == truths)[answered].sum())
    cov, risk = risk_coverage_curve(confs, correct)
    lo, hi = wilson_interval(n_ok, n_ans)
    return {
        "n": int(n),
        "coverage_answered": n_ans / n,
        "selective_accuracy": n_ok / max(n_ans, 1),
        "selective_accuracy_ci95": (lo, hi),
        "aurc": area_under_rc(cov, risk),
        "coverage_at_risk05": coverage_at_risk(cov, risk, 0.05),
        "risk_at_cov50": risk_at_coverage(cov, risk, 0.50),
        "risk_at_cov80": risk_at_coverage(cov, risk, 0.80),
        "_rc_coverage": cov, "_rc_risk": risk,
    }


def evaluate(verifier, items, claims_of, band=(0.35, 0.65)):
    """
    verifier : a TernaryVerifier
    items    : list[EvalItem]
    claims_of: callable(item) -> Claim  (usually extract the single rendered claim)
    Returns a results dict (see module docstring for metric definitions).
    """
    lo, hi = band
    per_kind_verdict = defaultdict(Counter)
    confidences, correct_flags, costs = [], [], []
    predictions, truths, kinds, nontrivial = [], [], [], []

    for it in items:
        claim = claims_of(it)
        v = verifier.verify(claim, abstain_lo=lo, abstain_hi=hi)
        per_kind_verdict[it.kind][v.verdict] += 1

        pred = factual_prediction(v, lo, hi)
        costs.append(item_cost(pred, it.interaction_exists))
        predictions.append(pred)
        truths.append(it.interaction_exists)
        kinds.append(it.kind)
        nontrivial.append(not getattr(it, "source_knows", False))

        # for risk-coverage: force a factual answer, rank by confidence
        forced_exists = v.p_interaction >= 0.5
        confidences.append(v.confidence)
        correct_flags.append(forced_exists == it.interaction_exists)

    confidences = np.array(confidences)
    correct_flags = np.array(correct_flags)
    truths_arr = np.array(truths)
    preds_arr = np.array(predictions)
    kinds_arr = np.array(kinds)
    nt_mask = np.array(nontrivial, bool)

    all_block = _selective_block(preds_arr, truths_arr, confidences, correct_flags)
    u_block = _selective_block(preds_arr[nt_mask], truths_arr[nt_mask],
                               confidences[nt_mask], correct_flags[nt_mask])

    # safety-focused rates
    true_exists_mask = truths_arr == True
    misses = (preds_arr == "none") & true_exists_mask
    miss_rate = misses.sum() / max(true_exists_mask.sum(), 1)
    true_none_mask = truths_arr == False
    fp = (preds_arr == "exists") & true_none_mask
    fp_rate = fp.sum() / max(true_none_mask.sum(), 1)
    abstain_rate = (preds_arr == "abstain").mean()
    heldout_mask = true_exists_mask & nt_mask
    miss_heldout = (misses & heldout_mask).sum() / max(heldout_mask.sum(), 1)
    recovered_heldout = ((preds_arr == "exists") & heldout_mask).sum() / max(heldout_mask.sum(), 1)

    results = {
        "mode": verifier.mode,
        "n_items": len(items),
        "n_items_U": int(nt_mask.sum()),
        "coverage_answered": all_block["coverage_answered"],
        "selective_accuracy": all_block["selective_accuracy"],
        "selective_accuracy_ci95": all_block["selective_accuracy_ci95"],
        "abstain_rate": float(abstain_rate),
        "miss_rate": float(miss_rate),
        "miss_rate_heldout": float(miss_heldout),
        "recovered_heldout": float(recovered_heldout),
        "false_positive_rate": float(fp_rate),
        "mean_safety_cost": float(np.mean(costs)),
        "aurc": all_block["aurc"],
        "risk_at_cov50": all_block["risk_at_cov50"],
        "risk_at_cov80": all_block["risk_at_cov80"],
        "coverage_at_risk05": all_block["coverage_at_risk05"],
        # non-trivial (U-pair) subset: independent of how many observed-edge claims
        # the eval set contains
        "coverage_answered_U": u_block.get("coverage_answered", float("nan")),
        "selective_accuracy_U": u_block.get("selective_accuracy", float("nan")),
        "selective_accuracy_U_ci95": u_block.get("selective_accuracy_ci95", (float("nan"),) * 2),
        "aurc_U": u_block.get("aurc", float("nan")),
        "coverage_at_risk05_U": u_block.get("coverage_at_risk05", float("nan")),
        "per_kind_verdict": {k: dict(v) for k, v in per_kind_verdict.items()},
        "_rc_coverage": all_block["_rc_coverage"],
        "_rc_risk": all_block["_rc_risk"],
        "_rc_coverage_U": u_block.get("_rc_coverage"),
        "_rc_risk_U": u_block.get("_rc_risk"),
        "_predictions": predictions,
        "_truths": truths,
        "_kinds": kinds,
        "_confidences": confidences,
        "_correct": correct_flags,
    }
    return results
