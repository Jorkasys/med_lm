"""Central configuration: paths and shared constants."""
from pathlib import Path

# --- Repository layout -------------------------------------------------------
# verdict/ lives at <repo>/verdict ; data lives inside the existing app tree.
REPO_ROOT = Path(__file__).resolve().parent.parent

DATA_DIR = REPO_ROOT / "med_assistant" / "med_assistant" / "data"
MEDICINE_CSV = DATA_DIR / "Medicine_Details.csv"
INTERACTIONS_CSV = DATA_DIR / "db_drug_interactions.csv"

ARTIFACTS_DIR = REPO_ROOT / "artifacts"
FIG_DIR = ARTIFACTS_DIR / "figures"
TABLE_DIR = ARTIFACTS_DIR / "tables"
CACHE_DIR = ARTIFACTS_DIR / "cache"

for _d in (ARTIFACTS_DIR, FIG_DIR, TABLE_DIR, CACHE_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# --- Reproducibility ---------------------------------------------------------
RANDOM_SEED = 20260721

# --- Matplotlib defaults (consistent, publication-ready figures) -------------
def apply_plot_style():
    import matplotlib as mpl
    mpl.rcParams.update({
        "figure.dpi": 120,
        "savefig.dpi": 160,
        "savefig.bbox": "tight",
        "font.size": 11,
        "axes.titlesize": 12,
        "axes.titleweight": "bold",
        "axes.labelsize": 11,
        "axes.grid": True,
        "grid.alpha": 0.25,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "legend.frameon": False,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
    })

# A colour-blind-safe qualitative palette (Okabe-Ito).
PALETTE = {
    "confirmed": "#009E73",   # green
    "refuted":   "#D55E00",   # vermilion
    "unknown":   "#0072B2",   # blue
    "method":    "#0072B2",
    "baseline":  "#D55E00",
    "grey":      "#999999",
    "accent":    "#CC79A7",
    "gold":      "#E69F00",
}
