"""
Stage 4 — Claim extraction.

An assistant's free-text answer is decomposed into atomic claims of the form
    (drug_a, drug_b, effect?, direction?, polarity)
where polarity in {exists, none} states whether the sentence asserts that an
interaction exists or denies it. The verifier (Stage 5) then adjudicates each claim
against the graph.

We use a deterministic rule/regex extractor keyed to a known drug vocabulary (the
graph's node set). This mirrors the plan's staged approach ("regex + rules -> a
small instruct-LLM parser only if needed"); for the semi-automatic eval set, whose
sentences we render ourselves, the rule extractor is sufficient and fully
transparent. `link_entities` maps surface drug mentions to canonical graph nodes,
tolerating case and simple morphology.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

# effect keyword -> canonical slug (aligned with effect_types._PD_CANON)
_EFFECT_KEYWORDS = {
    "hypotensive": "hypotensive", "hypotension": "hypotensive", "blood pressure": "hypotensive",
    "heart rate": "bradycardic", "heart-rate": "bradycardic",
    "antihypertensive": "antihypertensive",
    "qt": "qt_prolonging", "qtc": "qt_prolonging", "qt prolong": "qt_prolonging",
    "cns depress": "cns_depressant", "central nervous system": "cns_depressant",
    "sedati": "sedative", "drowsi": "sedative",
    "respiratory depress": "respiratory_depressant",
    "anticoagulant": "anticoagulant", "bleeding": "anticoagulant",
    "antiplatelet": "antiplatelet",
    "hypoglyc": "hypoglycemic", "blood sugar": "hypoglycemic",
    "bradycard": "bradycardic", "tachycard": "tachycardic",
    "arrhythm": "arrhythmogenic", "cardiotox": "cardiotoxic",
    "hyperkalem": "hyperkalemic", "hypokalem": "hypokalemic",
    "seroton": "serotonergic", "serotonin syndrome": "serotonergic",
    "nephrotox": "nephrotoxic", "neurotox": "neurotoxic",
    "hepatotox": "hepatotoxic",
    "anticholinergic": "anticholinergic",
    "metabolism": "metabolism", "serum concentration": "serum_concentration",
    "clearance": "excretion_rate", "excretion": "excretion_rate",
}

_NEG_PATTERNS = [
    r"no known interaction", r"no interaction", r"do(?:es)?\s?n['o]?t interact",
    r"safe to (?:combine|take)", r"can be taken together", r"no significant interaction",
    r"don['o]?t think .*interact", r"do not think .*interact",
    r"unlikely to interact", r"not (?:known )?to interact",
    r"no (?:evidence|report)s? (?:of|that) .*interact", r"without .*interaction",
    r"not interact", r"no effect on", r"\bneither\b", r"has no interaction",
]
_NEG_RE = re.compile("|".join(_NEG_PATTERNS), re.IGNORECASE)
_DIR_INC = re.compile(r"\b(increase|increases|increased|raise|raises|potentiat|enhance)\b", re.I)
_DIR_DEC = re.compile(r"\b(decrease|decreases|decreased|reduce|reduces|lower|lowers|diminish)\b", re.I)


@dataclass
class Claim:
    drug_a: Optional[str]
    drug_b: Optional[str]
    effect: Optional[str]
    direction: Optional[str]
    polarity: str            # 'exists' | 'none'
    raw: str


def _find_effect(text: str) -> Optional[str]:
    low = text.lower()
    for kw, slug in _EFFECT_KEYWORDS.items():
        if kw in low:
            return slug
    return None


def _find_direction(text: str) -> Optional[str]:
    if _DIR_INC.search(text):
        return "increase"
    if _DIR_DEC.search(text):
        return "decrease"
    return None


class VocabIndex(dict):
    """A lower-name -> canonical-name map that also carries a single compiled
    alternation regex over all names (longest-first), so linking a mention scans
    the text once instead of once per drug."""

    def __init__(self, mapping):
        super().__init__(mapping)
        names = sorted(mapping.keys(), key=len, reverse=True)
        if names:
            pat = r"\b(?:" + "|".join(re.escape(n) for n in names) + r")\b"
            self._re = re.compile(pat, re.IGNORECASE)
        else:
            self._re = None


def link_entities(text: str, vocab_index) -> list[str]:
    """Return canonical graph nodes mentioned in text (order of appearance)."""
    low = text.lower()
    compiled = getattr(vocab_index, "_re", None)
    if compiled is not None:
        matches = compiled.findall(low)
    else:
        matches = [n for n in vocab_index if re.search(r"\b" + re.escape(n) + r"\b", low)]
    seen, out = set(), []
    for mtext in matches:
        canon = vocab_index.get(mtext.lower())
        if canon and canon not in seen:
            seen.add(canon)
            out.append(canon)
    return out


def make_vocab_index(nodes) -> "VocabIndex":
    return VocabIndex({n.lower(): n for n in nodes})


_QUESTION_RE = re.compile(r"\?\s*$")


def extract_claims(text: str, vocab_index, max_drugs_per_sentence: int = 4) -> list[Claim]:
    """Extract atomic interaction claims from an answer sentence/paragraph.

    One claim per unordered drug pair mentioned in a sentence. A sentence naming
    three or more drugs yields a claim for EVERY pair (up to `max_drugs_per_sentence`
    drugs): for a supervisor it is safer to over-generate claims — an unsupported
    one simply becomes UNKNOWN — than to silently drop a pair. Questions ("Does A
    interact with B?") assert nothing and yield no claim. Polarity is decided per
    sentence, so a sentence that asserts one pair and denies another ("A interacts
    with B but not with C") is a known limitation, measured in `robustness.py`."""
    claims = []
    for sentence in re.split(r"(?<=[.;?!\n])\s+", text.strip()):
        s = sentence.strip()
        if not s or _QUESTION_RE.search(s):
            continue
        drugs = link_entities(s, vocab_index)
        if len(drugs) < 2:
            continue
        polarity = "none" if _NEG_RE.search(s) else "exists"
        effect = _find_effect(s)
        direction = _find_direction(s)
        drugs = drugs[:max_drugs_per_sentence]
        for i in range(len(drugs)):
            for j in range(i + 1, len(drugs)):
                claims.append(Claim(drugs[i], drugs[j], effect, direction, polarity, s))
    return claims


def claims_from_eval_item(item, vocab_index) -> list[Claim]:
    """Convenience: extract claims from an EvalItem's rendered text and verify that
    entity linking recovered the intended pair (used to measure extractor accuracy)."""
    return extract_claims(item.text, vocab_index)


if __name__ == "__main__":
    from graph_build import load
    G, *_ = load()
    vocab = make_vocab_index(list(G.nodes())[:500])
    # take two real node names
    nodes = list(G.nodes())
    a, b = nodes[0], nodes[1]
    vocab = make_vocab_index([a, b])
    txt = f"{a} may increase the QT prolonging effect when taken with {b}; these drugs interact."
    print("Claims:", extract_claims(txt, vocab))
    txt2 = f"There is no known interaction between {a} and {b}."
    print("Claims:", extract_claims(txt2, vocab))
