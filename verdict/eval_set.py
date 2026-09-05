"""
Semi-automatic claim evaluation set (plan, Stage G — built partly automatically
from observed edges).

The scientific object under test is the *verifier*, not a particular LLM. To
measure it we need atomic claims whose ground truth we control. We construct three
kinds of items directly from the graph:

  IN_SOURCE_TRUE   — a true interaction that the (working) source knows.
                     Held from E_train. Ideal verdict: CONFIRMED.
  HELDOUT_TRUE     — a true interaction the source does NOT know (removed to E_test).
                     This is the structural gap. Ideal open-world verdict: UNKNOWN
                     (or CONFIRMED-weak if recovered by E-hat). A closed-world
                     verifier wrongly says REFUTED (false hallucination alarm).
  NEGATIVE         — a pair with no interaction of the claimed type (hard or
                     epistemic negative). Ideal verdict: REFUTED (for an
                     existence claim) — this is the "did the model invent an
                     interaction?" case.

Each item also carries a natural-language rendering, so the same set exercises the
claim-extraction module end-to-end.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Optional

from negatives import sample_hard_negatives, build_epistemic_negatives
from config import RANDOM_SEED


# item kinds
IN_SOURCE_TRUE = "in_source_true"
HELDOUT_TRUE = "heldout_true"
NEGATIVE = "negative"


@dataclass
class EvalItem:
    drug_a: str
    drug_b: str
    kind: str
    interaction_exists: bool          # ground truth: is there really an interaction?
    source_knows: bool                # does the (working) source contain it?
    effect: Optional[str] = None      # claimed / true effect type (tau)
    direction: Optional[str] = None   # claimed / true direction (delta)
    text: str = ""                    # natural-language claim rendering
    claim_polarity: str = "exists"    # 'exists' | 'none' — what the sentence asserts


def _render(a, b, effect, direction, polarity="exists"):
    """Render a claim as an English sentence resembling an assistant's answer."""
    eff = (effect or "clinically significant").replace("_", " ")
    if polarity == "none":
        return f"There is no known interaction between {a} and {b}."
    verb = "increase" if direction == "increase" else (
        "decrease" if direction == "decrease" else "affect")
    return (f"{a} may {verb} the {eff} effect when taken with {b}; "
            f"these drugs interact.")


def build_eval_set(G, edge_types, held_edges, held_effects,
                   n_in_source=4000, n_heldout=4000, n_negative=4000,
                   seed=RANDOM_SEED):
    """
    G           : full observed graph
    edge_types  : frozenset(pair) -> list of typed statements
    held_edges  : list of (u,v) held out of the WORKING source (the E_test gap)
    held_effects: dict frozenset(pair) -> (effect, direction) for held edges
    """
    rng = random.Random(seed)
    held_set = set(frozenset(e) for e in held_edges)
    items: list[EvalItem] = []

    # ---- IN_SOURCE_TRUE: true edges still present in the working source ----
    in_source_edges = [tuple(k) for k in edge_types.keys() if k not in held_set]
    rng.shuffle(in_source_edges)
    for (a, b) in in_source_edges[:n_in_source]:
        stmts = edge_types[frozenset((a, b))]
        s = stmts[0]
        items.append(EvalItem(a, b, IN_SOURCE_TRUE, True, True,
                              s["effect"], s["direction"],
                              _render(a, b, s["effect"], s["direction"]),
                              "exists"))

    # ---- HELDOUT_TRUE: true edges removed from the working source ----
    held_list = list(held_edges)
    rng.shuffle(held_list)
    for (a, b) in held_list[:n_heldout]:
        eff, direction = held_effects.get(frozenset((a, b)), (None, None))
        items.append(EvalItem(a, b, HELDOUT_TRUE, True, False,
                              eff, direction,
                              _render(a, b, eff, direction), "exists"))

    # ---- NEGATIVE: hard non-edges asserted (falsely) to interact ----
    hard = sample_hard_negatives(G, n_negative, seed=seed + 11)
    for (a, b) in hard[:n_negative]:
        # the (false) claim asserts an interaction of a plausible type
        eff = rng.choice(["cns_depressant", "qt_prolonging", "hypotensive",
                          "serotonergic", "anticoagulant", "bradycardic"])
        direction = "increase"
        items.append(EvalItem(a, b, NEGATIVE, False, False,
                              eff, direction,
                              _render(a, b, eff, direction), "exists"))

    rng.shuffle(items)
    return items


def summarize(items):
    from collections import Counter
    c = Counter(i.kind for i in items)
    return dict(c)


def pairs_of(items, only_unknown=True):
    """The set of (unordered) drug pairs on which the completion belief will be
    QUERIED — passed as `avoid` to every sampler / scorer so nothing that is
    evaluated is ever trained or calibrated on.

    By default only the non-trivial pairs are returned (held-out true edges and
    negatives): observed-edge claims are pinned to belief 0.97 by the verifier and
    never reach the belief, and at deployment every observed edge is legitimately
    known. Pass `only_unknown=False` when the same items will later be queried
    with a degraded source (the completeness ablation)."""
    return {frozenset((it.drug_a, it.drug_b)) for it in items
            if not (only_unknown and it.source_knows)}
