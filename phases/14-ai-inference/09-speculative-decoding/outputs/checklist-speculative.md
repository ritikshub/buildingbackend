---
name: checklist-speculative
description: Enable speculative decoding without quality surprises: the acceptance rule in plain words, acceptance-rate and block-size economics from the toy run, and the rollback/metric checks production needs.
phase: 14
lesson: 09
---

# Checklist: Speculative Decoding, Safely

Run `code/speculative.py` first; every figure below is its output
(target passes 24 → 8 for 24 tokens, acceptance 17/31 = 55%).

## Part A: the idea in plain words, tied to the toy

- [ ] **Draft model**: cheap/fast guesser (toy: bigram on 2 sentences).
- [ ] **Target model**: expensive/trusted checker (toy: 8 sentences,
  counted once per block, not per token).
- [ ] **Block**: k draft proposals verified in ONE parallel target pass
  (toy k=4; the pass counts once because known tokens batch, Lesson 03).
- [ ] **Acceptance rule**: accept drafted *x* with probability
  `min(1, p(x)/q(x))`; on reject, resample from `max(0, p−q)` and drop
  the rest of the block. Worked: p=0.50/q=0.20 → always accept;
  p=0.30/q=0.50 → 0.60.
- [ ] **Bonus token**: if the whole block accepts, the same pass yields
  one more target token free.
- [ ] **Distribution preserved**: output statistically identical to
  target-only sampling (different sample text is expected; different
  *quality* is a bug).

## Part B: economics and correctness checks

- [ ] **Metric trio**: acceptance rate, target passes/token, draft
  calls/token. Toy: 55%, 8 passes/24 tokens (3.0×), 31 draft calls.
  Alert on acceptance collapse, it means draft/target drifted apart.
- [ ] **Tune k to agreement**: bigger k wastes more draft work per
  rejection; smaller k leaves bonus tokens unclaimed. Adapt k online
  from measured acceptance.
- [ ] **KV rollback**: rejected tokens' cache entries are discarded and
  recomputed later, verify your engine rolls back to the accepted
  prefix, never keeps speculative KV (Lesson 03).
- [ ] **Draft cost must stay small**: speedup is (target passes saved) ×
  (target pass cost) − (draft calls × draft cost). A draft at 1/3 target
  price rarely pays; 1/10–1/100 does.
- [ ] **Greedy mode**: accept iff draft token == target argmax; bonus
  likewise. Deterministic and simpler, most code-completion serving
  uses it.
- [ ] **Kill switch per traffic class**: unfamiliar domains crater
  acceptance; disable speculation there rather than paying draft waste
  for nothing. Expose acceptance in your Lesson 06 outcome metrics.

---

**Sources:** acceptance probabilities, pass counts, and speedup from
`code/speculative.py`; algorithm as in Leviathan et al., "Fast Inference
from Transformers via Speculative Decoding", 2023 (arXiv:2211.17192),
and Chen et al., 2023 (arXiv:2302.01318).
