# -*- coding: utf-8 -*-
"""Russian-language, grayscale-readable figures for the framework article (VAK).

    python make_article_figures.py          # -> paper/figures_article/fig{1..4}_*.png

Numbers come from ../artifacts/tables. Risk-coverage curves are not stored by the
pipeline, so they are recomputed once for the headline split with exactly the
pipeline's protocol (build_eval_split -> build_split_belief -> evaluate) and cached in
artifacts/tables/risk_coverage_curves.csv.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle
from matplotlib.ticker import FuncFormatter

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TAB = ROOT / "artifacts" / "tables"
OUT = HERE / "figures_article"
OUT.mkdir(exist_ok=True)
RC_CSV = TAB / "risk_coverage_curves.csv"

plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["Times New Roman", "DejaVu Serif"],
    "mathtext.fontset": "stix",
    "font.size": 10, "axes.titlesize": 10, "axes.labelsize": 10,
    "legend.fontsize": 9, "xtick.labelsize": 9, "ytick.labelsize": 9,
    "axes.spines.top": False, "axes.spines.right": False,
    "savefig.dpi": 300, "savefig.bbox": "tight", "figure.facecolor": "white",
})
DARK, MID, LIGHT = "#2b2b2b", "#7a7a7a", "#c8c8c8"


def comma_axes(ax):
    f = FuncFormatter(lambda v, pos: ("%g" % round(v, 4)).replace(".", ","))
    ax.xaxis.set_major_formatter(f)
    ax.yaxis.set_major_formatter(f)


def comma(x, d=2):
    return f"{x:.{d}f}".replace(".", ",")


# --------------------------------------------------------------------------- data
def compute_rc_curves(step=10):
    """Recompute the headline-split risk-coverage curves (pipeline protocol)."""
    sys.path.insert(0, str(ROOT / "verdict"))
    os.chdir(ROOT / "verdict")
    import pipeline
    from eval_set import pairs_of
    from link_prediction import build_split_belief
    from ternary_verifier import TernaryVerifier
    from baselines import closed_world_verifier
    from abstention_policy import evaluate
    from calibration import area_under_rc
    from config import RANDOM_SEED

    G, edge_types, *_ = pipeline._load_all()
    split = pipeline.build_eval_split(G, edge_types, n_each=2500)
    items = split["items"]
    band = tuple(json.load(open(TAB / "calibration.json"))["operating_band"])
    belief = build_split_belief(split["G_work"], edge_types, avoid=pairs_of(items),
                                seed=RANDOM_SEED, n_train=20000)
    claims_of = pipeline._claims_of_factory(G)
    m = evaluate(TernaryVerifier(split["G_work"], split["et_work"], belief_lp=belief,
                                 mode="open_world"), items, claims_of, band=band)
    b = evaluate(closed_world_verifier(split["G_work"], split["et_work"]), items, claims_of, band=band)
    rows = []
    for system, res in (("model", m), ("closed_world", b)):
        for subset, cov, risk in (("all", res["_rc_coverage"], res["_rc_risk"]),
                                  ("U", res["_rc_coverage_U"], res["_rc_risk_U"])):
            aurc = area_under_rc(cov, risk)
            idx = np.unique(np.r_[np.arange(0, len(cov), step), len(cov) - 1])
            rows += [{"system": system, "subset": subset, "coverage": float(cov[i]),
                      "risk": float(risk[i]), "aurc": aurc} for i in idx]
    df = pd.DataFrame(rows)
    df.to_csv(RC_CSV, index=False)
    summ = pd.read_csv(TAB / "verification_summary.csv").set_index("metric")
    for system, col in (("model", "VERDICT (open-world)"), ("closed_world", "baseline (closed-world)")):
        for subset, key in (("all", "aurc"), ("U", "aurc_U")):
            got = df[(df.system == system) & (df.subset == subset)].aurc.iloc[0]
            print(f"  AURC {system:12s} {subset:3s}: recomputed {got:.4f}  table {summ.loc[key, col]:.4f}")
    return df


def load_rc():
    if RC_CSV.exists():
        return pd.read_csv(RC_CSV)
    print("risk-coverage curves not cached; recomputing the headline split (~2 min) ...")
    return compute_rc_curves()


# --------------------------------------------------------------------------- fig 1
def box(ax, x, y, w, h, text, fill="white", lw=1.0, fs=9.5):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08",
                                fc=fill, ec=DARK, lw=lw))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs, linespacing=1.25)


def arrow(ax, x1, y1, x2, y2):
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                arrowprops=dict(arrowstyle="-|>", color=DARK, lw=1.0, shrinkA=0, shrinkB=0))


def fig_scheme(band):
    lo, hi = band
    fig = plt.figure(figsize=(6.9, 4.4))
    ax = fig.add_axes([0.0, 0.40, 1.0, 0.60])                     # (a) scheme
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 4.1)
    ax.axis("off")
    ax.text(0.0, 4.05, "а", fontsize=11, style="italic", weight="bold", va="top")
    box(ax, 0.25, 2.55, 1.95, 1.05, "Ответ\nязыковой модели")
    box(ax, 2.75, 2.55, 2.1, 1.05, "Атомарные\nутверждения\n$c=(a,b,t,d,\\pi)$")
    box(ax, 5.4, 2.55, 1.85, 1.05, "Вера\n$p(a,b)$", fill="#efefef", lw=1.3)
    box(ax, 7.8, 2.55, 2.05, 1.05, "Вердикт $v(c)$:\nподтверждено /\nпротиворечит /\nнеизвестно", fs=9)
    arrow(ax, 2.2, 3.075, 2.75, 3.075)
    arrow(ax, 4.85, 3.075, 5.4, 3.075)
    arrow(ax, 7.25, 3.075, 7.8, 3.075)
    box(ax, 2.6, 0.3, 2.6, 1.4, "Источник\n$G=(V,E,\\tau,\\delta)$\n$(a,b)\\in E:\\ p=p_E$", fs=9)
    box(ax, 5.75, 0.3, 3.0, 1.4,
        "Модель оценки $s$ и\nкалибровка $g$\n$(a,b)\\notin E:\\ p=\\kappa(g(s(a,b)))$", fs=9)
    arrow(ax, 4.55, 1.7, 5.75, 2.55)
    arrow(ax, 6.75, 1.7, 6.55, 2.55)
    ax.text(8.83, 2.35, "правило (5),\nполоса $(\\lambda_{lo},\\lambda_{hi})$", ha="center", va="top",
            fontsize=8.5, style="italic", color=MID)

    bx = fig.add_axes([0.06, 0.03, 0.9, 0.31])                    # (b) belief axis
    bx.set_xlim(-0.02, 1.02)
    bx.set_ylim(-1.2, 1.3)
    bx.axis("off")
    bx.text(-0.065, 1.25, "б", fontsize=11, style="italic", weight="bold", va="top")
    y0, h = 0.0, 0.55
    bx.add_patch(Rectangle((0, y0), lo, h, fc=MID, ec=DARK, lw=0.8))
    bx.add_patch(Rectangle((lo, y0), hi - lo, h, fc="white", ec=DARK, lw=0.8, hatch="////"))
    bx.add_patch(Rectangle((hi, y0), 1 - hi, h, fc=DARK, ec=DARK, lw=0.8))
    bx.text(lo / 2, y0 + h + 0.12, "противоречит", ha="center", va="bottom", fontsize=8.5)
    bx.text((lo + hi) / 2, y0 + h / 2, "неизвестно (воздержание)", ha="center", va="center", fontsize=9,
            bbox=dict(fc="white", ec="none", pad=1.5))
    bx.text((hi + 1) / 2, y0 + h + 0.12, "подтверждено", ha="center", va="bottom", fontsize=8.5)
    for v, lab in ((0, "0"), (lo, comma(lo, 3)), (0.5, "0,5"), (hi, comma(hi, 3)), (1, "1")):
        bx.plot([v, v], [y0 - 0.06, y0], color=DARK, lw=0.8)
        bx.text(v, y0 - 0.12, lab, ha="center", va="top", fontsize=8.5)
    for v, lab in ((0.10, "0,10"), (0.75, "0,75")):
        bx.plot([v], [y0 - 0.66], marker="^", color=DARK, ms=5)
        bx.text(v, y0 - 0.8, lab, ha="center", va="top", fontsize=8)
    bx.text(0.43, y0 - 0.66, "пороги правила (6) при $c_m=5,\\ c_{fp}=2,\\ c_a=0{,}5$",
            ha="center", va="center", fontsize=8.5)
    bx.text(1.0, y0 + h + 0.6, "$p$", ha="right", va="bottom", fontsize=10)
    path = OUT / "fig1_scheme.png"
    fig.savefig(path)
    plt.close(fig)
    return path


# --------------------------------------------------------------------------- fig 2
def fig_verdicts():
    pk = pd.read_csv(TAB / "per_kind_verdicts.csv")
    kinds = [("in_source_true", "К"), ("heldout_true", "И"), ("negative", "О")]
    systems = [("baseline", "закрытый мир"), ("VERDICT", "предлагаемая модель")]
    rows, labels = [], []
    for kcode, klab in kinds:
        for scode, slab in systems:
            r = pk[(pk.system == scode) & (pk.item_kind == kcode)].iloc[0]
            tot = r.confirmed + r.refuted + r.unknown
            rows.append((100 * r.confirmed / tot, 100 * r.unknown / tot, 100 * r.refuted / tot))
            labels.append(f"класс {klab}: {slab}")
    rows = np.array(rows)
    fig, ax = plt.subplots(figsize=(6.6, 3.2))
    y = np.array([7, 6, 4.5, 3.5, 2, 1], float)
    styles = [dict(color=DARK, edgecolor=DARK, label="подтверждено"),
              dict(color="white", edgecolor=DARK, hatch="////", label="неизвестно"),
              dict(color=LIGHT, edgecolor=DARK, label="противоречит")]
    left = np.zeros(len(rows))
    for j, st in enumerate(styles):
        ax.barh(y, rows[:, j], left=left, height=0.75, linewidth=0.7, **st)
        for yi, l, v in zip(y, left, rows[:, j]):
            if v >= 7:
                ax.text(l + v / 2, yi, f"{v:.0f}", ha="center", va="center", fontsize=8.5,
                        color="white" if j == 0 else DARK,
                        bbox=dict(fc="white", ec="none", pad=0.6) if j == 1 else None)
        left += rows[:, j]
    ax.set_yticks(y)
    ax.set_yticklabels(labels)
    ax.set_xlim(0, 100)
    ax.set_xlabel("доля утверждений класса, %")
    ax.legend(loc="upper center", bbox_to_anchor=(0.4, -0.22), ncol=3, frameon=False)
    path = OUT / "fig2_verdicts.png"
    fig.savefig(path)
    plt.close(fig)
    return path


# --------------------------------------------------------------------------- fig 3
def fig_risk_coverage(rc):
    summ = pd.read_csv(TAB / "verification_summary.csv").set_index("metric")
    phi_u = summ.loc["coverage_answered_U", "VERDICT (open-world)"]
    risk_u = 1 - summ.loc["selective_accuracy_U", "VERDICT (open-world)"]
    fig, ax = plt.subplots(figsize=(6.0, 3.6))
    spec = [("model", "U", "-", DARK, "предлагаемая модель, пары вне источника"),
            ("model", "all", "--", DARK, "предлагаемая модель, все утверждения"),
            ("closed_world", "U", "-", MID, "закрытый мир, пары вне источника"),
            ("closed_world", "all", "--", MID, "закрытый мир, все утверждения")]
    for system, subset, ls, col, lab in spec:
        d = rc[(rc.system == system) & (rc.subset == subset)]
        ax.plot(d.coverage, d.risk, ls=ls, color=col, lw=1.4, label=lab)
    ax.axhline(0.05, color=MID, lw=0.8, ls=":")
    ax.text(0.005, 0.06, "$\\rho=5\\%$", fontsize=8.5, color=MID)
    ax.plot([phi_u], [risk_u], marker="o", ms=6, mfc="white", mec=DARK, mew=1.4, zorder=5)
    ax.annotate("рабочая точка", (phi_u, risk_u), xytext=(phi_u + 0.05, risk_u + 0.09), fontsize=8.5,
                arrowprops=dict(arrowstyle="-", color=DARK, lw=0.7))
    ax.set_xlim(0, 1)
    ax.set_ylim(-0.01, 0.62)
    ax.set_xlabel("покрытие $\\varphi$ (доля принятых решений)")
    ax.set_ylabel("селективный риск $R$")
    ax.legend(loc="upper left", bbox_to_anchor=(0.03, 0.47), frameon=False, fontsize=8.3)
    comma_axes(ax)
    path = OUT / "fig3_risk_coverage.png"
    fig.savefig(path)
    plt.close(fig)
    return path


# --------------------------------------------------------------------------- fig 4
def fig_completeness():
    abl = pd.read_csv(TAB / "ablation.csv").sort_values("completeness")
    comp = (100 * abl.completeness).round().astype(int)
    fig, axes = plt.subplots(1, 2, figsize=(6.8, 2.7))
    panels = [("baseline_miss", "method_miss", "доля пропусков", "а"),
              ("baseline_cost", "method_cost", "средняя цена ошибки $C$", "б")]
    for ax, (cb, cm, ylab, tag) in zip(axes, panels):
        ax.plot(comp, abl[cb], marker="s", ms=4.5, color=MID, lw=1.3, label="закрытый мир")
        ax.plot(comp, abl[cm], marker="o", ms=4.5, color=DARK, lw=1.3, label="предлагаемая модель")
        ax.set_xlabel("полнота источника, %")
        ax.set_ylabel(ylab)
        ax.set_xticks(list(comp))
        ax.text(-0.02, 1.08, tag, transform=ax.transAxes, fontsize=11, style="italic", weight="bold")
        comma_axes(ax)
    axes[0].legend(frameon=False, loc="upper right")
    fig.tight_layout(w_pad=2.5)
    path = OUT / "fig4_completeness.png"
    fig.savefig(path)
    plt.close(fig)
    return path


if __name__ == "__main__":
    band = json.load(open(TAB / "calibration.json"))["operating_band"]
    rc = load_rc()
    for p in (fig_scheme(band), fig_verdicts(), fig_risk_coverage(rc), fig_completeness()):
        print("wrote", p)
