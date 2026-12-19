---
name: checklist-kv-capacity
description: Size an inference deployment's memory before blaming the model: the KV byte formula with worked numbers, batching amortization at stated bandwidth, and slot/queue questions for latency.
phase: 14
lesson: 03
---

# Checklist: Can This GPU Actually Serve That Load?

Run `code/kv_cache_batching.py` first, every number below is its output
with the assumptions stated, so you can substitute your own.

---

## 1. The KV cache bill (do this before concurrency promises)

Formula: **KV bytes = layers × 2 × tokens × d_model × bytes-per-value**

- [ ] **Per-token KV bytes.** Worked example (32 layers, d=4096, fp16):
  32 × 2 × 4096 × 2 = 524,288 B ≈ 0.5 MiB per token.
- [ ] **Per-sequence cache at your context length.** 1k tokens → 0.49 GiB;
  8k → 3.91 GiB; 32k → 15.62 GiB; 128k → 62.50 GiB (one sequence).
- [ ] **Times concurrency.** 32 sequences × 8k = 125.0 GiB, on top of
  14 GB of fp16 weights for a 7B model. If the sum exceeds accelerator
  memory, the deployment does not exist yet, whatever the model card says.
- [ ] **Max tokens in flight** = (memory − weights − overhead) / per-token
  KV bytes. That number, not the marketing context window, is your real
  capacity knob. Longer contexts and more users trade against each other
  directly.

## 2. Batching amortization (throughput is a division problem)

- [ ] **Weight reads per token** = 1 step ÷ batch size. 8 requests × 50
  tokens batched: 50 steps × 14 GB = 700 GB read vs 5,600 GB sequential,
  56.0 s vs 7.0 s minimum at an assumed 100 GB/s.
- [ ] **Name your bandwidth assumption before quoting tokens/second.**
  Lesson 01's 100 GB/s is an order-of-magnitude stand-in; swap in your
  hardware's figure.
- [ ] **Expect the bottleneck to move**: bigger batches → weight reads
  amortized → compute, then KV memory, become binding. Measure which
  wall you hit; they need different fixes.

## 3. Slots and waits (latency is a queueing problem)

- [ ] **Slot count** (max concurrent sequences) sets admission waits.
  Simulator result: max_batch=3, mean wait 5.3 ticks, 86% utilization,
  with only 6 requests.
- [ ] **Wait is part of TTFT.** A request admitted 18 ticks after arrival
  (request 5 in the run) feels those ticks before its first token.
- [ ] **Continuous over static**: slots free the tick a sequence finishes;
  static batches idle finished slots until the longest member ends.
- [ ] **Long prefills stall decode** unless chunked/interleaved, check
  whether your engine does chunked prefill before promising TTFT SLOs.

---

**Sources:** Vaswani et al., 2017 (architecture); all counts and byte
figures from `code/kv_cache_batching.py` sections 1-4. PagedAttention
(vLLM) and disaggregated prefill/decode are named production patterns,
not modeled here.
