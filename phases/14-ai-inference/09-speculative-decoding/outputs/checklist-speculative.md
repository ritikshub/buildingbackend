---
name: checklist-speculative
description: Tests to run before switching on speculative decoding, and the signs that it should be switched off.
phase: 14
lesson: 09
---

# Checklist: Speculative Decoding

## Before switching it on

- [ ] Draft and target share the **same tokenizer**.
- [ ] Output quality is the same with and without it, on my test set. The text may differ. The scores may not.
- [ ] I know which acceptance rate my dashboard shows: out of **drafted** or out of **checked**.
- [ ] Tried prompt lookup first if the output repeats the input (editing, summarising). It needs no second model.

## Will it pay?

Tokens per pass = 1 + a + a^2 + ... + a^k, with `a` = accepted out of checked. Then divide by the time, draft included:

| Accept rate | Draft costs 5%, k=4 | Draft costs 30%, k=4 |
|---|---|---|
| 30% | 1.19x | 0.65x |
| 50% | 1.61x | 0.88x |
| 74% | 2.49x | 1.36x |
| 90% | 3.41x | 1.86x |

- [ ] Measured tokens per second with real traffic, not only the number of passes.
- [ ] Tried several values of k. More is not better.

## Switch it off when

- [ ] The server is full. Rejected guesses take compute from other users.
- [ ] Acceptance falls for some kind of traffic (another language, creative writing).

Numbers from `code/speculative.py`.
