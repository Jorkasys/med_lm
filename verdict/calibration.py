"""
Stage 6 (part 1) — Calibration and selective-prediction metrics.

Provides:
  - fit_calibrator / apply : isotonic recalibration of raw link-prediction scores
    so the verifier's P(interaction) is trustworthy (needed for a meaningful ECE).
  - expected_calibration_error + reliability_curve
  - risk_coverage_curve + area_under_rc (AURC) : the central selective-prediction
    diagnostic (plan, Section 3.5 / 8).
  - wilson_interval : binomial confidence interval for the reported rates.
"""
from __future__ import annotations

import math
import numpy as np
from sklearn.isotonic import IsotonicRegression


# --------------------------------------------------------------------------- #
def fit_calibrator(scores, labels):
    """Fit a monotone isotonic map from raw scores to calibrated probabilities."""
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0)
    iso.fit(np.asarray(scores, float), np.asarray(labels, float))
    return iso


def apply_calibrator(iso, scores):
    return iso.predict(np.asarray(scores, float))


# --------------------------------------------------------------------------- #
def expected_calibration_error(probs, labels, n_bins=15):
    probs = np.asarray(probs, float)
    labels = np.asarray(labels, float)
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    idx = np.clip(np.digitize(probs, bins) - 1, 0, n_bins - 1)
    ece = 0.0
    n = len(probs)
    rows = []
    for b in range(n_bins):
        mask = idx == b
        if not mask.any():
            rows.append((0.5 * (bins[b] + bins[b + 1]), np.nan, np.nan, 0))
            continue
        conf = probs[mask].mean()
        acc = labels[mask].mean()
        w = mask.sum() / n
        ece += w * abs(acc - conf)
        rows.append((0.5 * (bins[b] + bins[b + 1]), conf, acc, int(mask.sum())))
    return float(ece), rows


def reliability_curve(probs, labels, n_bins=15):
    _, rows = expected_calibration_error(probs, labels, n_bins)
    centers = np.array([r[0] for r in rows])
    conf = np.array([r[1] for r in rows])
    acc = np.array([r[2] for r in rows])
    counts = np.array([r[3] for r in rows])
    return centers, conf, acc, counts


# --------------------------------------------------------------------------- #
def risk_coverage_curve(confidence, correct):
    """Given a per-item confidence and a boolean correctness, return coverage and
    risk arrays obtained by answering items in decreasing-confidence order.

    coverage[k] = (k+1)/N ; risk[k] = error rate over the k+1 most-confident items.
    Ties are broken by item order (stable sort), so a system with a constant
    confidence — the closed-world baseline — gets a flat curve at its overall error
    rate rather than an arbitrary one.
    """
    confidence = np.asarray(confidence, float)
    correct = np.asarray(correct, bool)
    order = np.argsort(-confidence, kind="stable")
    correct_sorted = correct[order]
    n = len(correct_sorted)
    cum_correct = np.cumsum(correct_sorted)
    ks = np.arange(1, n + 1)
    coverage = ks / n
    risk = 1.0 - cum_correct / ks
    return coverage, risk


def area_under_rc(coverage, risk):
    """Area under the risk-coverage curve (lower is better)."""
    return float(np.trapezoid(risk, coverage)) if hasattr(np, "trapezoid") \
        else float(np.trapz(risk, coverage))


def risk_at_coverage(coverage, risk, target_coverage):
    i = np.searchsorted(coverage, target_coverage)
    i = min(i, len(risk) - 1)
    return float(risk[i])


def coverage_at_risk(coverage, risk, target_risk):
    """Maximum coverage achievable while keeping risk <= target_risk."""
    ok = risk <= target_risk
    return float(coverage[ok].max()) if ok.any() else 0.0


# --------------------------------------------------------------------------- #
def wilson_interval(k, n, z=1.96):
    """Wilson score 95% interval for a binomial proportion k/n."""
    if n <= 0:
        return (float("nan"), float("nan"))
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))
