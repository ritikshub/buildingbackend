---
name: checklist-sampling-streaming
description: Choose sampling knobs deliberately and stream tokens without corrupting them: temperature/top-p starting points per use case, reproducibility rules, and SSE failure modes to test before launch.
phase: 14
lesson: 04
---

# Checklist: Sampling Deliberately, Streaming Safely

All figures from `code/sampling_streaming.py` on one fixed logit vector
(`reads 2.4 … . −0.8`); substitute your model's outputs before quoting odds.

---

## Part A: pick ONE knob story per use case

- [ ] **Deterministic work (tests, evals, extraction):** temperature 0
  (or the lowest setting offered) + a seed where available. Expect
  *usually* deterministic, not bit-proof: batch composition and kernel
  reduction order can still flip near-ties.
- [ ] **General chat:** temperature ≈ 0.7–1.0 **or** top_p ≈ 0.9, pick
  one primary knob. At T=1.0 the toy distribution gives the tail
  (`tokens`, `.`) a combined ~6%; filters exist to cut exactly that.
- [ ] **Creative writing:** raise ONE of temperature (flattening:
  T=2.0 lifts `.` from 0.02 to 0.06 here) or top_p (wider nucleus).
  Raising both multiplies the tail twice.
- [ ] **JSON/structured output:** low temperature + constrained decoding;
  sampling freedom and schema validity pull against each other.
- [ ] **Loops in output:** add a frequency penalty (toy: subtract 1.0 per
  prior occurrence, `reads reads reads reads` becomes
  `reads predicts reads writes`) before reaching for exotic fixes.
- [ ] **Log the knobs with the output.** temperature/top_p/seed/max_tokens
  are part of the result; without them a bug report is irreproducible.
  Unpinned sampling is a lottery: seed 42 at T=1, T=0.5 and top_p=0.8 all
  drew different five-token sequences from identical logits.

## Part B: stream tokens without corrupting them

- [ ] **Frame, don't chunk.** One SSE frame per token:
  `data: {"token": "...", "index": N}\n\n`. Client buffers bytes until
  `\n\n`, parses whole frames only. (Toy proof: 188 wire bytes in 27
  chunks of ≤7B, split mid-line, reassembled exactly.)
- [ ] **Reassembly is concatenation**, leading spaces included
  (`" model"`). Strip nothing.
- [ ] **Flush per token on the server**, and disable intermediary
  buffering (proxy `X-Accel-Buffering: no` / equivalent). A buffering
  proxy silently turns streaming into a 30 s wait.
- [ ] **Final frame required**: finish reason + usage (prompt/output
  tokens). Absence of it means the stream was cut, not completed.
- [ ] **Keep-alives on long pauses**: `: ping\n\n` comment frames so
  idle timeouts don't kill thinking models. Distinguish "no token yet"
  from "connection dead" explicitly.
- [ ] **Slow-client policy**: generation (and billing) continues while a
  client lags. Buffer with a cap, apply backpressure, or cancel on
  disconnect, decide before launch, not during an incident.
- [ ] **Resume semantics**: after a disconnect, valid state = last
  complete frame. Anything partial is discarded, never parsed.

---

**Sources:** softmax/temperature arithmetic and SSE framing as
implemented in `code/sampling_streaming.py`; SSE transport per Phase 2,
Lesson 12 (WebSockets & SSE).
