---
name: checklist-precision-choice
description: Choose a weight precision deliberately: the size and bandwidth tables at stated assumptions, the scale-granularity rule that decides quality, and the eval gate to run before trusting any quantized artifact.
phase: 14
lesson: 05
---

# Checklist: Choosing a Precision Without Lying to Yourself

Beginner path first (the words), then the decision (the numbers). All
figures from `code/quantization.py`; swap in your hardware's bandwidth
and your model's parameter count before quoting them.

---

## Part A: the vocabulary, checked against the toy

- [ ] **Quantization**: store weights as small integers + a scale,
  rebuild floats inside the kernel. `scale = max|w| / range`,
  dequantize `q × scale`.
- [ ] **int8 / int4**: values in −127..127 (255 levels) or −7..7 in this
  lesson's symmetric scheme; int4 packs two weights per byte (bias +8,
  round-trip verified: 0 mismatches).
- [ ] **Per-tensor vs per-row scale**: one scale for the whole matrix vs
  one per row. The toy's planted outliers (30.0 vs median |w| 0.67) are
  why this matters: see Part B.
- [ ] **Fidelity**: cosine(y, yq) near 1 means outputs point the same
  way even when individual weights moved: int4-per-row 0.9799,
  int4-per-tensor 0.6634. Measure outputs, not just weights.

## Part B: the decision, with numbers

- [ ] **Know the size table cold** (bytes = params × bytes-per-param):

  | model | fp32 | fp16 | int8 | int4 |
  |---|---|---|---|---|
  | 7B | 28.0 GB | 14.0 GB | 7.0 GB | 3.5 GB |
  | 70B | 280.0 GB | 140.0 GB | 70.0 GB | 35.0 GB |

- [ ] **Know the ceiling your precision buys** (100 GB/s assumed):
  7B fp16 → 7.1 tok/s max for one user; int8 → 14.3; int4 → 28.6.
  Precision is latency *and* capacity, not just disk.
- [ ] **Granularity before bits.** On the toy matrix, int4-per-tensor
  relative error is 0.762 (mean error 0.775 > median weight 0.67, most
  of the matrix rounded away) vs int4-per-row 0.180. One extra float per
  row. If a quantized artifact won't tell you its scale granularity
  (per-tensor / per-row / per-group), assume the worst row of the table.
- [ ] **Prefer output-aware quantizers** (GPTQ/AWQ-style: levels chosen
  to minimize output error on calibration data) over round-to-nearest,
  especially below int8. Name the method in your model registry.
- [ ] **Gate on evals, not vibes.** Perplexity on held-out text plus your
  own task evals, quantized vs fp16, before and after. Averages hide
  regressions; rare behaviors drift first, test the tails.
- [ ] **Don't forget tenant #2**: KV cache quantizes too (int8 KV halves
  Lesson 03's 0.5 MiB/token to 0.25 MiB). Budget weights + KV together.
- [ ] **Verify packing exactly** (round-trip count = 0 mismatches):
  nibble order, bias offset, scale placement. Packing bugs fail silent
 , the model just gets subtly worse.

---

**Sources:** scale arithmetic and all errors/cosines from
`code/quantization.py`; GPTQ/AWQ named as production patterns (output-
error optimization on calibration data), not implemented here.
