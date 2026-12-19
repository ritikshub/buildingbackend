# Embeddings and Vector Search

> Turn text into a vector once, then search by direction instead of by keyword. Indexing is the price of asking at scale.

## The Problem

Keyword search has a brittle contract: the query must contain the same
words as the document. Search for `caching` and miss every document
that says `cache`; search for `car` and miss `automobile`. Databases
solved exact-match retrieval long ago (your Phase 4 B-tree), but AI
features need retrieval by *meaning*: related and similarly worded text
should be neighbors even when the words differ.

The machinery that provides it is an **embedding**: a model converts
each document (and each query) into a list of numbers, a vector, and
search becomes geometry. Similar meanings land in similar directions,
so "nearest" vectors are the relevant results. This lesson builds the
whole pipeline by hand at toy scale: hashed trigram embeddings, cosine
similarity, brute-force search, then an IVF index that searches a
cluster instead of everything, with recall and scanned counts measured
against the exact answer. Real embedding models learn their vectors
during training (Chapter 1's loop, at scale); the geometry and index
arithmetic here are the production arithmetic.

## The Concept

### Embeddings: text becomes a direction

An **embedding model** maps a piece of text to a **vector** of fixed
dimension (32 here, 384 to 1536 in production). If you have met word
embeddings in Lesson 02, the shape is familiar: a lookup per token,
averaged or pooled into one vector per text. What matters for search is
not any single coordinate; it is the direction the whole vector points.
Texts with similar meaning (and, in our toy, similar spelling) point
similar ways.

Our toy embedder needs no training: each character trigram (`#ca`,
`cac`, `ach`…) gets a seeded random unit vector, and a text's embedding
is the normalized mean of its trigrams' vectors, the fastText sub-word
trick. Relatives share trigrams, so they land close:

```text
  cos('cache', 'caching') share trigrams: 0.50
  cos('cache', 'queue')   unrelated words: -0.24
```

A trained embedding model goes far beyond spelling: it learns from
context during training (Chapter 1's practice loop) until synonyms and
related concepts are neighbors too. The toy's honesty boundary is
exactly there: mechanics learned, semantics borrowed from spelling.

### Cosine similarity: the angle, not the length

**Cosine similarity** measures the angle between two vectors:
`cos(a, b) = (a · b) / (|a| × |b|)`, the dot product of Lesson 02
divided by both lengths. Identical direction scores 1.0, perpendicular
scores 0.0, opposite scores −1.0. Embeddings are normalized to unit
length before indexing, so the division is pre-paid and search is one
dot product per candidate.

Normalization buys an important property for free: a long document
does not beat a short one merely by having more magnitude. Keyword
systems needed TF-IDF style corrections for length; geometry here
starts length-blind, and relevance ranking inherits that.

### Brute force: exact, simple, suddenly unaffordable

With vectors stored, the exact search is almost disappointingly
simple: score the query against every document, sort, take top-k. The
toy run does exactly this and finds sensible neighbors for both
queries. The cost, though, is linear in corpus size times dimension:

```text
  cost per query: 8 documents x 32 dims = 256 multiply-adds
  1,000,000 docs x 768 dims = 0.8G multiply-adds per query
  10,000,000 docs x 768 dims = 7.7G multiply-adds per query
```

At a million documents a single query is a billion-scale arithmetic
problem before networking, and you want hundreds of queries per second.
Exactness is the luxury that scale removes.

### ANN indexes: pay recall to buy speed

**ANN (approximate nearest neighbor)** indexes trade a little recall
(the fraction of true top-k results actually found) for a lot of speed,
the same bargain your Phase 4 indexes strike in exact form. Two
families dominate production:

- **IVF (inverted file)**, built in this lesson: cluster the vectors
  (k-means), probe only the nearest cluster(s) at query time. The
  knobs are cluster count and `nprobe` (how many clusters to scan):
  more probing, more recall, more cost. The toy probes 1 of 2 clusters,
  scans 5 of 8 documents, and still finds the exact top-1. That ratio
  is the whole idea; at a million documents the scanned fraction is
  orders smaller.
- **HNSW (hierarchical navigable small world)**: build a layered graph
  where each vector links to near neighbors, and search walks the graph
  downhill toward the query. Higher recall per scanned candidate,
  more memory. One sentence is all a backend consumer needs: graphs
  for recall-critical serving, IVF/PQ for memory-tight bulk search,
  brute force only when the corpus is small or diagnostics demand exact.

Two production details ride along. **Quantized vectors** (product
quantization and scalar int8, Chapter 5's trick applied to embeddings)
shrink the index several-fold at small recall cost. **Metadata
filters** (tenant, date, permissions) must compose with the index,
ideally by pre-filtering or by scanning enough candidates that filtered
results still fill top-k, a classic correctness trap when filters are
applied after ANN search.

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 320" width="100%" style="max-width:720px" role="img" aria-label="Embedding and vector search pipeline. Documents enter an embedding model and become normalized vectors. The vectors are stored in an IVF index as clusters with member lists. A query is embedded the same way, the nearest cluster is probed, and cosine similarity ranks the scanned candidates to return the top k.">
  <defs>
    <marker id="p14j-ar" markerWidth="9" markerHeight="9" refX="6" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="currentColor"/></marker>
  </defs>
  <text x="380" y="26" text-anchor="middle" font-family="'JetBrains Mono', ui-monospace, monospace" font-size="14" font-weight="700" fill="currentColor">Embed once, index by cluster, search by direction</text>
  <g font-family="'JetBrains Mono', ui-monospace, monospace" font-size="13" fill="currentColor">
    <rect x="20" y="60" width="170" height="56" rx="8" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/>
    <text x="105" y="84" text-anchor="middle">documents</text>
    <text x="105" y="103" text-anchor="middle" fill-opacity="0.7">your corpus</text>
    <rect x="250" y="60" width="210" height="56" rx="8" fill="#c94a12" fill-opacity="0.12" stroke="#c94a12" stroke-width="1.7"/>
    <text x="355" y="84" text-anchor="middle">embedding model</text>
    <text x="355" y="103" text-anchor="middle" fill-opacity="0.7">text to one vector</text>
    <rect x="520" y="60" width="220" height="56" rx="8" fill="#0fa07f" fill-opacity="0.12" stroke="#0fa07f" stroke-width="1.7"/>
    <text x="630" y="84" text-anchor="middle">vectors, normalized</text>
    <text x="630" y="103" text-anchor="middle" fill-opacity="0.7">length-free directions</text>
    <line x1="194" y1="88" x2="240" y2="88" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14j-ar)"/>
    <line x1="464" y1="88" x2="510" y2="88" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14j-ar)"/>
    <rect x="140" y="170" width="240" height="56" rx="8" fill="#c94a12" fill-opacity="0.12" stroke="#c94a12" stroke-width="1.7"/>
    <text x="260" y="194" text-anchor="middle">IVF index</text>
    <text x="260" y="213" text-anchor="middle" fill-opacity="0.7">clusters + member lists</text>
    <rect x="460" y="170" width="260" height="56" rx="8" fill="#0fa07f" fill-opacity="0.12" stroke="#0fa07f" stroke-width="1.7"/>
    <text x="590" y="194" text-anchor="middle">probe, then rank by cosine</text>
    <text x="590" y="213" text-anchor="middle" fill-opacity="0.7">top-k of the scanned few</text>
    <path d="M630,116 L630,140 L260,140 L260,166" fill="none" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14j-ar)"/>
    <line x1="384" y1="198" x2="450" y2="198" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14j-ar)"/>
    <text x="380" y="272" text-anchor="middle" fill-opacity="0.7">brute force scans all; IVF scans one cluster (recall measured)</text>
  </g>
</svg>
```

## Build It

[`code/embeddings_search.py`](code/embeddings_search.py) hashes
trigrams with a stable FNV-1a seed (never Python's salted `hash()`),
normalizes embeddings, runs exact search, then builds a 2-cluster IVF
index with hand-rolled k-means and measures recall against brute
force. The core is twelve lines:

```python
def embed(text: str):
    grams = []
    for word in WORD_RE.findall(text.lower()):
        padded = f"#{word}#"
        grams.extend(padded[i:i + 3] for i in range(len(padded) - 2))
    acc = [0.0] * DIM
    for g in grams:
        v = gram_vector(g)
        for i in range(DIM):
            acc[i] += v[i]
    norm = math.sqrt(sum(x * x for x in acc)) or 1.0
    return [x / norm for x in acc]
```

Run it:

```bash
python3 phases/14-ai-inference/10-embeddings-and-vector-search/code/embeddings_search.py
```

```console
  cos('cache', 'caching') share trigrams: 0.50
  cos('cache', 'queue')   unrelated words: -0.24

  query: 'find rows fast without scanning'
    0.577  index
    0.345  indexing
    0.226  tokens

  clusters: {0: ['cache', 'index', 'tokens', 'gateway', 'indexing'], 1: ['queue', 'caching', 'deploy']}
  IVF probes cluster 0, scans 5 docs, top-1: indexing (score 0.35)
  exact top-1 FOUND in the probed cluster
```

Notice the second query ranks `index` and `indexing` first despite
sharing almost no words with the query: trigram overlap (`ind`, `nde`,
`dex`) carries the morphology. Production embedding models add learned
semantics on top of exactly this geometry. Also notice the cluster
imperfection: `caching` lands outside the cluster its morphological
cousin `cache` sits in, a reminder that a single probe can miss. That
is recall, made visible at toy scale.

## Use It

| Toy (this lesson) | Production equivalent |
|---|---|
| Hashed trigram vectors, dim 32 | Trained embedding models (API or open-weight), dim 384–3072; you embed once at ingest and once per query |
| Cosine over normalized vectors | `cosine` distance in pgvector, FAISS `IndexFlatIP`, every vector DB; normalization is usually the store's job |
| Brute-force scan, exact top-k | `IndexFlat` for small corpora and as the recall oracle (your ground truth when tuning ANN) |
| 2-means IVF, nprobe=1 | FAISS `IndexIVFFlat`, pgvector `ivfflat` (lists/probes), quantized variants (`IndexIVFPQ`, int8 scalars from Chapter 5) |
| (named) HNSW graph | pgvector/Milvus/Qdrant `hnsw`: higher recall per candidate, more RAM |
| Clusters from 8 toy docs | Index built offline over the corpus, refreshed incrementally; metadata filters (tenant, ACL) composed carefully or results starve |

The backend shape to recognize: embeddings are a **batch job at ingest**
(Chapter 7's messaging patterns move the documents), a **cheap model
call at query time** (Lesson 06's gateway meters it), and an **index
whose recall/latency curve you tune like any Phase 4 index**, except
the answer is approximate by design and recall is measured on held-out
queries, never assumed.

## Ship It

The artifact is a vector-search checklist:
[`outputs/checklist-vector-search.md`](../outputs/checklist-vector-search.md),
covering embedding choice, normalization, the brute-force cost line,
IVF/HNSW knobs with recall measurement, and the metadata-filter trap,
each tied to a number this lesson printed.

## Key takeaways

- **An embedding is a direction**: text mapped to a normalized vector so similarity becomes an angle (cosine), independent of document length.
- **Brute force is exact and linear**: corpus × dim multiply-adds per query (0.8G at a million 768-dim docs), which is why ANN indexes exist.
- **IVF clusters, then probes**: scan only nearby clusters; `nprobe` trades recall against cost, measurable against brute force as ground truth (`recall@k`).
- **HNSW trades memory for recall per candidate**; both families are the Phase 4 index bargain in approximate form. Quantized vectors shrink either index (Chapter 5 applied to embeddings).
- **Filters can starve ANN results**: metadata/ACL filtering composed naively after search returns fewer than k hits. Design the composition, then measure recall with filters on.
