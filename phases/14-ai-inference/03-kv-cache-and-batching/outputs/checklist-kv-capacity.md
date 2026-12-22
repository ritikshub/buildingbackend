---
name: checklist-kv-capacity
description: Work out how many users fit on a GPU from a model's config file, and what to check before blaming the model for latency.
phase: 14
lesson: 03
---

# Checklist: Will It Serve That Many Users?

## 1. Cache per token

```text
layers x 2 x num_key_value_heads x head size x bytes per number
```

| Model (fp16 cache) | Layers | KV heads | Per token | 8,000-token chat |
|---|---|---|---|---|
| 7B, every head its own K/V | 32 | 32 | 512 KiB | 3.91 GiB |
| Mistral-7B-v0.3 | 32 | 8 | 128 KiB | 0.98 GiB |
| Qwen2.5-7B | 28 | 4 | 56 KiB | 0.43 GiB |

- [ ] I read `num_key_value_heads` from **this** model's config.

## 2. Users at once

```text
(GPU memory - weights - 5 GB headroom) / (tokens per chat x bytes per token)
```

Example: 80 GB card, Mistral-7B in fp16: 60.5 GB / 1.05 GB = 57 chats of 8,000 tokens.

- [ ] I used my real chat length, including system prompt and history, not the advertised maximum.

## 3. Prompts

- [ ] Anything that changes (time, user name, question) comes **last**, so the start can be shared.
- [ ] Prefix caching is switched on, and I can see its hit rate.

## 4. When it is slow

- [ ] Slow first word: look at the queue, then prompt length.
- [ ] Slow words after that: look at batch size and memory bandwidth.
- [ ] Cache nearly full and requests waiting: out of memory. A faster chip will not help.
- [ ] Everyone stutters when a long prompt arrives: switch on chunked prefill.

Numbers from `code/kv_cache_batching.py`.
