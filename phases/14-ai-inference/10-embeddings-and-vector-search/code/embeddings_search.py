"""
Embeddings and vector search: meaning (toy-scale) as geometry.

Each document becomes a normalized vector by hashing its character
trigrams into seeded random unit vectors and averaging (the fastText
sub-word trick, at toy scale). Search is cosine similarity, brute force
over all documents. Section 3 shows where spelling-only vectors fail.
Section 4 builds an IVF index over 4,000 vectors and measures recall as
it probes more clusters. Section 5 shows a filter emptying the results.
Section 6 packs the hits into a prompt, which is all RAG is.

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


def rank(query_vec, vectors):
    scored = [(cosine(query_vec, v), i) for i, v in enumerate(vectors)]
    scored.sort(reverse=True)
    return scored


def unit(v):
    norm = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / norm for x in v]


def kmeans(vectors, k, rounds, rng):
    """Group unit vectors around k centres; return centres and members."""
    centres = rng.sample(vectors, k)
    for _ in range(rounds):
        groups = [[] for _ in range(k)]
        for i, v in enumerate(vectors):
            sims = [cosine(v, c) for c in centres]
            groups[sims.index(max(sims))].append(i)
        centres = [unit([sum(col) for col in zip(*(vectors[i] for i in g))])
                   if g else centres[n] for n, g in enumerate(groups)]
    return centres, groups


def ivf_section(rng):
    # 4,000 vectors around 80 topics: real embeddings clump like this too.
    topics = [unit([rng.gauss(0, 1) for _ in range(DIM)]) for _ in range(80)]
    def near_topic():
        t = rng.choice(topics)
        return unit([x + rng.gauss(0, 0.16) for x in t])
    vectors = [near_topic() for _ in range(4000)]
    queries = [near_topic() for _ in range(60)]
    lists = 40
    centres, groups = kmeans(vectors, lists, 4, rng)
    truth = [{i for _, i in rank(q, vectors)[:10]} for q in queries]
    print(f"  {len(vectors):,} vectors, {lists} clusters, {len(queries)}"
          " queries, top 10 wanted")
    print(f"  {'clusters probed':>16} {'vectors compared':>17}"
          f" {'share':>6} {'recall@10':>10}")
    for nprobe in (1, 2, 4, 8, 40):
        found = compared = 0
        for q, want in zip(queries, truth):
            order = sorted(range(lists), key=lambda c: -cosine(q, centres[c]))
            ids = [i for c in order[:nprobe] for i in groups[c]]
            compared += lists + len(ids)
            best = sorted(ids, key=lambda i: -cosine(q, vectors[i]))[:10]
            found += len(want & set(best))
        compared /= len(queries)
        print(f"  {nprobe:>16} {compared:>17,.0f}"
              f" {compared / len(vectors):>6.0%}"
              f" {found / (10 * len(queries)):>10.1%}")

    banner(5, "THE FILTER TRAP: 10 WANTED, HOW MANY SURVIVE?")
    # One tenant owns 2% of the rows. Search first, filter second.
    owner = [rng.random() < 0.02 for _ in vectors]
    print(f"  this tenant owns {sum(owner)} of {len(vectors):,} vectors")
    for fetch in (10, 100, 500):
        kept = [min(10, sum(owner[i] for _, i in rank(q, vectors)[:fetch]))
                for q in queries]
        print(f"  search top {fetch:>3}, then filter -> "
              f"{sum(kept) / len(kept):>4.1f} results on average,"
              f" {sum(k == 0 for k in kept)}/{len(kept)} queries got nothing")
    print("  filter first, then search     -> 10.0 results, every query")


def main():
    print("Phase 14 · Lesson 10 · Embeddings and Vector Search")
    print("standard library only; hashed trigram embeddings, dim=32, seeded")
    vecs = [embed(text) for _name, text in DOCS]

    banner(1, "COSINE BY HAND: DIRECTION, NOT LENGTH")
    a, b, c = [3, 4], [6, 8], [4, -3]
    for x, y in ((a, b), (a, c)):
        d = sum(i * j for i, j in zip(x, y))
        la, lb = (math.sqrt(sum(i * i for i in v)) for v in (x, y))
        print(f"  {x} . {y} = {d:>3}   lengths {la:.0f} and {lb:.0f}"
              f"   cosine = {d} / {la * lb:.0f} = {d / (la * lb):.1f}")
    print("  [6, 8] is twice as long as [3, 4] and still scores 1.0.")

    banner(2, "BRUTE FORCE SEARCH: EVERY DOCUMENT, EVERY QUERY")
    for query in ("caches and caching", "indexed rows"):
        print(f"  query: {query!r}")
        for score, i in rank(embed(query), vecs)[:3]:
            print(f"    {score:>6.3f}  {DOCS[i][0]:<9} {DOCS[i][1]}")

    banner(3, "WHERE SPELLING RUNS OUT")
    for x, y in (("cache", "caching"), ("car", "cart"), ("car", "automobile"),
                 ("refund", "money back")):
        print(f"  cos({x!r}, {y!r}) = {cosine(embed(x), embed(y)):.2f}")
    print("  'cart' beats 'automobile' because these vectors only know")
    print("  letters. A trained model puts 'car' next to 'automobile'.")

    banner(4, "IVF: LOOK IN THE RIGHT CLUSTERS, MEASURE WHAT YOU MISS")
    ivf_section(random.Random(SEED))

    banner(6, "RAG IS SEARCH PLUS STRING FORMATTING")
    question = "why does caching avoid recomputing keys?"
    budget, used, lines = 30, 0, []
    for score, i in rank(embed(question), vecs):
        words = len(DOCS[i][1].split())        # stand-in for a token count
        if used + words > budget:
            break
        used += words
        lines.append(f"[{DOCS[i][0]}] {DOCS[i][1]}")
    print("  Answer using only the sources below. Cite them by name.")
    for line in lines:
        print(f"  {line}")
    print(f"  Question: {question}")
    print(f"  ({used} of {budget} words of context used, {len(lines)} sources)")


if __name__ == "__main__":
    main()
