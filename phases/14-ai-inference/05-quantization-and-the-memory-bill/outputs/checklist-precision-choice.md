---
name: checklist-precision-choice
description: Choose a weight precision by file size, scale layout and your own test scores rather than by the number in the name.
phase: 14
lesson: 05
---

# Checklist: Choosing a Precision

## Size

| Model | fp16 | int8 | int4 | int4 with a scale per 32 |
|---|---|---|---|---|
| 7B | 14 GB | 7 GB | 3.5 GB | 3.9 GB |
| 70B | 140 GB | 70 GB | 35 GB | 39 GB |

- [ ] I used the **real file size**, plus the KV cache (Lesson 03), to see whether it fits.

## Before using a quantized file

- [ ] How many weights share a scale? Per tensor at 4 bits is broken. Per 32 to 128 is normal.
- [ ] Which method? Plain rounding, or one that uses sample text (GPTQ, AWQ)?
- [ ] Which matrices stay at higher precision?

## Before switching

- [ ] Ran **my own** test questions on both versions and compared scores.
- [ ] Looked at rare cases separately: other languages, long inputs, unusual formats.
- [ ] Tested with my real sampling settings. In the lesson's test the top answer survived int4 while the
  chance of a wrong one went from 6% to 30%.
- [ ] If the KV cache is quantized too: tested long chats.
- [ ] Measured tokens per second. Do not assume the gain.

## What we measured (SmolLM2-135M, "Monday, Tuesday, Wednesday,")

| Weights | Top answer |
|---|---|
| 16-bit | Thursday 80% |
| int8, scale per row | Thursday 81% |
| int4, scale per 32 | Thursday 44% |
| int4, scale per row | " and" 40% |
| int4, scale per tensor | "cientious" 100% |
