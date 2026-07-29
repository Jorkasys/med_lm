"""
Stage 2 — Negative pairs.

Two *distinct* notions of "no edge" are needed, and conflating them poisons both
prediction and evaluation (plan, Stage 2 warning). We separate them explicitly:

1. LP negatives (`sample_lp_negatives`): non-edges used to train/evaluate the link
   predictor. These are a *sample* of U; they are treated as "no observed edge",
   NOT as "known absent". Standard link-prediction protocol. We offer:
     - uniform    : random non-edges
     - degree_matched : non-edges whose endpoints have degrees similar to the
       positive edges, so the classifier cannot win by exploiting degree alone.

2. Epistemic negatives E- (`build_epistemic_negatives`): the narrow, *documented*
   set the verifier may treat as evidence of absence.

   CORRECTION TO THE PLAN. In an open, DrugBank-derived source there is no
   gold "verified absent" list; asserting one would re-introduce the closed-world
   error the whole project attacks. We therefore build E- as an explicitly
   heuristic, clearly-flagged set: pairs of *well-studied* drugs (both with high
   degree, i.e. many recorded interactions) that are nonetheless unconnected.
   Rationale: if two heavily-documented drugs interacted, the interaction would
   very likely already be recorded; their absence is weak but non-vacuous evidence.
   E- is small, is never mixed with observed edges, and enters verification only as
   a low-confidence "refuted" signal. This is a modelling choice, stated as such.
"""
from __future__ import annotations

import random
import numpy as np


def adjacency_sets(G):
    return {n: set(G.neighbors(n)) for n in G.nodes()}


def sample_lp_negatives(G, n, strategy="degree_matched", seed=0, avoid=None):
    """Sample `n` non-edges from G. `avoid` is an optional set of frozenset pairs
    to exclude (e.g. already-sampled negatives)."""
    rng = random.Random(seed)
    nodes = list(G.nodes())
    adj = adjacency_sets(G)
    avoid = avoid or set()
    neg = set()

    if strategy == "degree_matched":
        # bucket nodes by degree decile to match the positive-edge degree profile
        degs = np.array([G.degree(x) for x in nodes])
        order = np.argsort(degs)
        nodes_by_deg = [nodes[i] for i in order]
        attempts = 0
        max_attempts = n * 60
        while len(neg) < n and attempts < max_attempts:
            attempts += 1
            # pick two nodes biased toward similar degree by sampling nearby ranks
            i = rng.randrange(len(nodes_by_deg))
            span = max(1, len(nodes_by_deg) // 10)
            j = min(len(nodes_by_deg) - 1, max(0, i + rng.randint(-span, span)))
            u, v = nodes_by_deg[i], nodes_by_deg[j]
            if u == v:
                continue
            key = frozenset((u, v))
            if v in adj[u] or key in neg or key in avoid:
                continue
            neg.add(key)
    else:  # uniform
        attempts = 0
        max_attempts = n * 60
        while len(neg) < n and attempts < max_attempts:
            attempts += 1
            u, v = rng.choice(nodes), rng.choice(nodes)
            if u == v:
                continue
            key = frozenset((u, v))
            if v in adj[u] or key in neg or key in avoid:
                continue
            neg.add(key)
    return [tuple(k) for k in neg]


def sample_hard_negatives(G, n, seed=0, avoid=None, min_cn=5):
    """Sample topology-matched HARD non-edges: unconnected pairs that nonetheless
    share many common neighbours (graph distance 2, high common-neighbour count).

    Rationale / correction to the plan: evaluating link prediction against *random*
    non-edges is too easy on a dense graph — common-neighbour count alone separates
    almost perfectly, hiding any contribution of effect-type semantics. Hard
    negatives are exactly the epistemically interesting U pairs ("looks like it
    should interact, but nothing is recorded"), and the regime where the verifier's
    unknown-vs-predicted-edge decision is actually difficult."""
    from collections import Counter
    rng = random.Random(seed)
    adj = adjacency_sets(G)
    nodes = [x for x in G.nodes() if len(adj[x]) >= 2]
    rng.shuffle(nodes)
    avoid = avoid or set()
    neg = set()
    per_node = 12                       # harvest several hard negatives per source node
    for u in nodes:
        if len(neg) >= n:
            break
        Nu = adj[u]
        cnt = Counter()
        for w in Nu:
            for x in adj[w]:
                if x != u and x not in Nu:
                    cnt[x] += 1
        cands = [(v, c) for v, c in cnt.items() if c >= min_cn]
        if not cands:
            continue
        cands.sort(key=lambda t: -t[1])
        for v, _ in cands[:per_node]:
            key = frozenset((u, v))
            if key in neg or key in avoid:
                continue
            neg.add(key)
            if len(neg) >= n:
                break
    return [tuple(k) for k in neg]


def build_epistemic_negatives(G, degree_quantile=0.75, max_pairs=5000, seed=0):
    """Heuristic E-: unconnected pairs where BOTH endpoints are well-studied
    (degree above the given quantile). Returns list of (u, v) plus a provenance
    dict. Explicitly a modelling heuristic, not a gold negative set."""
    rng = random.Random(seed)
    adj = adjacency_sets(G)
    degs = {n: G.degree(n) for n in G.nodes()}
    thresh = np.quantile(list(degs.values()), degree_quantile)
    well_studied = [n for n, d in degs.items() if d >= thresh]
    rng.shuffle(well_studied)

    neg = []
    seen = set()
    for i, u in enumerate(well_studied):
        for v in well_studied[i + 1:]:
            if v in adj[u]:
                continue
            key = frozenset((u, v))
            if key in seen:
                continue
            seen.add(key)
            neg.append((u, v))
            if len(neg) >= max_pairs:
                break
        if len(neg) >= max_pairs:
            break

    provenance = {
        "definition": "unconnected pairs, both endpoints degree >= "
                      f"q{degree_quantile:.2f} ({thresh:.0f} interactions)",
        "n_well_studied_nodes": len(well_studied),
        "degree_threshold": float(thresh),
        "size": len(neg),
        "status": "heuristic modelling choice; not a gold verified-absent set",
    }
    return neg, provenance
