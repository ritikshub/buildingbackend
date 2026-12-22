---
name: checklist-inference-vocabulary
description: Every term from Lesson 01 in one line, and the questions to ask when someone hands you a model and a bill.
phase: 14
lesson: 01
---

# Checklist: The Inference Vocabulary

## Terms

- **Token**: a piece of text with a number. Often part of a word.
- **Context**: everything the model can see: instructions, history, and its own output so far.
- **Weights / parameters**: the numbers the model is made of. 7B = 7,000,000,000 of them.
- **Training**: finding the weights. **Inference**: using them, read-only.
- **Logit**: a raw score for one token. **Softmax**: turns scores into odds that add up to 1.
- **Greedy**: always take the top token. **Sampling**: roll a weighted die.
- **Autoregressive**: each output token is added to the input for the next one.
- **Hallucination**: likely-sounding text that is false. Expected, so design for it.
- **Memory bandwidth**: how fast weights travel from memory to the processor.

## Questions to ask about a model

- [ ] How many weights, and **how many bytes each**? Size = one times the other.
- [ ] Is it a mixture of experts? Then all weights must fit, but fewer are read per token.
- [ ] Can I download it, and does the licence allow my use?
- [ ] Base model or instruction-tuned? A base model only continues text.

## Questions to ask about a bill

- [ ] Is it split into input and output tokens?
- [ ] Is there a maximum output length on every request?
- [ ] One user's speed limit = bandwidth / model size. 7B in fp16 (14 GB):

| Memory reads | At most |
|---|---|
| 100 GB/s | 7 tokens/s |
| 153 GB/s (base M5) | 11 tokens/s |
| 3,350 GB/s (H100 SXM) | 239 tokens/s |

Numbers from `code/toy_inference.py`. Peak bandwidth, so real machines do worse.
