---
name: checklist-structured-tools
description: Enforce structure in machine-readable layers: grammar masking for syntax, schema validation for meaning, bounded repair retries, and a safe tool-calling registry with idempotent side effects.
phase: 14
lesson: 11
---

# Checklist: Structured Output and Tool Calling

Run `code/structured_tools.py` first; every figure below is its output.

## Part A: syntax and meaning, kept separate

- [ ] **Raw text is not a contract.** Baseline measured: strict parsing
  accepted 0/4 realistic samples (preamble, code fence, truncation,
  prose). Never regex-scrape model prose in production paths.
- [ ] **Grammar masking for syntax**: per-state allowed tokens, all
  others at −∞ before softmax. Guarantees parseability. Price it:
  per-step mask cost, grammar compile per shape, possible quality
  distortion when the grammar fights the model.
- [ ] **Schema validation for meaning**: required keys, types (string
  "24" rejected), enums (Atlantis rejected), ranges (900 rejected),
  unexpected keys rejected or stripped by policy. Valid JSON is not
  valid data.
- [ ] **Defense in depth**: run both layers even when the provider
  promises structured output. Grammar support varies by model and
  provider; semantics are always yours to check.

## Part B: repair and tools, safely bounded

- [ ] **Repair loop**: parse, validate, feed the exact error back,
  retry. Cap attempts (toy: succeeds on attempt 3) and meter every
  retry through your gateway counters (Chapter 6). A repair budget is
  a token budget.
- [ ] **Never retry past a side effect.** Reads can retry freely;
  writes, payments, and sends need idempotency keys (Phase 3) so a
  repaired or retried call executes exactly once.
- [ ] **Tool registry is an allowlist**: the model names a tool, your
  code checks the registry, unknown names become error results, never
  executions. Validate args like untrusted API input (Phase 3), with
  timeouts and least-privilege credentials (Phase 8).
- [ ] **Tool errors are observations**: return `{"error": ...}` as the
  tool message so the model can recover or escalate, instead of
  raising through your loop.
- [ ] **Bound every agent loop**: `max_steps`, token budget, and wall
  clock. An unbounded loop with metered steps is a cost incident with
  a chat interface.

---

**Sources:** parse acceptance (0/4), masked generation, validation
verdicts, repair attempts, and tool trace from
`code/structured_tools.py`; production engines and provider modes named
as patterns to measure against on your stack.
