"""
The online pipeline — "LLM under supervision" (plan, Section 4.2 / 4.3).

    question (+ optional drug names / OCR)
        -> entity linking to graph nodes
        -> DETERMINISTIC fact extraction from G
        -> answer generation by a PLUGGABLE LLM backend
        -> VERIFIER: every claim in the answer adjudicated against G
        -> abstention policy: unverified claims flagged / rerouted to "unknown"
        -> answer + verification map (per-claim verdicts)

The generative model is one swappable component; the verifier is the scientific
object and is model-agnostic. Backends:
    ScriptedBackend      — returns a supplied answer (demos / free-text eval; no deps)
    TransformersBackend  — the fine-tuned Qwen2.5-3B + LoRA adapter (needs torch/peft)
    OllamaBackend        — a local Ollama server
    FactTemplateBackend  — deterministic answer built from the extracted facts
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Callable

from ternary_verifier import (TernaryVerifier, CONFIRMED, REFUTED, UNKNOWN,
                              S_OBSERVED, S_PREDICTED, S_EPISTEMIC_NEG, S_UNKNOWN)
from claim_extraction import make_vocab_index, extract_claims, link_entities, Claim

_MED_SRC = Path(__file__).resolve().parent.parent / "med_assistant" / "med_assistant" / "src"


# --------------------------------------------------------------------------- #
# Backends
# --------------------------------------------------------------------------- #
class ScriptedBackend:
    """Returns a pre-supplied answer. Used for demonstrations and the free-text
    verifier evaluation (where we control the answer, including hallucinations)."""
    name = "scripted"
    def __init__(self, answer_text=""):
        self._answer = answer_text
    def set(self, text): self._answer = text
    def generate(self, question, facts_report):  # noqa
        return self._answer


class FactTemplateBackend:
    """Deterministic, dependency-free 'answer' that simply restates the extracted
    facts in prose. Always available; a safe floor when no LLM is present."""
    name = "fact_template"
    def generate(self, question, facts_report):
        if facts_report.strip():
            return ("Based on the reference data: " + facts_report.strip())
        return "No interaction records were found for the mentioned drugs."


class TransformersBackend:
    """The fine-tuned Qwen2.5-3B + LoRA adapter via med_assistant/local_llm.py."""
    name = "transformers(qwen2.5-3b+lora)"
    def __init__(self):
        if str(_MED_SRC) not in sys.path:
            sys.path.insert(0, str(_MED_SRC))
        import local_llm
        self._llm = local_llm
        if not local_llm.is_available():
            raise RuntimeError("transformers/peft/torch or adapter not available")
    def generate(self, question, facts_report):
        resp = self._llm.generate_advice_local(facts_report, user_prompt_text=question)
        return resp.text


class OllamaBackend:
    """A local Ollama server via med_assistant/llm_client.py."""
    name = "ollama"
    def __init__(self, model=None, probe=True):
        if str(_MED_SRC) not in sys.path:
            sys.path.insert(0, str(_MED_SRC))
        import llm_client
        self._llm = llm_client
        self._model = model or llm_client.DEFAULT_MODEL
        if probe and not self._server_up(llm_client):
            # Constructing the client always succeeds, so without this probe
            # auto_backend() would select Ollama when nothing is listening and
            # every answer would be the client's "start Ollama" placeholder.
            raise RuntimeError("Ollama server is not reachable")

    @staticmethod
    def _server_up(llm_client, timeout=1.5):
        import urllib.request
        host = getattr(llm_client, "DEFAULT_HOST", "http://localhost:11434")
        try:
            urllib.request.urlopen(f"{host}/api/tags", timeout=timeout).read(1)
            return True
        except Exception:
            return False

    def generate(self, question, facts_report):
        resp = self._llm.generate_advice(facts_report, model=self._model)
        return resp.text


def auto_backend():
    """Pick the best available real backend, else a deterministic fallback."""
    for ctor in (TransformersBackend, OllamaBackend):
        try:
            return ctor()
        except Exception:
            continue
    return FactTemplateBackend()


# --------------------------------------------------------------------------- #
# Supervised assistant
# --------------------------------------------------------------------------- #
@dataclass
class ClaimVerdict:
    claim: Claim
    verdict: str
    p_interaction: float
    source_state: str
    confidence: float
    explanation: str = ""


@dataclass
class SupervisedAnswer:
    question: str
    drugs: list
    facts: list
    raw_answer: str
    backend: str
    claim_verdicts: list = field(default_factory=list)
    annotated_answer: str = ""
    safety_flag: str = "ok"          # ok | contains_unknown | contains_refuted | blocked

    def summary(self):
        from collections import Counter
        c = Counter(cv.verdict for cv in self.claim_verdicts)
        return dict(c)


_TAG = {CONFIRMED: "[✓ подтверждено графом]",
        REFUTED: "[✗ ПРОТИВОРЕЧИТ графу]",
        UNKNOWN: "[? данных недостаточно]"}
_SRC_RU = {S_OBSERVED: "наблюдаемое ребро", S_PREDICTED: "предсказанное ребро",
           S_EPISTEMIC_NEG: "эвристически отсутствует", S_UNKNOWN: "зона неизвестного"}


class SupervisedAssistant:
    def __init__(self, G, edge_types, belief_lp=None, epistemic_neg=None,
                 backend=None, band=(0.2, 0.8), vocab=None, mode="open_world"):
        self.G = G
        self.edge_types = edge_types
        self.verifier = TernaryVerifier(G, edge_types, belief_lp=belief_lp,
                                        epistemic_neg=epistemic_neg or set(),
                                        mode=mode)
        self.backend = backend or FactTemplateBackend()
        self.band = band
        self.vocab = vocab or make_vocab_index(list(G.nodes()))

    # -- name resolution ---------------------------------------------------- #
    def resolve(self, name):
        """Map a user-supplied drug name onto a graph node.

        The graph is keyed by INN, so a common brand/alternative name ('Aspirin')
        is not a node ('Acetylsalicylic acid' is). Resolution order: exact node ->
        INN synonyms -> transliteration/fuzzy linker (also handles Russian input).
        Returns (node_or_None, how)."""
        if not name:
            return None, "empty"
        raw = str(name).strip()
        by_lower = getattr(self, "_by_lower", None)
        if by_lower is None:
            by_lower = {n.lower(): n for n in self.G.nodes()}
            self._by_lower = by_lower
        if raw.lower() in by_lower:
            return by_lower[raw.lower()], "exact"
        # INN synonyms from the application's curated table
        try:
            if str(_MED_SRC) not in sys.path:
                sys.path.insert(0, str(_MED_SRC))
            from synonyms import expand_with_synonyms
            for variant in expand_with_synonyms(raw):
                if variant in by_lower:
                    return by_lower[variant], "synonym"
        except Exception:
            pass
        # transliteration / fuzzy (covers Russian surface forms too)
        try:
            from ru_linking import RuLinker
            if getattr(self, "_linker", None) is None:
                self._linker = RuLinker(list(self.G.nodes()))
            r = self._linker.link(raw)
            if r.canonical:
                return r.canonical, r.stage
        except Exception:
            pass
        return None, "unresolved"

    # -- deterministic facts from the graph -------------------------------- #
    def extract_facts(self, drugs):
        facts = []
        for i in range(len(drugs)):
            for j in range(i + 1, len(drugs)):
                a, b = drugs[i], drugs[j]
                if self.G.has_edge(a, b):
                    stmts = self.edge_types.get(frozenset((a, b)), [])
                    effs = sorted({s["effect"] for s in stmts if s["effect"]})[:3]
                    facts.append(f"{a} × {b}: known interaction "
                                 f"({', '.join(effs) if effs else 'unspecified type'}).")
                else:
                    facts.append(f"{a} × {b}: no interaction on record "
                                 f"(source is incomplete; unknown, not necessarily safe).")
        return facts

    def facts_report(self, drugs, question):
        lines = [f"Drugs: {', '.join(drugs) if drugs else '(none identified)'}"]
        for f in self.extract_facts(drugs):
            lines.append("  - " + f)
        lines.append(f"User question: {question}")
        return "\n".join(lines)

    # -- the supervised answer --------------------------------------------- #
    def answer(self, question, drugs=None) -> SupervisedAnswer:
        if drugs is None:
            drugs = link_entities(question, self.vocab)
        report = self.facts_report(drugs, question)
        raw = self.backend.generate(question, report)

        claims = extract_claims(raw, self.vocab)
        lo, hi = self.band
        cvs, tags = [], []
        for c in claims:
            v = self.verifier.verify(c, abstain_lo=lo, abstain_hi=hi)
            cvs.append(ClaimVerdict(c, v.verdict, v.p_interaction,
                                    v.source_state, v.confidence, v.explanation))
            tags.append((c.raw, v.verdict, v.source_state, v.explanation))

        # build annotated answer + safety flag
        annotated_lines = []
        has_refuted = has_unknown = False
        for raw_sent, verdict, state, expl in tags:
            annotated_lines.append(f"{raw_sent}  {_TAG[verdict]} "
                                   f"({_SRC_RU.get(state, state)}; {expl})")
            has_refuted |= (verdict == REFUTED)
            has_unknown |= (verdict == UNKNOWN)
        # sentences with no drug pair pass through unannotated
        annotated = "\n".join(annotated_lines) if annotated_lines else raw

        if has_refuted:
            flag = "contains_refuted"
        elif has_unknown:
            flag = "contains_unknown"
        else:
            flag = "ok"

        return SupervisedAnswer(question, drugs, self.extract_facts(drugs), raw,
                                self.backend.name, cvs, annotated, flag)

    def safe_response(self, sa: SupervisedAnswer) -> str:
        """Apply the abstention policy: keep confirmed claims, rewrite refuted ones
        as corrections, and downgrade unknown ones to an honest disclaimer."""
        out = []
        seen = set()
        for cv in sa.claim_verdicts:
            a, b = cv.claim.drug_a, cv.claim.drug_b
            key = (frozenset((a, b)), cv.verdict)
            if key in seen:          # one answer may restate the same pair
                continue
            seen.add(key)
            if cv.verdict == CONFIRMED:
                out.append(f"• {a}–{b}: взаимодействие подтверждено справочным графом.")
            elif cv.verdict == REFUTED:
                out.append(f"• {a}–{b}: утверждение модели НЕ подтверждается графом "
                           f"(вероятность взаимодействия низкая) — отнеситесь критически.")
            else:
                out.append(f"• {a}–{b}: данных недостаточно для проверки. "
                           f"Обратитесь к врачу, не полагайтесь на этот ответ.")
        if not out:
            return ("В ответе не удалось выделить проверяемых утверждений о "
                    "взаимодействиях. Обратитесь к врачу.")
        return "\n".join(out) + "\n\n⚠️ Инструмент поддержки, не замена консультации врача."
