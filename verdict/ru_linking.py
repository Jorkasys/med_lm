"""
Stage 8 / Track 2 — Russian drug-entity linking under noise (paper P1).

Task: map a Russian surface form — as typed by a patient or produced by OCR of a
package — onto a canonical node of the interaction graph (an English INN).

Three sources of difficulty, per the plan:
  1. morphology  — Russian declension: «Аспирином», «Аспирина», «Кислоты»
  2. transliteration — most INNs enter Russian by systematic transliteration
     (Warfarin -> Варфарин, Metformin -> Метформин); a dictionary can never cover
     them all, but the mapping is *rule-governed* and therefore learnable
  3. OCR noise — Cyrillic confusions (и/н, п/л, ш/щ, о/0, з/3 ...)

Key design idea: rather than trying to invert transliteration exactly, both the
Russian input and the English graph node are projected into one **shared normalised
skeleton space** (`skeleton()`), where the systematic RU/EN spelling divergences
(ph/ф, w/в, c/к/ц, x/кс, y/и, h/г, doubled letters, trailing -e) collapse. Matching
then happens in that space, exactly and then fuzzily.

The linker is a cascade of independently switchable stages, so each one's
contribution can be ablated:

    exact_dict -> morph -> translit(skeleton) -> fuzzy(skeleton)
"""
from __future__ import annotations

import re
import random
import unicodedata
from dataclasses import dataclass
from typing import Optional

try:
    from rapidfuzz import process as _rf_process, fuzz as _rf_fuzz
    _HAVE_RF = True
except ImportError:                                          # pragma: no cover
    _HAVE_RF = False
    import difflib

# --------------------------------------------------------------------------- #
# 1. Transliteration into a shared skeleton space
# --------------------------------------------------------------------------- #
_CYR2LAT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "i", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh",
    "ъ": "", "ы": "i", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}


def cyr_to_lat(text: str) -> str:
    text = text.lower()
    return "".join(_CYR2LAT.get(ch, ch) for ch in text)


def skeleton(name: str) -> str:
    """Project a drug name (Cyrillic or Latin) into a normalised comparison space.

    The rules collapse exactly the divergences that separate an English INN from its
    Russian transliteration, so that e.g.
        'Warfarin'  -> 'varfarin'   and   'Варфарин'  -> 'varfarin'
        'Cefalexin' -> 'tsefaleksin' and  'Цефалексин'-> 'tsefaleksin'
    """
    s = unicodedata.normalize("NFKD", str(name)).lower().strip()
    if re.search(r"[а-яё]", s):
        s = cyr_to_lat(s)
    s = re.sub(r"[^a-z]", "", s)
    if not s:
        return ""
    # digraphs first (order matters)
    s = s.replace("ph", "f").replace("th", "t")
    s = s.replace("sch", "sh").replace("shh", "sh")
    s = s.replace("ck", "k").replace("qu", "kv")
    # c -> ts before front vowels, else k
    s = re.sub(r"c(?=[eiy])", "ts", s)
    s = s.replace("c", "k")
    s = s.replace("x", "ks").replace("w", "v").replace("j", "i")
    s = s.replace("y", "i")
    # Russian renders Greek/Latin 'h' as 'г'
    s = re.sub(r"(?<![cs])h", "g", s)
    s = s.replace("ee", "i").replace("oo", "u")
    s = re.sub(r"(.)\1+", r"\1", s)          # collapse doubled letters
    s = re.sub(r"e$", "", s)                 # drop silent trailing -e
    return s


# EN -> RU transliteration, used to *generate* realistic Russian forms for the
# benchmark (see ru_benchmark.py). Applied longest-pattern-first.
_EN2RU_RULES = [
    ("sch", "ш"), ("tch", "ч"), ("ph", "ф"), ("th", "т"), ("ch", "х"),
    ("sh", "ш"), ("ck", "к"), ("qu", "кв"), ("ee", "и"), ("oo", "у"),
    ("ou", "у"), ("au", "ау"), ("ei", "ей"), ("ay", "ай"), ("oy", "ой"),
    ("x", "кс"), ("w", "в"), ("j", "дж"),
    ("a", "а"), ("b", "б"), ("d", "д"), ("e", "е"), ("f", "ф"), ("g", "г"),
    ("i", "и"), ("k", "к"), ("l", "л"), ("m", "м"), ("n", "н"), ("o", "о"),
    ("p", "п"), ("r", "р"), ("s", "с"), ("t", "т"), ("u", "у"), ("v", "в"),
    ("y", "и"), ("z", "з"),
]


def en_to_ru(name: str) -> str:
    """Generate the conventional Russian spelling of an English INN."""
    s = re.sub(r"[^a-zA-Z]", "", str(name)).lower()
    if not s:
        return ""
    s = re.sub(r"e$", "", s)                       # amiodarone -> amiodaron
    out, i = [], 0
    while i < len(s):
        if s[i] == "c":                            # context-sensitive c
            out.append("ц" if i + 1 < len(s) and s[i + 1] in "eiy" else "к")
            i += 1
            continue
        if s[i] == "h":                            # h -> г initially, else silent
            out.append("г" if i == 0 else "")
            i += 1
            continue
        for pat, rep in _EN2RU_RULES:
            if s.startswith(pat, i):
                out.append(rep)
                i += len(pat)
                break
        else:
            i += 1
    return "".join(out)


# --------------------------------------------------------------------------- #
# 2. Russian morphology
# --------------------------------------------------------------------------- #
_CASE_ENDINGS = ["ами", "ями", "ом", "ем", "ой", "ей", "ах", "ях", "ов", "ев",
                 "у", "ю", "а", "я", "ы", "и", "е"]

try:
    import pymorphy3 as _pm
    _MORPH = _pm.MorphAnalyzer()
except Exception:                                            # pragma: no cover
    _MORPH = None


def morph_variants(token: str) -> list[str]:
    """Candidate lemmas / stems for a Russian token.

    Returns a *set* of candidates rather than one answer: drug names are not in
    general dictionaries, so we combine pymorphy3's normal form (when it helps)
    with plain suffix stripping, and let the matcher decide."""
    t = token.lower().strip()
    out = [t]
    if _MORPH is not None:
        try:
            for p in _MORPH.parse(t)[:3]:
                nf = p.normal_form
                if nf and nf != t:
                    out.append(nf)
        except Exception:
            pass
    for end in _CASE_ENDINGS:
        if t.endswith(end) and len(t) - len(end) >= 4:
            out.append(t[: -len(end)])
    seen, uniq = set(), []
    for v in out:
        if v and v not in seen:
            seen.add(v)
            uniq.append(v)
    return uniq


# --------------------------------------------------------------------------- #
# 3. OCR noise model (used to build the noisy benchmark, and as documentation of
#    the failure modes the linker must survive)
# --------------------------------------------------------------------------- #
_OCR_CONFUSIONS = {
    "и": ["н", "п"], "н": ["и", "п"], "п": ["л", "н"], "л": ["п"],
    "ш": ["щ"], "щ": ["ш"], "о": ["0", "с"], "с": ["о", "e"],
    "з": ["3"], "б": ["6"], "е": ["ё", "c"], "ё": ["е"],
    "г": ["т", "г"], "т": ["г", "m"], "м": ["н"], "к": ["х", "к"],
    "х": ["к"], "р": ["п", "p"], "у": ["y"], "а": ["a"], "в": ["b"],
}


def add_ocr_noise(text: str, severity: float = 0.15, seed: int = 0) -> str:
    """Corrupt a string the way Cyrillic OCR does: confusable glyphs, dropped and
    doubled characters. `severity` is the approximate per-character error rate."""
    rng = random.Random(seed)
    out = []
    for ch in text:
        r = rng.random()
        if r < severity * 0.6 and ch in _OCR_CONFUSIONS:
            out.append(rng.choice(_OCR_CONFUSIONS[ch]))
        elif r < severity * 0.8:
            continue                                   # dropped glyph
        elif r < severity * 0.9:
            out.append(ch); out.append(ch)             # doubled glyph
        else:
            out.append(ch)
    return "".join(out) or text


# --------------------------------------------------------------------------- #
# 4. The cascade linker
# --------------------------------------------------------------------------- #
@dataclass
class LinkResult:
    query: str
    canonical: Optional[str]      # canonical graph node, or None if abstained
    stage: str                    # which stage resolved it
    score: float                  # 0..100


ALL_STAGES = ("exact_dict", "morph", "translit", "fuzzy")


class RuLinker:
    """Cascade linker. `stages` selects which components are active, so each stage's
    marginal contribution can be measured by ablation."""

    def __init__(self, graph_nodes, ru_dict=None, stages=ALL_STAGES,
                 fuzzy_cutoff=86):
        self.stages = tuple(stages)
        self.fuzzy_cutoff = fuzzy_cutoff
        self.nodes = list(graph_nodes)

        # canonical index: lowercase english name -> node
        self.by_lower = {n.lower(): n for n in self.nodes}

        # skeleton index: skeleton -> node (first wins; collisions are rare)
        self.by_skel = {}
        for n in self.nodes:
            self.by_skel.setdefault(skeleton(n), n)
        self.skel_keys = list(self.by_skel.keys())

        # Russian dictionary: ru surface -> english name -> node (if resolvable)
        self.ru_dict = {}
        for ru, en in (ru_dict or {}).items():
            node = self.by_lower.get(str(en).lower())
            if node is None:
                node = self.by_skel.get(skeleton(en))
            if node is not None:
                self.ru_dict[ru.lower()] = node

    # -- helpers ------------------------------------------------------------ #
    def _fuzzy_skeleton(self, skel):
        if not skel:
            return None, 0.0
        if _HAVE_RF:
            m = _rf_process.extractOne(skel, self.skel_keys,
                                       scorer=_rf_fuzz.ratio,
                                       score_cutoff=self.fuzzy_cutoff)
            if m:
                return self.by_skel[m[0]], float(m[1])
            return None, 0.0
        best, best_s = None, 0.0                                # pragma: no cover
        for k in self.skel_keys:
            s = difflib.SequenceMatcher(None, skel, k).ratio() * 100
            if s > best_s:
                best, best_s = k, s
        if best is not None and best_s >= self.fuzzy_cutoff:
            return self.by_skel[best], best_s
        return None, 0.0

    # -- main --------------------------------------------------------------- #
    def link(self, query: str) -> LinkResult:
        q = str(query).lower().strip()
        q = re.sub(r"\s+", " ", q)

        # 0. an English name given directly
        if q in self.by_lower:
            return LinkResult(query, self.by_lower[q], "exact_en", 100.0)

        # 1. dictionary of curated Russian forms
        if "exact_dict" in self.stages and q in self.ru_dict:
            return LinkResult(query, self.ru_dict[q], "exact_dict", 100.0)

        # 2. morphological normalisation, then dictionary again
        if "morph" in self.stages:
            for cand in morph_variants(q):
                if cand in self.ru_dict:
                    return LinkResult(query, self.ru_dict[cand], "morph", 97.0)
                if cand in self.by_lower:
                    return LinkResult(query, self.by_lower[cand], "morph", 97.0)

        # 3. transliteration into the shared skeleton space (exact skeleton hit)
        if "translit" in self.stages:
            cands = morph_variants(q) if "morph" in self.stages else [q]
            for cand in cands:
                node = self.by_skel.get(skeleton(cand))
                if node is not None:
                    return LinkResult(query, node, "translit", 95.0)

        # 4. fuzzy match in skeleton space (absorbs OCR noise)
        if "fuzzy" in self.stages:
            cands = morph_variants(q) if "morph" in self.stages else [q]
            best, best_s = None, 0.0
            for cand in cands:
                node, s = self._fuzzy_skeleton(skeleton(cand))
                if node is not None and s > best_s:
                    best, best_s = node, s
            if best is not None:
                return LinkResult(query, best, "fuzzy", best_s)

        return LinkResult(query, None, "abstain", 0.0)


class BaselineLinker:
    """The comparison point required by the plan ("сравнить с текущим rapidfuzz").

    This is not a strawman: it calls the shipping application's own
    `synonyms.translate_ru_to_en`, which already performs dictionary lookup WITH
    optional Russian case endings, and then applies rapidfuzz over the raw drug
    names exactly as `data_preparation.build_drug_alias_map` does. What it lacks —
    and what this track adds — is a shared transliteration space."""

    def __init__(self, graph_nodes, ru_dict=None, fuzzy_cutoff=86):
        self.nodes = list(graph_nodes)
        self.by_lower = {n.lower(): n for n in self.nodes}
        self.keys = list(self.by_lower.keys())
        self.fuzzy_cutoff = fuzzy_cutoff
        self.ru_dict = {}
        for ru, en in (ru_dict or {}).items():
            node = self.by_lower.get(str(en).lower())
            if node is not None:
                self.ru_dict[ru.lower()] = node
        self._translate = None
        try:
            import sys
            from pathlib import Path
            src = (Path(__file__).resolve().parent.parent / "med_assistant"
                   / "med_assistant" / "src")
            if str(src) not in sys.path:
                sys.path.insert(0, str(src))
            import synonyms as _syn
            self._translate = _syn.translate_ru_to_en
        except Exception:
            pass

    def link(self, query: str) -> LinkResult:
        q = str(query).lower().strip()
        if q in self.by_lower:
            return LinkResult(query, self.by_lower[q], "exact_en", 100.0)
        if q in self.ru_dict:
            return LinkResult(query, self.ru_dict[q], "exact_dict", 100.0)
        # the application's dictionary lookup with Russian case endings
        if self._translate is not None:
            try:
                translated, repl = self._translate(q)
                if repl:
                    node = self.by_lower.get(str(translated).lower().strip())
                    if node is not None:
                        return LinkResult(query, node, "app_dict_morph", 97.0)
            except Exception:
                pass
        if _HAVE_RF:
            m = _rf_process.extractOne(q, self.keys, scorer=_rf_fuzz.WRatio,
                                       score_cutoff=self.fuzzy_cutoff)
            if m:
                return LinkResult(query, self.by_lower[m[0]], "fuzzy", float(m[1]))
        return LinkResult(query, None, "abstain", 0.0)


if __name__ == "__main__":
    pairs = [("Warfarin", "Варфарин"), ("Metformin", "Метформин"),
             ("Cefalexin", "Цефалексин"), ("Heparin", "Гепарин"),
             ("Ibuprofen", "Ибупрофен"), ("Azithromycin", "Азитромицин"),
             ("Amiodarone", "Амиодарон"), ("Diclofenac", "Диклофенак")]
    print(f"{'english':<16}{'generated RU':<18}{'skel(en)':<16}{'skel(ru)':<16} match")
    for en, ru in pairs:
        gen = en_to_ru(en)
        se, sr = skeleton(en), skeleton(ru)
        print(f"{en:<16}{gen:<18}{se:<16}{sr:<16} {'OK' if se == sr else 'DIFF'}")
