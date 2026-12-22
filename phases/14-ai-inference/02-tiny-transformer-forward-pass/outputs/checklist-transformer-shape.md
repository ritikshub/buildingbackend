---
name: checklist-transformer-shape
description: The parts of a transformer layer in order, what breaks without each one, and how to count a model's weights from its config file.
phase: 14
lesson: 02
---

# Checklist: Reading a Transformer by Its Shape

## The parts, in order

| Part | Job | Without it |
|---|---|---|
| Embedding | token number to vector | nothing to compute with |
| Position (RoPE) | tells tokens where they are | "dog bites man" = "man bites dog" |
| Query, key, value | ask, be found, contribute | tokens cannot choose what to read |
| Scale by 1/sqrt(d) | keeps scores moderate | softmax puts everything on one token |
| Causal mask | hides later tokens | the model cheats in training, and caching breaks |
| Residual (+) | adds a correction | deep stacks cannot be trained |
| MLP | works on each token alone | most of the model's capacity is gone |

## Count the weights from config.json

With `d` = hidden_size, `h` = head size, `k` = num_key_value_heads, `m` = intermediate_size:

- [ ] Queries and output, per layer: `2 x d x d` (when heads x h = d)
- [ ] Keys and values, per layer: `2 x (k x h) x d`
- [ ] MLP, per layer: `3 x m x d` for SwiGLU, `2 x m x d` for ReLU
- [ ] Normalisation, per layer: `2 x d`
- [ ] Embedding table: `vocab_size x d`. Count it twice if `tie_word_embeddings` is false.
- [ ] Final normalisation: `d`

SmolLM2-135M (30 layers, d=576, k=3, h=64, m=1536, vocab=49152) gives **134,515,008**, which matches
the published file exactly. (Some models add small bias vectors.)

## When someone shows you an attention map

- [ ] Did they also show a case where the answer should change? High attention on the right word does
  not mean it was used.
