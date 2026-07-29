"""
Stage 7 — Baseline: the closed-world grounding assumption.

Published LLM-hallucination detectors that verify claims against a reference
(RefChecker, REFIND, retrieval-grounded SelfCheck variants) share one assumption:
a claim not entailed by the reference is a hallucination. That is a *closed-world*
reading of the source — "absent from the source" is taken as "false".

We do not re-run those systems' LLM-specific machinery (which needs external model
calls); we isolate and reproduce the assumption itself, applied to the SAME graph
source and the SAME eval set as our method. This is the fair, controlled comparison
the plan asks for: it shows that the closed-world *assumption* — independent of any
particular detector's implementation — systematically mislabels true-but-unrecorded
interactions as hallucinations, precisely the failure our open-world verifier avoids.

The baseline is realised as a `TernaryVerifier` in `closed_world` mode:
    p(pair) = 1 if the pair is an observed edge else 0,  and it never abstains.
"""
from __future__ import annotations

from ternary_verifier import TernaryVerifier


def closed_world_verifier(G_work, edge_types_work):
    """Closed-world baseline: observed => interaction, everything else => none."""
    return TernaryVerifier(G_work, edge_types_work, belief_lp=None,
                           epistemic_neg=None, mode="closed_world")
