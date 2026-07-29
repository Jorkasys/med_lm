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
"""
from __future__ import annotations

from collections import Counter, defaultdict
import numpy as np

from ternary_verifier import CONFIRMED, REFUTED, UNKNOWN
from calibration import (risk_coverage_curve, area_under_rc,
                         risk_at_coverage, coverage_at_risk)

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


def evaluate(verifier, items, claims_of, band=(0.35, 0.65)):
    """
    verifier : a TernaryVerifier
    items    : list[EvalItem]
    claims_of: callable(item) -> Claim  (usually extract the single rendered claim)
    Returns a results dict.
    """
    lo, hi = band
    per_kind_verdict = defaultdict(Counter)
    confidences, correct_flags, costs = [], [], []
    predictions, truths, kinds = [], [], []
    n_answered = n_correct = 0

    for it in items:
        claim = claims_of(it)
        v = verifier.verify(claim, abstain_lo=lo, abstain_hi=hi)
        per_kind_verdict[it.kind][v.verdict] += 1

        pred = factual_prediction(v, lo, hi)
        costs.append(item_cost(pred, it.interaction_exists))
        predictions.append(pred)
        truths.append(it.interaction_exists)
        kinds.append(it.kind)

        # for risk-coverage: force a factual answer, rank by confidence
        forced_exists = v.p_interaction >= 0.5
        is_correct = (forced_exists == it.interaction_exists)
        confidences.append(v.confidence)
        correct_flags.append(is_correct)

        if pred != "abstain":
            n_answered += 1
            if (pred == "exists") == it.interaction_exists:
                n_correct += 1

    confidences = np.array(confidences)
    correct_flags = np.array(correct_flags)
    coverage, risk = risk_coverage_curve(confidences, correct_flags)

    # safety-focused rates
    truths_arr = np.array(truths)
    preds_arr = np.array(predictions)
    true_exists_mask = truths_arr == True
    # miss rate among truly-interacting pairs that were ANSWERED
    answered_true = true_exists_mask & (preds_arr != "abstain")
    misses = (preds_arr == "none") & true_exists_mask
    miss_rate = misses.sum() / max(true_exists_mask.sum(), 1)
    # false-positive rate among truly non-interacting pairs
    true_none_mask = truths_arr == False
    fp = (preds_arr == "exists") & true_none_mask
    fp_rate = fp.sum() / max(true_none_mask.sum(), 1)
    abstain_rate = (preds_arr == "abstain").mean()

    results = {
        "mode": verifier.mode,
        "n_items": len(items),
        "coverage_answered": n_answered / len(items),
        "selective_accuracy": n_correct / max(n_answered, 1),
        "abstain_rate": float(abstain_rate),
        "miss_rate": float(miss_rate),
        "false_positive_rate": float(fp_rate),
        "mean_safety_cost": float(np.mean(costs)),
        "aurc": area_under_rc(coverage, risk),
        "risk_at_cov50": risk_at_coverage(coverage, risk, 0.50),
        "risk_at_cov80": risk_at_coverage(coverage, risk, 0.80),
        "coverage_at_risk05": coverage_at_risk(coverage, risk, 0.05),
        "per_kind_verdict": {k: dict(v) for k, v in per_kind_verdict.items()},
        "_rc_coverage": coverage,
        "_rc_risk": risk,
        "_predictions": predictions,
        "_truths": truths,
        "_confidences": confidences,
        "_correct": correct_flags,
    }
    return results
