"""
Stage 1 — Effect-type (tau) and direction (delta) extraction.

The DrugBank-derived `Interaction Description` field is highly templated. Empirical
analysis of all 191,541 rows shows ~7 template families that jointly cover >99% of
rows. We parse each description deterministically into:

    subject   — the drug that acts (perpetrator)
    object    — the drug that is acted upon (victim)
    effect    — canonical effect slug (tau)
    category  — {pharmacodynamic, pharmacokinetic, adverse_risk, efficacy, other}
    direction — {increase, decrease} (delta)

Design note (correction to the plan): the plan's tau taxonomy lists only
pharmacodynamic effect classes (hypotensive, QT-prolonging, ...). But the majority
of edges are pharmacokinetic ("metabolism ... decreased", "serum concentration ...
increased") or a generic adverse-effect-risk statement. We therefore use a
*two-level* taxonomy so that (a) the typed link-prediction hypothesis can be tested
on the informative pharmacodynamic subgraph, and (b) the verifier can still reason
over PK / generic edges without pretending they carry a specific PD type.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from typing import Optional

# ---------------------------------------------------------------------------
# Canonical pharmacodynamic effect vocabulary.
# Maps a raw (lower-cased, de-parenthesised) effect phrase to a canonical slug.
# Unlisted phrases fall back to a slugified form and are still counted.
# ---------------------------------------------------------------------------
_PD_CANON = {
    "hypotensive": "hypotensive",
    "orthostatic hypotensive": "hypotensive",
    "antihypertensive": "antihypertensive",
    "hypertensive": "hypertensive",
    "qtc-prolonging": "qt_prolonging",
    "qt-prolonging": "qt_prolonging",
    "central nervous system depressant": "cns_depressant",
    "cns depressant": "cns_depressant",
    "sedative": "sedative",
    "respiratory depressant": "respiratory_depressant",
    "anticoagulant": "anticoagulant",
    "antiplatelet": "antiplatelet",
    "thrombogenic": "thrombogenic",
    "hypoglycemic": "hypoglycemic",
    "hyperglycemic": "hyperglycemic",
    "bradycardic": "bradycardic",
    "tachycardic": "tachycardic",
    "arrhythmogenic": "arrhythmogenic",
    "cardiotoxic": "cardiotoxic",
    "hypokalemic": "hypokalemic",
    "hyperkalemic": "hyperkalemic",
    "hypocalcemic": "hypocalcemic",
    "hypercalcemic": "hypercalcemic",
    "hyponatremic": "hyponatremic",
    "neuroexcitatory": "neuroexcitatory",
    "stimulatory": "stimulatory",
    "serotonergic": "serotonergic",
    "atrioventricular blocking": "av_blocking",
    "av block": "av_blocking",
    "nephrotoxic": "nephrotoxic",
    "neurotoxic": "neurotoxic",
    "hepatotoxic": "hepatotoxic",
    "myopathic rhabdomyolysis": "myopathic_rhabdomyolysis",
    "neuromuscular blocking": "neuromuscular_blocking",
    "adverse neuromuscular": "neuromuscular_blocking",
    "vasoconstricting": "vasoconstricting",
    "vasodilatory": "vasodilatory",
    "bronchodilatory": "bronchodilatory",
    "bronchoconstrictor": "bronchoconstrictor",
    "fluid retaining": "fluid_retaining",
    "diuretic": "diuretic",
    "anticholinergic": "anticholinergic",
    "immunosuppressive": "immunosuppressive",
    "analgesic": "analgesic",
    "constipating": "constipating",
    "antipsychotic": "antipsychotic",
    "ototoxic": "ototoxic",
    "myelosuppressive": "myelosuppressive",
    "vasopressor": "vasopressor",
}

# Categories used to group effects at the coarse level.
CATEGORIES = ("pharmacodynamic", "pharmacokinetic", "adverse_risk", "efficacy", "other")


def _slugify(phrase: str) -> str:
    phrase = re.sub(r"\(.*?\)", "", phrase)          # drop parentheticals
    phrase = phrase.strip().lower()
    phrase = re.sub(r"[^a-z0-9]+", "_", phrase).strip("_")
    return phrase or "unspecified"


def _canon_pd(phrase: str) -> str:
    clean = re.sub(r"\(.*?\)", "", phrase).strip().lower()
    clean = re.sub(r"\s+", " ", clean)
    if clean in _PD_CANON:
        return _PD_CANON[clean]
    # try last word (e.g. "central nervous system depressant" already handled)
    return _slugify(clean)


def _norm_dir(word: str) -> str:
    """Map direction verbs/adjectives to canonical {increase, decrease}."""
    w = word.lower()
    if w in ("increase", "increased", "elevated", "higher", "raised"):
        return "increase"
    if w in ("decrease", "decreased", "reduced", "lowered", "lower"):
        return "decrease"
    return w


@dataclass(frozen=True)
class Effect:
    subject: str          # perpetrator drug (as written)
    object: str           # victim drug (as written)
    effect: str           # canonical slug (tau)
    category: str         # coarse category
    direction: Optional[str]  # 'increase' | 'decrease' | None (delta)
    template: str         # which template family matched (provenance)

    def as_dict(self):
        return asdict(self)


# ---------------------------------------------------------------------------
# Compiled template patterns, tried in priority order.
# Each returns (subject, object, raw_effect, category, direction, template_id)
# ---------------------------------------------------------------------------
_RE_PD_ACTIVITY = re.compile(
    r"^(?P<subj>.+?) may (?P<dir>increase|decrease) the (?P<eff>.+?) activit(?:y|ies) of (?P<obj>.+?)\.?$",
    re.IGNORECASE,
)
_RE_EXCRETION = re.compile(
    r"^(?P<subj>.+?) may (?P<dir>increase|decrease) the excretion rate of (?P<obj>.+?) which could result",
    re.IGNORECASE,
)
_RE_METABOLISM = re.compile(
    r"^The metabolism of (?P<obj>.+?) can be (?P<dir>increased|decreased|reduced|elevated) when combined with (?P<subj>.+?)\.?$",
    re.IGNORECASE,
)
_DIR = r"increased|decreased|reduced|elevated|lowered|raised"
_WITH = r"(?:[\w\s\-]+? (?:is|are) )?(?:used in combination with|combined with)"  # connector variants
_TAIL = r"(?: resulting in [^.]*| which could result[^.]*| leading to [^.]*)?"   # optional consequence clause
_RE_SERUM = re.compile(
    r"^The serum concentration of (?:the active metabolites of )?(?P<obj>.+?) can be (?P<dir>" + _DIR + r") when " + _WITH + r" (?P<subj>.+?)" + _TAIL + r"\.?$",
    re.IGNORECASE,
)
_RE_SERUM_ALT = _RE_SERUM  # kept for backward-compat reference
_RE_EFFICACY = re.compile(
    r"^The therapeutic efficacy of (?P<obj>.+?) can be (?P<dir>" + _DIR + r") when " + _WITH + r" (?P<subj>.+?)" + _TAIL + r"\.?$",
    re.IGNORECASE,
)
_RE_ABSORPTION = re.compile(
    r"^The (?:bioavailability|absorption|protein binding) of (?P<obj>.+?) can be (?P<dir>" + _DIR + r") when " + _WITH + r" (?P<subj>.+?)" + _TAIL + r"\.?$",
    re.IGNORECASE,
)
_RE_RISK = re.compile(
    r"^The risk or severity of (?P<eff>.+?) can be (?P<dir>" + _DIR + r") when (?P<subj>.+?) is combined with (?P<obj>.+?)\.?$",
    re.IGNORECASE,
)
_RE_RISK_TO = re.compile(
    r"^The risk of (?:a |an )?(?P<eff>.+?) to (?P<obj>.+?) (?:is|can be) (?P<dir>" + _DIR + r") when (?:it is )?combined with (?P<subj>.+?)\.?$",
    re.IGNORECASE,
)
_RE_PROTEIN_BIND = re.compile(
    r"^(?P<subj>.+?) can cause (?:a decrease|an increase) in the absorption of (?P<obj>.+?) resulting",
    re.IGNORECASE,
)


def extract(description: str) -> Optional[Effect]:
    """Parse one interaction description into an Effect, or None if unparseable."""
    if not isinstance(description, str) or not description.strip():
        return None
    d = description.strip()

    m = _RE_PD_ACTIVITY.match(d)
    if m:
        return Effect(m["subj"].strip(), m["obj"].strip(),
                      _canon_pd(m["eff"]), "pharmacodynamic",
                      m["dir"].lower(), "pd_activity")

    m = _RE_EXCRETION.match(d)
    if m:
        return Effect(m["subj"].strip(), m["obj"].strip(),
                      "excretion_rate", "pharmacokinetic",
                      m["dir"].lower(), "excretion")

    m = _RE_METABOLISM.match(d)
    if m:
        return Effect(m["subj"].strip(), m["obj"].strip(),
                      "metabolism", "pharmacokinetic",
                      _norm_dir(m["dir"]), "metabolism")

    m = _RE_SERUM.match(d)
    if m:
        return Effect(m["subj"].strip(), m["obj"].strip(),
                      "serum_concentration", "pharmacokinetic",
                      _norm_dir(m["dir"]), "serum_concentration")

    m = _RE_EFFICACY.match(d)
    if m:
        return Effect(m["subj"].strip(), m["obj"].strip(),
                      "therapeutic_efficacy", "efficacy",
                      _norm_dir(m["dir"]), "efficacy")

    m = _RE_ABSORPTION.match(d)
    if m:
        return Effect(m["subj"].strip(), m["obj"].strip(),
                      "absorption", "pharmacokinetic",
                      _norm_dir(m["dir"]), "absorption")

    m = _RE_RISK.match(d)
    if m:
        eff_raw = m["eff"].strip().lower()
        if eff_raw in ("adverse effects", "adverse effect"):
            eff = "adverse_effect_risk"
        else:
            eff = _slugify(eff_raw) + "_risk"
        return Effect(m["subj"].strip(), m["obj"].strip(),
                      eff, "adverse_risk", _norm_dir(m["dir"]), "risk_severity")

    m = _RE_RISK_TO.match(d)
    if m:
        eff = _slugify(m["eff"]) + "_risk"
        return Effect(m["subj"].strip(), m["obj"].strip(),
                      eff, "adverse_risk", _norm_dir(m["dir"]), "risk_to")

    m = _RE_PROTEIN_BIND.match(d)
    if m:
        return Effect(m["subj"].strip(), m["obj"].strip(),
                      "absorption", "pharmacokinetic", None, "protein_binding")

    return None


def extract_frame(interactions_df):
    """Vectorised-ish extraction over a DataFrame with an 'Interaction Description'
    column. Returns a new DataFrame with parsed columns and a boolean 'parsed'."""
    import pandas as pd
    rows = []
    for desc in interactions_df["Interaction Description"].astype(str):
        e = extract(desc)
        if e is None:
            rows.append({"parsed": False, "subject": None, "object": None,
                         "effect": None, "category": None, "direction": None,
                         "template": None})
        else:
            r = e.as_dict()
            r["parsed"] = True
            rows.append(r)
    return pd.DataFrame(rows)


_DIRECTION_WORDS = {
    "increase": ("increase", "increased", "elevated", "higher", "raised"),
    "decrease": ("decrease", "decreased", "reduced", "lowered", "lower"),
}


def validate_extraction(interactions_df, sample_n=300, seed=20260721):
    """Automatic correctness audit of the tau/delta extractor (plan, Stage 1 DoD).

    Coverage alone ("99.98% of rows matched a template") says nothing about whether
    the parse is RIGHT. The CSV carries an independent check: the two drug columns.
    For every parsed row we test
        (a) {subject, object} == {Drug 1, Drug 2}   (roles assigned to the right names)
        (b) the direction word implied by delta occurs in the description
        (c) for pharmacodynamic rows, the raw effect phrase occurs in the description
    and return the pass rates plus a stratified `sample_n`-row table for manual
    review (one row per template family in proportion), which is the artifact a
    human annotator signs off."""
    import random
    import pandas as pd
    rows = []
    for d1, d2, desc in zip(interactions_df["Drug 1"], interactions_df["Drug 2"],
                            interactions_df["Interaction Description"].astype(str)):
        e = extract(desc)
        if e is None:
            rows.append({"description": desc, "drug1": d1, "drug2": d2, "parsed": False,
                         "template": None, "roles_ok": None, "direction_ok": None,
                         "effect_ok": None})
            continue
        roles_ok = {str(e.subject).strip().lower(), str(e.object).strip().lower()} == \
                   {str(d1).strip().lower(), str(d2).strip().lower()}
        low = desc.lower()
        if e.direction is None:
            direction_ok = None
        else:
            direction_ok = any(w in low for w in _DIRECTION_WORDS.get(e.direction, ()))
        if e.category == "pharmacodynamic":
            # canonical slug must be traceable to a phrase in the text
            key = e.effect.replace("_", " ").split()[0]
            effect_ok = key[:5] in low
        else:
            effect_ok = None
        rows.append({"description": desc, "drug1": d1, "drug2": d2, "parsed": True,
                     "template": e.template, "subject": e.subject, "object": e.object,
                     "effect": e.effect, "category": e.category, "direction": e.direction,
                     "roles_ok": roles_ok, "direction_ok": direction_ok, "effect_ok": effect_ok})
    df = pd.DataFrame(rows)
    parsed = df[df.parsed]
    def rate(col):
        s = parsed[col].dropna()
        return float(s.mean()) if len(s) else float("nan"), int(len(s))
    roles, n_roles = rate("roles_ok")
    direc, n_dir = rate("direction_ok")
    eff, n_eff = rate("effect_ok")
    per_template = {}
    for t, g in parsed.groupby("template"):
        per_template[t] = {"n": int(len(g)), "roles_ok": float(g.roles_ok.mean())}
    summary = {
        "rows": int(len(df)), "parsed": int(df.parsed.sum()),
        "coverage": float(df.parsed.mean()),
        "roles_match_drug_columns": roles, "n_roles_checked": n_roles,
        "direction_word_present": direc, "n_direction_checked": n_dir,
        "pd_effect_phrase_present": eff, "n_effect_checked": n_eff,
        "per_template": per_template,
        "n_role_mismatches": int((parsed.roles_ok == False).sum()),
    }
    # stratified manual-review sample (proportional to template frequency)
    rng = random.Random(seed)
    sample_parts = []
    for t, g in parsed.groupby("template"):
        k = max(1, round(sample_n * len(g) / len(parsed)))
        idx = list(g.index); rng.shuffle(idx)
        sample_parts.append(parsed.loc[idx[:k]])
    sample = pd.concat(sample_parts).sample(frac=1.0, random_state=seed)
    sample = sample[["description", "drug1", "drug2", "template", "subject", "object",
                     "effect", "category", "direction", "roles_ok"]].copy()
    sample["manual_verdict"] = ""     # to be filled by the annotator
    mismatches = parsed[parsed.roles_ok == False][["description", "drug1", "drug2",
                                                   "subject", "object", "template"]].head(50)
    return summary, sample, mismatches


if __name__ == "__main__":
    import pandas as pd
    from config import INTERACTIONS_CSV
    df = pd.read_csv(INTERACTIONS_CSV)
    parsed = extract_frame(df)
    n = len(parsed)
    cov = parsed["parsed"].mean()
    print(f"Rows: {n}")
    print(f"Coverage: {cov:.4f}  ({parsed['parsed'].sum()} parsed, {(~parsed['parsed']).sum()} unparsed)")
    print("\nBy category:")
    print(parsed[parsed.parsed]["category"].value_counts())
    print("\nTop 20 effect slugs:")
    print(parsed[parsed.parsed]["effect"].value_counts().head(20))
    print("\nSample of UNPARSED descriptions:")
    unparsed_idx = parsed.index[~parsed["parsed"]][:15]
    for i in unparsed_idx:
        print("  -", df["Interaction Description"].iloc[i][:100])
