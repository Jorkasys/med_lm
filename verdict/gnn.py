"""
Stage 3, final rung — a graph neural encoder for graph completion.

The plan places a learned graph encoder last: hand-crafted structural features
first, then effect-type features, and only then embeddings/GNN. This module is that
final rung.

IMPLEMENTATION NOTE. The encoder is a 2-layer GraphSAGE-style message-passing
network implemented directly in NumPy with hand-derived gradients and Adam. This is
deliberate, not a workaround:
  * the graph is small (|V| = 1701) — a sparse full-graph forward pass costs
    milliseconds, so a heavyweight framework buys nothing;
  * it removes a ~2 GB dependency, making the whole study reproducible from
    `pip install numpy scipy scikit-learn`;
  * the gradients are verified against finite differences (`python gnn.py`), so
    correctness is demonstrated rather than assumed.

Architecture
    H0 = relu(X W0 + b0)
    H1 = relu(H0 Ws1 + (A H0) Wn1 + b1)          A = sym-normalised adjacency
    H2 =      H1 Ws2 + (A H1) Wn2 + b2
    score(u,v) = [H2_u * H2_v ; |H2_u - H2_v|] . w + c     (symmetric in u,v)

Node features X are *inductive* — an effect-type profile plus coarse category
proportions and log-degree — so a drug with no edges still has a representation.
That is what makes the cold-start experiment (`coldstart.py`) possible.
"""
from __future__ import annotations

import numpy as np
import scipy.sparse as sp

from config import RANDOM_SEED

# --------------------------------------------------------------------------- #
# Features
# --------------------------------------------------------------------------- #
TOP_EFFECTS_DEFAULT = 24


def choose_top_effects(profiles, k=TOP_EFFECTS_DEFAULT):
    from collections import Counter
    c = Counter()
    for prof in profiles.values():
        for eff, n in prof.items():
            c[eff] += n
    return [e for e, _ in c.most_common(k)]


def build_node_features(nodes, G, profiles, top_effects, edge_types=None):
    """X: (n, d). Effect-profile proportions + log-degree + category proportions.

    `profiles` supplies the drug's pharmacodynamic effect classes. In the cold-start
    setting these stand for label-derived pharmacology (known before any interaction
    study exists), which is why they may come from a wider source than `G`."""
    idx = {n: i for i, n in enumerate(nodes)}
    K = len(top_effects)
    eff_pos = {e: j for j, e in enumerate(top_effects)}
    X = np.zeros((len(nodes), K + 1 + 4), dtype=np.float64)

    for n in nodes:
        i = idx[n]
        prof = profiles.get(n) or {}
        tot = sum(prof.values())
        if tot > 0:
            for eff, cnt in prof.items():
                j = eff_pos.get(eff)
                if j is not None:
                    X[i, j] = cnt / tot
        X[i, K] = np.log1p(G.degree(n) if G.has_node(n) else 0)

    if edge_types is not None:
        cats = ["pharmacodynamic", "pharmacokinetic", "adverse_risk", "efficacy"]
        cpos = {c: K + 1 + j for j, c in enumerate(cats)}
        counts = {n: {c: 0 for c in cats} for n in nodes}
        for u, v in G.edges():
            for s in edge_types.get(frozenset((u, v)), []):
                c = s.get("category")
                if c in cpos:
                    counts[u][c] += 1
                    counts[v][c] += 1
        for n in nodes:
            tot = sum(counts[n].values())
            if tot:
                for c in cats:
                    X[idx[n], cpos[c]] = counts[n][c] / tot
    return X


def normalized_adjacency(nodes, G):
    """Symmetrically normalised adjacency with self-loops, as a sparse matrix."""
    idx = {n: i for i, n in enumerate(nodes)}
    n = len(nodes)
    rows, cols = [], []
    for u, v in G.edges():
        iu, iv = idx[u], idx[v]
        rows += [iu, iv]
        cols += [iv, iu]
    rows += list(range(n)); cols += list(range(n))          # self-loops
    data = np.ones(len(rows), dtype=np.float64)
    A = sp.csr_matrix((data, (rows, cols)), shape=(n, n))
    deg = np.asarray(A.sum(axis=1)).ravel()
    dinv = 1.0 / np.sqrt(np.maximum(deg, 1e-12))
    D = sp.diags(dinv)
    return (D @ A @ D).tocsr()


# --------------------------------------------------------------------------- #
# Model
# --------------------------------------------------------------------------- #
class GraphSAGELinkModel:
    def __init__(self, in_dim, hid=64, out=48, seed=RANDOM_SEED):
        rng = np.random.default_rng(seed)
        def init(a, b):
            return rng.normal(0, np.sqrt(2.0 / a), size=(a, b))
        self.P = {
            "W0": init(in_dim, hid), "b0": np.zeros(hid),
            "Ws1": init(hid, hid), "Wn1": init(hid, hid), "b1": np.zeros(hid),
            "Ws2": init(hid, out), "Wn2": init(hid, out), "b2": np.zeros(out),
            "w": np.zeros(2 * out), "c": np.zeros(1),
        }
        self.hid, self.out = hid, out
        self._adam = {k: [np.zeros_like(v), np.zeros_like(v)] for k, v in self.P.items()}
        self._t = 0

    # ---- forward ---------------------------------------------------------- #
    def embed(self, X, A, cache=None):
        P = self.P
        Z0 = X @ P["W0"] + P["b0"]; H0 = np.maximum(Z0, 0)
        M1 = A @ H0
        Z1 = H0 @ P["Ws1"] + M1 @ P["Wn1"] + P["b1"]; H1 = np.maximum(Z1, 0)
        M2 = A @ H1
        H2 = H1 @ P["Ws2"] + M2 @ P["Wn2"] + P["b2"]
        if cache is not None:
            cache.update(dict(X=X, A=A, Z0=Z0, H0=H0, M1=M1, Z1=Z1, H1=H1, M2=M2, H2=H2))
        return H2

    def pair_logits(self, H2, ui, vi):
        Hu, Hv = H2[ui], H2[vi]
        prod = Hu * Hv
        diff = np.abs(Hu - Hv)
        feat = np.concatenate([prod, diff], axis=1)
        return feat @ self.P["w"] + self.P["c"][0], feat, Hu, Hv

    # ---- loss + gradients ------------------------------------------------- #
    def loss_and_grads(self, X, A, ui, vi, y, l2=1e-5):
        cache = {}
        H2 = self.embed(X, A, cache)
        logit, feat, Hu, Hv = self.pair_logits(H2, ui, vi)
        # numerically stable BCE-with-logits
        loss = np.mean(np.maximum(logit, 0) - logit * y + np.log1p(np.exp(-np.abs(logit))))
        Pn = len(y)
        p = 1.0 / (1.0 + np.exp(-logit))
        dlogit = (p - y) / Pn

        P = self.P
        g = {k: np.zeros_like(v) for k, v in P.items()}
        g["w"] = feat.T @ dlogit
        g["c"] = np.array([dlogit.sum()])

        dfeat = dlogit[:, None] * P["w"][None, :]
        o = self.out
        dprod, ddiff = dfeat[:, :o], dfeat[:, o:]
        s = np.sign(Hu - Hv)
        dHu = dprod * Hv + ddiff * s
        dHv = dprod * Hu - ddiff * s

        dH2 = np.zeros_like(H2)
        np.add.at(dH2, ui, dHu)
        np.add.at(dH2, vi, dHv)

        H1, M2, H0, M1, Z1, Z0 = (cache["H1"], cache["M2"], cache["H0"],
                                  cache["M1"], cache["Z1"], cache["Z0"])
        dZ2 = dH2
        g["Ws2"] = H1.T @ dZ2
        g["Wn2"] = M2.T @ dZ2
        g["b2"] = dZ2.sum(0)
        dH1 = dZ2 @ P["Ws2"].T + A.T @ (dZ2 @ P["Wn2"].T)   # A symmetric

        dZ1 = dH1 * (Z1 > 0)
        g["Ws1"] = H0.T @ dZ1
        g["Wn1"] = M1.T @ dZ1
        g["b1"] = dZ1.sum(0)
        dH0 = dZ1 @ P["Ws1"].T + A.T @ (dZ1 @ P["Wn1"].T)

        dZ0 = dH0 * (Z0 > 0)
        g["W0"] = X.T @ dZ0
        g["b0"] = dZ0.sum(0)

        for k in ("W0", "Ws1", "Wn1", "Ws2", "Wn2", "w"):
            g[k] = g[k] + l2 * P[k]
            loss += 0.5 * l2 * float((P[k] ** 2).sum())
        return loss, g

    # ---- Adam ------------------------------------------------------------- #
    def step(self, grads, lr=5e-3, b1=0.9, b2=0.999, eps=1e-8):
        self._t += 1
        for k, gk in grads.items():
            m, v = self._adam[k]
            m[...] = b1 * m + (1 - b1) * gk
            v[...] = b2 * v + (1 - b2) * (gk ** 2)
            mhat = m / (1 - b1 ** self._t)
            vhat = v / (1 - b2 ** self._t)
            self.P[k] -= lr * mhat / (np.sqrt(vhat) + eps)


# --------------------------------------------------------------------------- #
# Training / scoring
# --------------------------------------------------------------------------- #
def train_gnn(nodes, G_train, profiles, edge_types, pos_pairs, neg_pairs,
              epochs=220, batch=4096, lr=5e-3, hid=64, out=48,
              top_effects=None, seed=RANDOM_SEED, verbose=False):
    idx = {n: i for i, n in enumerate(nodes)}
    top_effects = top_effects or choose_top_effects(profiles)
    X = build_node_features(nodes, G_train, profiles, top_effects, edge_types)
    A = normalized_adjacency(nodes, G_train)

    ui = np.array([idx[u] for u, v in pos_pairs] + [idx[u] for u, v in neg_pairs])
    vi = np.array([idx[v] for u, v in pos_pairs] + [idx[v] for u, v in neg_pairs])
    y = np.concatenate([np.ones(len(pos_pairs)), np.zeros(len(neg_pairs))])

    model = GraphSAGELinkModel(X.shape[1], hid=hid, out=out, seed=seed)
    rng = np.random.default_rng(seed)
    n = len(y)
    for ep in range(epochs):
        sel = rng.choice(n, size=min(batch, n), replace=False)
        loss, g = model.loss_and_grads(X, A, ui[sel], vi[sel], y[sel])
        model.step(g, lr=lr)
        if verbose and (ep % 40 == 0 or ep == epochs - 1):
            print(f"  epoch {ep:4d}  loss {loss:.4f}")
    return GNNScorer(model, nodes, X, A, top_effects)


class GNNScorer:
    """Same interface as link_prediction.Scorer: `.score(pairs) -> probabilities`."""

    def __init__(self, model, nodes, X, A, top_effects):
        self.model = model
        self.nodes = nodes
        self.idx = {n: i for i, n in enumerate(nodes)}
        self.top_effects = top_effects
        self.H2 = model.embed(X, A)     # embeddings frozen after training

    def score(self, pairs):
        pairs = list(pairs)
        if not pairs:
            return np.array([])
        ui, vi, keep = [], [], []
        for k, (u, v) in enumerate(pairs):
            if u in self.idx and v in self.idx:
                ui.append(self.idx[u]); vi.append(self.idx[v]); keep.append(k)
        out = np.full(len(pairs), 0.5)
        if not ui:
            return out
        logit, _, _, _ = self.model.pair_logits(self.H2, np.array(ui), np.array(vi))
        out[np.array(keep)] = 1.0 / (1.0 + np.exp(-logit))
        return out


class CalibratedGNNBelief:
    """Calibrated P(interaction) from the GNN, matching the belief_lp interface."""

    def __init__(self, scorer, calibrator):
        self.scorer = scorer
        self.calibrator = calibrator

    def __call__(self, pairs):
        from calibration import apply_calibrator
        return apply_calibrator(self.calibrator, self.scorer.score(pairs))


def build_calibrated_gnn_belief(scorer, G_work, n_calib=4000, seed=RANDOM_SEED):
    from calibration import fit_calibrator
    from negatives import sample_hard_negatives
    import random as _random
    edges = [tuple(e) for e in G_work.edges()]
    _random.Random(seed).shuffle(edges)
    pos = edges[:n_calib]
    neg = sample_hard_negatives(G_work, n_calib, seed=seed + 5)
    raw = scorer.score(list(pos) + list(neg))
    y = np.array([1] * len(pos) + [0] * len(neg))
    return CalibratedGNNBelief(scorer, fit_calibrator(raw, y))


# --------------------------------------------------------------------------- #
# Gradient check (correctness demonstration)
# --------------------------------------------------------------------------- #
def gradient_check(seed=0, tol=1e-5):
    rng = np.random.default_rng(seed)
    n, d = 25, 7
    X = rng.normal(size=(n, d))
    Adense = rng.random((n, n)); Adense = (Adense + Adense.T) / 2
    Adense[Adense < 0.7] = 0.0
    A = sp.csr_matrix(Adense)
    m = GraphSAGELinkModel(d, hid=6, out=5, seed=seed)
    ui = rng.integers(0, n, 12); vi = rng.integers(0, n, 12)
    y = rng.integers(0, 2, 12).astype(float)

    _, g = m.loss_and_grads(X, A, ui, vi, y)
    worst = 0.0
    for k in m.P:
        flat = m.P[k].ravel()
        for _ in range(6):
            i = int(rng.integers(0, flat.size))
            orig = flat[i]
            eps = 1e-6
            flat[i] = orig + eps; lp, _ = m.loss_and_grads(X, A, ui, vi, y)
            flat[i] = orig - eps; lm, _ = m.loss_and_grads(X, A, ui, vi, y)
            flat[i] = orig
            num = (lp - lm) / (2 * eps)
            ana = g[k].ravel()[i]
            denom = max(1.0, abs(num) + abs(ana))
            worst = max(worst, abs(num - ana) / denom)
    return worst, worst < tol


if __name__ == "__main__":
    err, ok = gradient_check()
    print(f"max relative gradient error: {err:.2e}  ->  {'PASS' if ok else 'FAIL'}")
