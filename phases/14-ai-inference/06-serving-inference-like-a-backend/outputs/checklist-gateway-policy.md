---
name: checklist-gateway-policy
description: The decisions to write down before an inference service launches, and the counters that must exist first.
phase: 14
lesson: 06
---

# Checklist: Gateway Policy

## Decide and write down

- [ ] **Allowance**: how many tokens per user, and how fast it refills.
- [ ] **Reserve** prompt + maximum output at the door. **Refund** the unused part on every exit.
- [ ] **Queue deadline**: how long before we give up and say so.
- [ ] **Output limit** per request. Cut answers say `finish_reason: length`.
- [ ] **Priority**: who goes first, and what guarantees that the others are served at all.
- [ ] **Retries**: idempotency key accepted, no double charge.

## Status codes

| Situation | Code | Counter |
|---|---|---|
| User is out of allowance | 429 + `Retry-After` | rejected |
| We are full | 503 + `Retry-After` | dropped |
| Finished or cut at the limit | 200 | completed |
| Client left | none | cancelled |
| Engine crashed | 500 | failed (alert on this) |

- [ ] The counters add up to the number of requests that arrived.

## Measure

- [ ] Time to first token, split into **queue, prefill, first token**.
- [ ] Time per output token.
- [ ] Input and output tokens, separately.
- [ ] Drop rate on the **same graph** as latency.

## Test before launch

- [ ] Close a tab while queued, during prefill, and in the middle of an answer: the engine stops, the slot is free.
- [ ] Do that 100 times: all slots still work.
- [ ] One user sends 1,000 requests: others do not notice.
- [ ] Scale on queue length and cache use, not GPU percentage.
