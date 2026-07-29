"""
ВЕРДИКТ (VERDICT) — verifiable drug-safety assistant.

Open-world verification of LLM claims against an explicitly incomplete,
self-completing typed graph of drug-drug interactions.

Research package implementing the computable stages of PROJECT(2):
    effect_types      — Stage 1: effect-type (tau) and direction (delta) extraction
    graph_build       — Stage 0: build typed graph G=(V,E,tau,delta) + structural stats
    negatives         — Stage 2: negative-pair (E-) sampling protocols
    link_prediction   — Stage 3: type-aware graph completion (E-hat)
    eval_set          — semi-automatic claim eval set from held-out edges
    claim_extraction  — Stage 4: parse answer text into atomic claims
    ternary_verifier  — Stage 5: three-valued verdict (confirmed/refuted/unknown)
    calibration       — Stage 6: ECE, reliability, risk-coverage
    abstention_policy — Stage 6: asymmetric-cost abstention + safety metric
    baselines         — Stage 7: closed-world baseline verifier
    ablation          — Stage 7b: source-completeness ablation
    pipeline          — end-to-end runner producing all paper artifacts
"""

__version__ = "0.1.0"
