---
name: checklist-inference-vocabulary
description: Every term from Lesson 01 defined beside the toy-inference line that shows it, plus the five questions to ask of any model's size, speed, and bill. For engineers meeting AI inference from the backend side.
phase: 14
lesson: 01
---

# Checklist: The Inference Vocabulary, Tied to Code You Ran

Run the toy first; every definition below points at its output:

```bash
python3 phases/14-ai-inference/01-what-inference-is/code/toy_inference.py
```

---

## The vocabulary (each term shown by the toy)

- [ ] **Inference**: running an already-trained model to produce output.
  The toy spends its whole life here; nothing in section 4 changes a weight.
- [ ] **Training**: the one-off process that *sets* the weights. Toy
  version: counting transitions in five sentences (section 2). Real
  version: gradient descent over trillions of tokens. Inference never
  does this.
- [ ] **Model / weights / parameters**: one matrix of numbers is the
  model. Toy: 13×13 = 169 parameters. Real: billions, in a file. Each
  weight is a dial: bigger setting, more influence on the output. The
  weights file, the architecture/code, and the chat product are three
  different things people call "the model".
- [ ] **Billion / B**: 1 billion = 1,000,000,000 = 100 crore. "7B" =
  7,000,000,000 parameters (dials). Size = parameters × bytes each:
  2B in fp16 (2 bytes) = 4 GB on disk and in running memory; fp32 = 8 GB,
  int8 = 2 GB, int4 = 1 GB. Always ask bytes-per-parameter.
- [ ] **Training loop / loss / gradient descent**: show text, guess the
  next token, score the miss (**loss**), nudge dials downhill on the
  loss (**gradient descent**), repeat trillions of times.
  **Pretraining** = the main loop on raw text; **fine-tuning** = a
  smaller second loop that teaches instruction-following.
- [ ] **Closed vs open-weight vs fully open**: closed: API only, weights
  private. Open-weight: weights downloadable, licence governs use
  (Llama/Qwen/Mistral/Gemma class). Fully open: data + code + weights.
  Ask: can I download it? run it myself? does the licence allow my use?
- [ ] **Token**: a piece of text (sub-word, not necessarily a word) with
  an integer ID. Toy: `predicts` is token 5.
- [ ] **Tokenizer / vocabulary**: the fixed rule text → token IDs, and
  its lookup table. Toy rule: letters, digits, or one punctuation char.
  Real: BPE-style sub-words, tens of thousands of entries, no `-1`.
- [ ] **Prompt / context / context window**: what you supplied / everything
  the model can see (prompt + history + its own output so far) / the max
  tokens it can see in one run. Toy window: one previous token (a bigram);
  that limit is exactly why its grammar wobbles.
- [ ] **One-hot vector**: the toy's input encoding: a 1 at the token's ID,
  0s elsewhere. 12 of 13 products in the multiply are wasted on zeros,
  real models use dense embedding vectors instead.
- [ ] **Logits**: raw scores a model emits per candidate token. Toy
  shortcut: stored probabilities, since counted proportions are already
  non-negative.
- [ ] **Softmax**: logits → probabilities summing to 1.
  `softmax([2.0, 1.0, 0.0]) = [0.665, 0.245, 0.090]`.
- [ ] **Greedy decoding**: always pick the argmax. Deterministic:
  prompt `the` → `the model reads tokens .`, every run.
- [ ] **Sampling / temperature**: draw from the probabilities (seeded in
  the toy: seed 42 → `the next token .`, seed 1 → `the model predicts
  tokens .`). Temperature reshapes the distribution before the draw
  (Lesson 04).
- [ ] **Autoregressive generation**: append the pick, feed it back, repeat
  until a stop token or budget. Output length is therefore unknown
  upfront: stream it, budget it, make it cancellable.
- [ ] **Transformer**: the architecture (attention layers; Vaswani et al.,
  2017) real LLMs are built from. Lesson 02 builds a tiny one.
- [ ] **Prefill / decode**: production names for the two regimes:
  processing the prompt's tokens, then generating one token at a time.
  Lesson 03.
- [ ] **KV cache**: cached per-token intermediate results so decode does
  not recompute the whole context. Lesson 03.

---

## Five questions for any inference bill

- [ ] **How many parameters, stored how?** Parameters × bytes (fp32=4,
  fp16=2, int8=1) = memory you must hold and re-read per token. 7B in
  fp16 = 14 GB.
- [ ] **What is the bandwidth ceiling?** Bytes-per-token ÷ memory
  bandwidth = best-case seconds/token for one user alone (assumed
  100 GB/s → ≈0.14 s/token → ≈7 tok/s for the 7B fp16 case). Everything
  above that ceiling is batching, not magic.
- [ ] **Tokens, not words:** what does the tokenizer do to *your* text?
  Code, URLs, and non-English text tokenize longer, and bill longer.
- [ ] **Greedy or sampled, at what temperature?** Deterministic settings
  for tests and evals; sampled settings are a lottery you must seed to
  debug.
- [ ] **What stops generation, and who pays for the tail?** Stop token,
  max-token budget, and timeout/cancellation, the loop has no natural
  end unless you give it one.

---

**Sources:** Vaswani et al., "Attention Is All You Need", 2017
(arXiv:1706.03762). Bandwidth and arithmetic figures are computed by
`code/toy_inference.py` section 5 from the stated 100 GB/s assumption,
substitute your own hardware's number before quoting them.
