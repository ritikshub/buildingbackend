---
name: checklist-gateway-policy
description: The five door rules for an inference gateway with starting values from the simulation, the TTFT budget split, and the outcome counters that must exist before promising any SLO.
phase: 14
lesson: 06
---

# Checklist: Gateway Policy Before Promises

Beginner path first (the door rules in plain words), then the budgets
and counters. All numbers from `code/inference_gateway.py` with its
stated knobs: 2 slots, 20-tick wait deadline, 25-token output cap,
200-token per-user bucket refilling 15/tick.

---

## Part A: the five door rules, translated

- [ ] **Slots.** Fixed number of sequences decoding at once. Starting
  point from the sim: 2 (toy scale). Production: `max_num_seqs` plus a
  KV-token budget (Lesson 03), tokens in flight, not just requests.
- [ ] **Allowance bucket per user.** Refills steadily, capped; a request
  spends prompt + expected output upfront. Empty → instant 429. Toy
  values: cap 200, refill 15/tick. Set refill from your per-user cost
  budget, not from vibes.
- [ ] **Queue with patience.** FIFO, but bounded: wait past the deadline
  (toy: 20 ticks) → dropped with refund. Nobody queues forever; a known
  shed beats a silent timeout.
- [ ] **Maximum answer length.** `max_tokens` cap per request (toy: 25).
  Truncation must surface as `finish_reason: length`, never silently.
- [ ] **Stream + meter.** Tokens stream as SSE frames (Lesson 04);
  in-tokens and out-tokens counted separately (they cost differently:
  parallel prefill vs sequential decode).

## Part B: budgets, counters, failure semantics

- [ ] **Split TTFT before debugging it**: queue wait + prefill + first
  decode. Sim outcome: completed waits mean 9.9 ticks, p95 20, at 93%
  slot utilization, utilization is bought with queue latency. State
  the trade your SLO chooses.
- [ ] **Three outcome counters, always**: completed / dropped / rejected
  (toy run: 7 / 2 / 1 of 10). If an outcome has no counter, it will be
  discovered by users instead of dashboards.
- [ ] **Fairness on both scarcities**: buckets ration *cost*; per-user
  concurrency caps ration *slots/KV*. A hot user (sim: user A, refused
  request 5 while B/C/D completed) must not spend either on everyone's
  behalf.
- [ ] **Refund/cut-off policy written down**: upfront-charge-and-refund
  (toy) vs meter-as-you-generate-and-cut-off. The gap between them is
  where billing disputes live. Retries must not double-charge,
  idempotency keys on generation requests (Phase 3).
- [ ] **Cancellation propagation**: client disconnect → cancel
  generation → free slot + KV cache immediately. Slow readers get a
  bounded buffer/backpressure policy, decided before launch.
- [ ] **Export in/out token counters + cost** in Prometheus format
  (Phase 10) from day one; autoscaling and SLO alerts consume these,
  not request counts. Toy prices ($3/1M in, $15/1M out) are examples,
  replace with yours and keep the asymmetry visible.

---

**Sources:** all waits, outcomes, and costs from
`code/inference_gateway.py` (simulation defaults and `--serve` mode);
queueing/load-shedding per Phase 9, rate limiting per Phase 3,
observability per Phase 10.
