---
name: checklist-vector-search
description: Ship vector search without fooling yourself: embedding and normalization choices, the brute-force cost line, IVF/HNSW tuning with measured recall, quantization, and the metadata-filter trap.
phase: 14
lesson: 10
---

# Checklist: Vector Search, Measured

Run `code/embeddings_search.py` first; every figure below is its output
at toy scale (8 docs, dim 32), with production arithmetic stated.

## Part A: embeddings and similarity

- [ ] **Embedding model = your vector geometry.** Changing models
  changes every distance; vectors from different models are mutually
  incomparable. Pin model + version with the index, re-embed everything
  on change.
- [ ] **Normalize before cosine** (or store inner-product-ready unit
  vectors): toy check `cos(cache, caching) = 0.50` vs `cos(cache,
  queue) = -0.24`. Length must not masquerade as relevance.
- [ ] **Toy honesty**: hashed trigrams capture spelling (cache/caching
  0.50), not learned meaning. Production quality comes from trained
  embeddings; evaluate on your queries, not the vendor's benchmark.

## Part B: index economics

- [ ] **Brute-force line**: corpus × dim multiply-adds per query.
  Toy 8 × 32 = 256; production 1e6 × 768 = 0.8G, 1e7 × 768 = 7.7G.
  Past this, ANN is mandatory, not optional.
- [ ] **IVF knobs**: clusters (toy 2, production hundreds+) trained by
  k-means like the lesson's; `nprobe` trades recall for scan cost.
  Toy outcome: probed 1 cluster, scanned 5 of 8, exact top-1 found.
- [ ] **Measure recall@k against brute force** on held-out queries
  (brute force is your ground truth). Report recall with filters on.
- [ ] **HNSW when recall-per-candidate matters** and RAM allows;
  IVF/PQ when memory dominates. Quantize vectors (int8/PQ, Chapter 5)
  and re-measure recall after quantizing, never before.
- [ ] **Filter composition trap**: tenant/ACL/date filters applied
  after ANN search can return fewer than k results. Pre-filter,
  over-fetch then filter, or use filtered index modes, and test the
  starved case explicitly (rare tenant, strict ACL).
- [ ] **Ingest is a pipeline**: chunk (token-aware, Lesson 07), embed
  (batch job, metered like Lesson 06), upsert with model version.
  Deletes and updates must remove vectors, or search returns ghosts.

---

**Sources:** cosine examples, brute-force costs, cluster assignments,
and IVF recall outcome from `code/embeddings_search.py`; production
systems named as patterns (pgvector, FAISS, HNSW), recall always to be
measured on your corpus.
