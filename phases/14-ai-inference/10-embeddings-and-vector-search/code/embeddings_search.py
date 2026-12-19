"""
Embeddings and vector search: meaning (toy-scale) as geometry.

Each document becomes a normalized vector by hashing its character
trigrams into seeded random unit vectors and averaging (the fastText
sub-word trick, at toy scale). Search is cosine similarity, brute force
over all documents, then an IVF index (k-means clusters, probe the
nearest) whose recall and scanned-candidate count are measured against
the exact answer. Real embedding models LEARN their token vectors;
the geometry and the indexing arithmetic here are production-identical.

Docs: docs/en.md (Phase 14, Lesson 10). Standard library only, seeded.
Run:
    python3 phases/14-ai-inference/10-embeddings-and-vector-search/code/embeddings_search.py
"""

from __future__ import annotations

import math
import random
import re

SEED = 3
DIM = 32
WORD_RE = re.compile(r"[a-z0-9]+")


def stable_seed(token: str) -> int:
    """FNV-1a over UTF-8 bytes: same token, same seed, every run/process
    (built-in hash() is salted per process and must not be used)."""
    h = 2166136261
    for b in token.encode("utf-8"):
        h ^= b
        h = (h * 16777619) & 0xFFFFFFFF
    return h


def gram_vector(gram: str):
    rng = random.Random(stable_seed(gram))
    v = [rng.gauss(0, 1) for _ in range(DIM)]
    norm = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / norm for x in v]


def embed(text: str):
    """Mean of trigram vectors over all words, L2-normalized.
    Morphological relatives (cache/caches/index/indexing) share
    trigrams, so they land close without any training."""
    grams = []
    for word in WORD_RE.findall(text.lower()):
        padded = f"#{word}#"
        grams.extend(padded[i:i + 3] for i in range(len(padded) - 2))
    if not grams:
        return [0.0] * DIM
    acc = [0.0] * DIM
    for g in grams:
        v = gram_vector(g)
        for i in range(DIM):
            acc[i] += v[i]
    norm = math.sqrt(sum(x * x for x in acc)) or 1.0
    return [x / norm for x in acc]


def cosine(a, b):
    return sum(x * y for x, y in zip(a, b))  # both unit-norm


def banner(n, title):
    print(f"\n== {n} · {title} ==")


DOCS = [
    ("cache", "a cache stores repeated query results so the database is asked less often"),
    ("index", "a database index is a b-tree that finds rows without scanning the table"),
    ("tokens", "tokenizers split text into tokens and models predict the next token"),
    ("gateway", "an inference gateway rate limits requests per user and meters every token"),
    ("queue", "a message queue buffers jobs between producers and workers"),
    ("indexing", "indexing documents offline builds inverted lists for fast retrieval later"),
    ("caching", "caching tokens in a language model avoids recomputing keys and values"),
    ("deploy", "blue green deployments ship a new version beside the old one"),
]


def rank(query_vec, vectors, ids=None):
    scored = [(cosine(query_vec, v), i) for i, v in enumerate(vectors)]
    scored.sort(reverse=True)
    return scored if ids is None else [(s, ids[i]) for s, i in scored]


def main():
    print("Phase 14 · Lesson 10 · Embeddings and Vector Search")
    print("standard library only; hashed trigram embeddings, dim=32, seeded")
    vecs = [embed(text) for _name, text in DOCS]

    banner(1, "COSINE SIMILARITY: ANGLE BETWEEN VECTORS, NOT LENGTH")
    print(f"  cos([1,0],[0,1]) orthogonal = {cosine([1,0],[0,1]):.1f}")
    print(f"  cos(v, v) identical        = {cosine(vecs[0], vecs[0]):.1f}")
    print(f"  cos('cache', 'caching') share trigrams:"
          f" {cosine(embed('cache'), embed('caching')):.2f}")
    print(f"  cos('cache', 'queue')   unrelated words:"
          f" {cosine(embed('cache'), embed('queue')):.2f}")
    print("  1.0 same direction, 0.0 unrelated, -1.0 opposite. Vectors are")
    print("  normalized, so document LENGTH does not inflate the score:")

    banner(2, "BRUTE FORCE SEARCH: EVERY DOCUMENT, EVERY QUERY")
    for query in ("how can caching avoid recomputing work",
                  "find rows fast without scanning"):
        qv = embed(query)
        top = rank(qv, vecs)[:3]
        print(f"  query: {query!r}")
        for score, i in top:
            print(f"    {score:.3f}  {DOCS[i][0]}")
    print(f"  cost per query: {len(DOCS)} documents x {DIM} dims ="
          f" {len(DOCS) * DIM} multiply-adds. At production scale:")
    for n_docs, dim in ((10**6, 768), (10**7, 768)):
        print(f"    {n_docs:,} docs x {dim} dims = {n_docs * dim / 1e9:.1f}G"
              " multiply-adds per query, before networking")
    print("  brute force is exact and suddenly unaffordable: ANN indexes")
    print("  (approximate nearest neighbor) trade a little recall for a")
    print("  lot of speed, the same bargain as every index in Phase 4.")

    banner(3, "IVF: CLUSTER FIRST, SEARCH ONLY THE NEAREST CLUSTER")
    # Deterministic 2-means over the 8 document vectors.
    centroids = [vecs[0][:], vecs[4][:]]
    assign = [0] * len(vecs)
    for _round in range(10):
        changed = False
        for i, v in enumerate(vecs):
            best = max(range(2), key=lambda c: cosine(v, centroids[c]))
            if best != assign[i]:
                assign[i] = best
                changed = True
        for c in range(2):
            members = [vecs[i] for i in range(len(vecs)) if assign[i] == c]
            if members:
                mean = [sum(m[d] for m in members) / len(members)
                        for d in range(DIM)]
                norm = math.sqrt(sum(x * x for x in mean)) or 1.0
                centroids[c] = [x / norm for x in mean]
        if not changed:
            break
    clusters = {c: [DOCS[i][0] for i in range(len(DOCS)) if assign[i] == c]
                for c in range(2)}
    print(f"  clusters: {clusters}")
    query = "fast retrieval of indexed documents"
    qv = embed(query)
    exact_top = rank(qv, vecs)[0]
    probe = max(range(2), key=lambda c: cosine(qv, centroids[c]))
    member_ids = [i for i in range(len(DOCS)) if assign[i] == probe]
    ivf_ranked = rank(qv, [vecs[i] for i in member_ids], member_ids)
    print(f"  query: {query!r}")
    print(f"  exact top-1: {DOCS[exact_top[1]][0]}"
          f" (score {exact_top[0]:.2f}) scanning all {len(DOCS)}")
    print(f"  IVF probes cluster {probe}, scans {len(member_ids)} docs,"
          f" top-1: {DOCS[ivf_ranked[0][1]][0]} (score {ivf_ranked[0][0]:.2f})")
    hit = "FOUND" if ivf_ranked[0][1] == exact_top[1] else "MISSED"
    print(f"  exact top-1 {hit} in the probed cluster; probing more")
    print("  clusters (nprobe) raises recall and cost together. HNSW,")
    print("  the other mainstream family, navigates a small-world graph")
    print("  of neighbors instead of clusters: same bargain, other shape.")


if __name__ == "__main__":
    main()
