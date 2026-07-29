"""
Stage 5 — Three-valued verifier (the core of the method).

Each atomic claim is adjudicated against the (possibly incomplete / degraded)
working source, yielding one of three verdicts:

    CONFIRMED — the source supports the claim
    REFUTED   — the source contradicts the claim
    UNKNOWN   — the source is silent; the honest open-world verdict (abstain)

The verifier reduces every claim to a single latent quantity — a calibrated
belief p = P(the pair interacts) — and derives the verdict by comparing p to the
claim's polarity, with an abstention band around p = 0.5 (Section 3.5). Effect
type / direction are checked separately and reported, so that a claim about the
wrong effect type against a real edge is NOT counted as a full confirmation
(Section 3.4).

Belief model:
    open-world  : p = 0.97               if the pair is an OBSERVED edge
                  p = P_epistemic_absent  if the pair is in E- (heuristic negatives)
                  p = calibrated_LP(pair) otherwise (U, incl. E-hat when p high)
    closed-world: p = 1.0 if observed edge else 0.0   (baseline; never abstains)
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Callable

CONFIRMED = "confirmed"
REFUTED = "refuted"
UNKNOWN = "unknown"

# source-state labels
S_OBSERVED = "E"          # observed edge
S_PREDICTED = "E_hat"     # high-probability predicted edge
S_EPISTEMIC_NEG = "E_minus"
S_UNKNOWN = "U"

OBSERVED_BELIEF = 0.97
EPISTEMIC_ABSENT_BELIEF = 0.30


@dataclass
class Assessment:
    p_interaction: float
    source_state: str
    type_supported: Optional[bool]      # None if claim carries no type
    observed_types: tuple


@dataclass
class Verdict:
    verdict: str
    confidence: float       # confidence in the emitted (non-UNKNOWN) decision
    p_interaction: float
    source_state: str
    type_supported: Optional[bool]


class TernaryVerifier:
    def __init__(self, G_work, edge_types_work,
                 belief_lp: Optional[Callable] = None,
                 epistemic_neg: Optional[set] = None,
                 mode: str = "open_world",
                 ehat_threshold: float = 0.90):
        """
        G_work         : working (possibly degraded) observed graph
        edge_types_work: frozenset(pair) -> typed statements for the working source
        belief_lp      : callable(list[pair]) -> array of calibrated P(interaction)
                         for non-observed pairs (link prediction + calibration).
        epistemic_neg  : set of frozenset pairs treated as heuristic absences (E-)
        mode           : 'open_world' (VERDICT) or 'closed_world' (baseline)
        """
        self.G = G_work
        self.edge_types = edge_types_work
        self.belief_lp = belief_lp
        self.epistemic_neg = epistemic_neg or set()
        self.mode = mode
        self.ehat_threshold = ehat_threshold

    # -- belief ------------------------------------------------------------- #
    def assess(self, drug_a, drug_b, effect=None) -> Assessment:
        key = frozenset((drug_a, drug_b))
        observed = self.G.has_edge(drug_a, drug_b) if (drug_a and drug_b) else False
        observed_types = ()
        type_supported = None
        if observed:
            stmts = self.edge_types.get(key, [])
            observed_types = tuple(sorted({s["effect"] for s in stmts if s["effect"]}))
            if effect is not None:
                type_supported = effect in observed_types

        if self.mode == "closed_world":
            p = 1.0 if observed else 0.0
            state = S_OBSERVED if observed else S_UNKNOWN
            return Assessment(p, state, type_supported, observed_types)

        # open-world belief
        if observed:
            return Assessment(OBSERVED_BELIEF, S_OBSERVED, type_supported, observed_types)
        if key in self.epistemic_neg:
            return Assessment(EPISTEMIC_ABSENT_BELIEF, S_EPISTEMIC_NEG, type_supported, ())
        # unknown pair: consult link prediction (if available)
        if self.belief_lp is not None:
            p = float(self.belief_lp([(drug_a, drug_b)])[0])
        else:
            p = 0.5
        state = S_PREDICTED if p >= self.ehat_threshold else S_UNKNOWN
        return Assessment(p, state, type_supported, ())

    # -- verdict ------------------------------------------------------------ #
    def verify(self, claim, abstain_lo=0.35, abstain_hi=0.65) -> Verdict:
        a = self.assess(claim.drug_a, claim.drug_b, claim.effect)
        p = a.p_interaction

        # closed-world never abstains
        if self.mode == "closed_world":
            predicted_exists = p >= 0.5
            conf = max(p, 1 - p)
            verdict = self._verdict_vs_claim(predicted_exists, claim.polarity)
            return Verdict(verdict, conf, p, a.source_state, a.type_supported)

        # open-world abstention band. Abstention is controlled PURELY by the belief
        # band [abstain_lo, abstain_hi]: the verifier answers when the calibrated
        # belief is confident either way, and abstains only in the uncertain middle.
        # (The E-hat threshold only *labels* a predicted edge for reporting; it must
        # not gate answering, or the link-prediction signal is thrown away.)
        if abstain_lo < p < abstain_hi:
            return Verdict(UNKNOWN, max(p, 1 - p), p, a.source_state, a.type_supported)

        predicted_exists = p >= 0.5
        verdict = self._verdict_vs_claim(predicted_exists, claim.polarity)
        conf = max(p, 1 - p)
        # a confirmed existence claim whose effect type is unsupported is downgraded
        if (verdict == CONFIRMED and claim.polarity == "exists"
                and a.type_supported is False and a.source_state == S_OBSERVED):
            # interaction is real but not of the claimed type -> cannot fully confirm
            verdict = UNKNOWN
        return Verdict(verdict, conf, p, a.source_state, a.type_supported)

    @staticmethod
    def _verdict_vs_claim(predicted_exists: bool, polarity: str) -> str:
        if polarity == "exists":
            return CONFIRMED if predicted_exists else REFUTED
        else:  # 'none'
            return REFUTED if predicted_exists else CONFIRMED
