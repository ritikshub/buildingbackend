---
name: checklist-transformer-shape
description: The parts of one transformer layer in order, what breaks when each is removed, and how to sanity-check a model card's layers, width, and parameter count against the memory bill.
phase: 14
lesson: 02
---

# Checklist: Reading a Transformer by Its Shape

One layer, in the order it runs (from `code/tiny_transformer.py`):

- [ ] **Embed**: token ID → vector (`d_model` numbers), plus position
  vector added. Remove position: word order vanishes ("reads the model"
  becomes "the model reads").
- [ ] **Project Q, K, V**: three learned matrices applied to every
  token. Remove: attention can only match tokens by raw embedding
  similarity, not by learned relevance.
- [ ] **Scores** `QK^T / sqrt(d)`, an `n × n` matrix of match scores,
  with a **causal mask** zeroing every `j > i` entry before softmax
  (position 0 attends only to itself). Remove the `sqrt(d)`: softmax
  saturates to one-hot and training chokes. Remove the mask: the model
  peeks at future tokens that won't exist during generation.
- [ ] **Softmax rows, mix values**: each token's new vector is a weighted
  average of values. This is the *only* step where tokens exchange
  information.
- [ ] **Output projection + residual + layernorm**: `x + Wo·attended`,
  rescaled. Remove the residual: a 96-layer stack cannot be trained.
- [ ] **MLP per token**: expand, ReLU, project back. Remove it: the
  layer can mix but barely transform; depth stops adding expressiveness.
- [ ] **Repeat per layer; score last position** against the vocabulary
  → logits → softmax (Lesson 01). Only the last position's distribution
  is used for the next token.

---

## Sanity-check any model card

- [ ] **Parameters ≈ layers × (attention + MLP matrices)**. Roughly:
  per layer ≈ `4·d²` (Q,K,V,O) `+ 2·d·hidden` (MLP, often ≈8·d² with
  hidden≈4d). Toy check: 1 layer, d=8, hidden=16 → attention 4·64=256,
  MLP 2·8·16=256, embeddings 96+128 → 736 total, matching the program.
- [ ] **Bytes = parameters × bytes-per-parameter** (fp32=4, fp16=2,
  int8=1): 7B in fp16 = 14 GB must fit in accelerator memory *alongside*
  the KV cache (Lesson 03) before a single token is served.
- [ ] **Context cost is quadratic in the attention matrix** (`n²` scores
  per layer without fused kernels), a "128k context" claim is also a
  latency and memory claim, not just a feature.
- [ ] **Vocabulary size is a real dimension**: embedding and output
  matrices are `vocab × d`. A 256k vocabulary at d=4096 is ~1B
  parameters before layer one.

---

**Sources:** Vaswani et al., "Attention Is All You Need", 2017
(arXiv:1706.03762). All shapes and counts above are produced by
`code/tiny_transformer.py`; substitute a model card's layers/d_model
before quoting its bill.
