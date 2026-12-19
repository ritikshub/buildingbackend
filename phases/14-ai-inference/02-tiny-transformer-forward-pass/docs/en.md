# A Tiny Transformer Forward Pass

> One layer, twelve tokens, eight numbers wide, every matrix a production transformer has, small enough to print.

## The Problem

Lesson 01's model could only see the previous token. Ask it to continue
"the model reads" and it essentially guessed from the last word alone,
which is why its grammar wobbled. Real models write coherent paragraphs
because each next-token decision can look at the *entire* context so far
and weigh which parts matter.

The machine that does that weighing is the **transformer**, and it is
significantly less mysterious than its reputation: it is a stack of
identical layers, each layer a short list of matrix operations on
vectors. This lesson builds one layer by hand, embeddings, attention,
residual connections, layernorm, a small MLP, in pure Python. The
weights are seeded random numbers, not trained ones, so the words it
produces are noise. That is deliberate: training is Lesson 01's
bigram-counting story scaled up, and it is not needed to understand the
*mechanics* of a forward pass. Same matrices, same order, same softmaxes, just tiny.

## The Concept

### Embeddings: an ID becomes a vector of meaning-shaped numbers

A token ID is just an integer; arithmetic on integers knows nothing about
language. The first step of a transformer replaces each ID with a learned
(row of the embedding matrix, found by lookup):
a dense vector of `d_model` numbers (8 here; 4,096 in a large production
model). Tokens that behave similarly end up with similar vectors, that
similarity is where the model's "knowledge" of language predominantly
lives, and it is learned during training, not programmed.

Position matters too: "reads the model" is not "the model reads", but a
bag of embeddings cannot tell them apart. So a **position embedding**, a
learned vector per position index, is *added* elementwise to the token
embedding. Same length, still one vector per token, now carrying both
*what* and *where*.

**Dot product refresher (30 seconds).** Take two lists of the same
length, multiply matching pairs, add the results:
`[1, 2, 3] · [4, 5, 6] = 1×4 + 2×5 + 3×6 = 4 + 10 + 18 = 32`.
Attention scores are dot products between a query list and a key list;
a matrix multiply is dot products done in bulk for every row at once.
If arrays from CS1 feel familiar, you already own the only operation
this lesson adds.

### Q, K, V: each token asks, offers, and contributes

From the embedded sequence `X` (one row per token), the layer computes
three projections per token, each a matrix multiply by a learned matrix
`Wq`, `Wk`, `Wv`:

- **Query**: "what I am looking for in the other tokens."
- **Key**: "what I contain, so others can find me by matching."
- **Value**: "what I will actually contribute if I am attended to."

Terminology from databases is a fair mental model: keys are indexed,
then values are fetched. The transformer just does it with continuous
vectors and soft matching instead of exact equality. All three are
computed for all tokens in parallel, matrix multiplication does the
batching for free, a fact Lesson 03's serving math leans on heavily.

### Attention: softmax over match scores

How much should token *i* listen to token *j*? Score the match between
*i*'s query and *j*'s key with a dot product, scale by `1/sqrt(d)` (dot
products grow with dimension; unscaled, the softmax saturates to a
one-hot and gradients vanish, the scale keeps the distribution soft),
then softmax each row. Row *i* of the result is a set of weights summing
to 1 over the whole context: token *i*'s attention over every token.

The output for token *i* is then the weighted average of the **values**,
by those weights. The result is a new vector per token that has mixed in
information from the tokens it attended to.

One rule is added before softmax in a language model: the **causal
mask**. Position *i* may only attend to positions `j <= i`, its own past
and present, never the future, because during generation those tokens do
not exist yet. Mechanically the masked scores are set to −∞ (here
−1e9) so their softmax weight is ~0. In the run below, the first token
therefore attends only to itself: `[1.00, 0.00, 0.00]`. Production
prefill relies on the same mask.

Run output from this lesson's code (rows sum to 1):

```text
  attention weights (rows sum to 1):
    the      [   1.00    0.00    0.00]   <- reading 'the', weights on ['the', 'model', 'reads']
    model    [   0.93    0.07    0.00]   <- reading 'model', weights on ['the', 'model', 'reads']
    reads    [   0.06    0.04    0.89]   <- reading 'reads', weights on ['the', 'model', 'reads']
```

The weights are untrained noise here, 'reads' happens to listen mostly
to itself, and 'model' mostly to 'the', but notice the shape: only
*after* this mixing does a token's vector represent it "in context".
Before attention it represented the token alone; after, it represents
the token as this sentence uses it.

The catch is cost: the score matrix is `n × n` for a context of `n`
tokens, so attention arithmetic grows with the **square** of context
length. At n=3 that is a 3×3 matrix you can print. At n=128,000 it is
16 billion scores, which is why real serving has a whole bag of tricks
(flash attention, sliding windows, sparse patterns) around this one
matrix. The matrix itself never changes.

### Residual, layernorm, MLP: the rest of the layer

Attention output is projected once more (`Wo`), then added back to the
input (**residual connection**: `x + attention(x)`). Residuals let
information and gradients flow through deep stacks unchanged when a
layer has nothing useful to add, a 96-layer model is trainable because
of this line of code.

**Layernorm** then rescales each vector to mean 0 / variance 1, keeping
magnitudes in a sane range layer after layer. (Production code places it
slightly differently, before attention instead of after; the mechanics
are the same.)

Finally each token vector passes independently through a small **MLP**
(multi-layer perceptron): expand to a wider hidden size (8 → 16 here),
apply ReLU (clamp negatives to 0), project back. Attention mixes tokens;
the MLP transforms each token. A transformer layer is exactly
"mix, then transform", repeated and stacked.

### From the last vector to the next-token distribution

We only need a prediction after the *last* token, since the next token
depends on everything up to it. The final vector is scored against every
vocabulary embedding (dot product, **weight tying** in this toy; real
models often learn a separate output matrix) to produce logits, and
softmax turns them into the next-token distribution of Lesson 01:

```text
    'always'     logit   3.57   p=0.425
    '.'          logit   2.83   p=0.202
    'reads'      logit   2.50   p=0.145
```

Generation then loops as before, except each step now re-runs this
entire forward pass over the growing sequence. The code prints exactly
that, and the untrained model falls into a repetition loop
("always always always…"). Two lessons in one: re-running everything is
wasteful (Lesson 03 caches it away), and even trained models can loop,
repetition is a decoding pathology Lesson 04 addresses.

### Stacking layers, and what "large" means

Production transformers stack dozens of these identical layers (GPT-3,
for scale: 96 layers, d_model 12,288, 175B parameters). Depth is why the
residual stream matters and why inference reads *all* weights per token:
every layer's matrices participate in every step. Our toy has one layer
and 736 parameters, 736 dials, if every weight is a dial (Lesson 01).
GPT-3-class models have 175 *billion* dials; the bill from Lesson 01
scales linearly with both depth and dial count.

One production refinement the toy omits: **multi-head attention**.
Instead of one set of Q/K/V at full width, production models split
`d_model` into several *heads* (e.g. 32 heads of width 128), run the
identical attention independently in each, so different heads can track
syntax, coreference, position, and concatenate the results. The toy's
single head of width 8 is the same organism with one head. Nothing about
the mask, the softmax, or the bill changes; the mixing just happens in
parallel channels.

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 320" width="100%" style="max-width:720px" role="img" aria-label="One transformer layer. Token embeddings plus position embeddings form the input. Queries, keys and values are projected from the input. Attention scores from queries times keys, soft-maxed, weight the values. The output is projected, added back through a residual connection and layernormed, then passed through an MLP with another residual. The last position vector is scored against every vocabulary embedding to produce the next-token probabilities.">
  <defs>
    <marker id="p14b-ar" markerWidth="9" markerHeight="9" refX="6" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="currentColor"/></marker>
  </defs>
  <text x="380" y="26" text-anchor="middle" font-family="'JetBrains Mono', ui-monospace, monospace" font-size="14" font-weight="700" fill="currentColor">One layer: mix with attention, then transform with an MLP</text>
  <g font-family="'JetBrains Mono', ui-monospace, monospace" font-size="13" fill="currentColor">
    <rect x="30" y="60" width="190" height="48" rx="8" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/>
    <text x="125" y="81" text-anchor="middle">embed + position</text>
    <text x="125" y="99" text-anchor="middle" fill-opacity="0.7">one vector per token</text>
    <rect x="290" y="60" width="210" height="48" rx="8" fill="#c94a12" fill-opacity="0.12" stroke="#c94a12" stroke-width="1.7"/>
    <text x="395" y="81" text-anchor="middle">Q · K · V projections</text>
    <text x="395" y="99" text-anchor="middle" fill-opacity="0.7">ask · offer · contribute</text>
    <rect x="540" y="60" width="200" height="48" rx="8" fill="#0fa07f" fill-opacity="0.12" stroke="#0fa07f" stroke-width="1.7"/>
    <text x="640" y="81" text-anchor="middle">attention · softmax</text>
    <text x="640" y="99" text-anchor="middle" fill-opacity="0.7">weighted mix of values</text>
    <line x1="220" y1="84" x2="280" y2="84" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14b-ar)"/>
    <line x1="504" y1="84" x2="536" y2="84" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14b-ar)"/>
    <rect x="290" y="150" width="210" height="48" rx="8" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/>
    <text x="395" y="171" text-anchor="middle">+ residual, layernorm</text>
    <text x="395" y="189" text-anchor="middle" fill-opacity="0.7">project with Wo first</text>
    <rect x="540" y="150" width="200" height="48" rx="8" fill="#c94a12" fill-opacity="0.12" stroke="#c94a12" stroke-width="1.7"/>
    <text x="640" y="171" text-anchor="middle">MLP (expand, ReLU)</text>
    <text x="640" y="189" text-anchor="middle" fill-opacity="0.7">per token, no mixing</text>
    <path d="M635,108 L635,129 L380,129 L380,142" fill="none" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14b-ar)"/>
    <line x1="504" y1="174" x2="536" y2="174" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14b-ar)"/>
    <rect x="230" y="240" width="300" height="48" rx="8" fill="#0fa07f" fill-opacity="0.12" stroke="#0fa07f" stroke-width="1.7"/>
    <text x="380" y="261" text-anchor="middle">last position · vocabulary scores</text>
    <text x="380" y="279" text-anchor="middle" fill-opacity="0.7">logits -> softmax -> next token</text>
    <path d="M635,198 L635,264 L538,264" fill="none" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14b-ar)"/>
  </g>
</svg>
```

## Build It

[`code/tiny_transformer.py`](code/tiny_transformer.py) is one
`TinyTransformer` class: seeded matrices in `__init__`, a `forward(ids)`
that returns every intermediate, and `matmul`/`softmax`/`layernorm`
helpers, about 60 lines of actual arithmetic, which is the correct way
to feel about transformers: the *ideas* are short, the matrices are big.

The attention core, in full:

```python
q, k, v = matmul(x, self.Wq), matmul(x, self.Wk), matmul(x, self.Wv)
n = len(ids)
scores = [[(sum(q[i][t] * k[j][t] for t in range(D)) / math.sqrt(D)
            if j <= i else -1e9)          # causal mask: no future tokens
           for j in range(n)] for i in range(n)]
weights = [softmax(row) for row in scores]
attended = matmul(weights, v)
```

Note the skip in `matmul`: `if ait == 0.0: continue`, an honest
micro-optimization here (embeddings have no exact zeros, so it rarely
fires), and a preview of Lesson 01's one-hot waste argument in reverse.

Run it:

```bash
python3 phases/14-ai-inference/02-tiny-transformer-forward-pass/code/tiny_transformer.py
```

```console
parameters: 736 numbers (embeddings, Q/K/V/O, MLP)

== 2 · ATTENTION: EACH POSITION WEIGHS EVERY OTHER POSITION ==
  attention weights (rows sum to 1):
    the      [   1.00    0.00    0.00]   <- reading 'the', weights on ['the', 'model', 'reads']
    model    [   0.93    0.07    0.00]   <- reading 'model', weights on ['the', 'model', 'reads']
    reads    [   0.06    0.04    0.89]   <- reading 'reads', weights on ['the', 'model', 'reads']

== 4 · GENERATION, NAIVE: RE-RUN EVERYTHING PER TOKEN (NO CACHE) ==
  step 1: forward over 3 tokens -> 'always'   (p=0.42)   text so far: the model reads always
  step 6: forward over 8 tokens -> 'always'   (p=0.38)   text so far: the model reads always always always always always always
```

Two things to notice in the run. First, the attention rows look
arbitrary, an untrained Q/K projection produces meaningless matches,
exactly as a random hash would (row 0 is itself alone only because the
causal mask leaves it nothing else); training is what shapes them into
"useful" patterns like attending to the subject or the previous token.
Second, generation re-runs `forward` over a sequence that grows by one
each step, recomputing K and V for tokens whose vectors never change.
That recomputation is pure waste, and removing it, without changing a
single probability, is Lesson 03.

## Use It

Production frameworks (PyTorch `nn.Transformer`, Hugging Face
`transformers`, and the serving engines of Lesson 03) implement the
identical sequence of operations:

| Toy (this lesson) | Production equivalent |
|---|---|
| `embed[id] + pos[i]` lookup and add | Learned token embedding table + positional scheme (sinusoidal, learned, or RoPE, a rotation applied to Q/K; same job) |
| `matmul(x, Wq/Wk/Wv)` per layer | Batched matmuls over all positions and all sequences in the batch, on GPU tensor cores |
| `softmax(QK^T/sqrt(d)) @ V` | Fused attention kernels (e.g. FlashAttention) that never materialize the n×n matrix |
| `x + projected`, `layernorm` | Pre-norm residual blocks, repeated for every layer |
| MLP expand → ReLU → project | Wider MLPs (often SwiGLU instead of plain ReLU), fused kernels |
| Dot with `embed` table for logits | Learned output head (often tied weights at small scale, separate at large) |
| Greedy loop re-running `forward` | The serving engine's decode loop with KV cache (next lesson) |

The stack-of-layers point deserves one more sentence: everything above
happens *once per layer*, and a production model may have 96 of them,
all reading their weights from GPU memory on every generated token.
Lesson 01's bill (14 GB per token for a 7B model) is precisely "one
forward pass's worth of matrices, read once". This lesson built the
pass; Lesson 03 makes reading it per token affordable.

## Ship It

The artifact is a transformer-shape checklist:
[`outputs/checklist-transformer-shape.md`](../outputs/checklist-transformer-shape.md), the layer's parts in order, what breaks when each is removed, and the
scale numbers (layers × d_model × parameters) to sanity-check any model
card against. It is trustworthy because every shape in it is a shape you
just multiplied.

## Key takeaways

- **A transformer layer is "mix, then transform."** Attention mixes information across tokens (Q/K/V projections, softmax-weighted values); the MLP transforms each token independently. Stack the pair dozens of times.
- **Embeddings carry what+where**: token vector plus position vector, added. Similarity in embedding space is learned meaning, which is why the embedding table is usually the single largest matrix in a small model.
- **Attention is n×n**: every token scores every token. Cost grows with the square of context length, the structural reason long contexts are expensive and why kernels avoid materializing the matrix.
- **Residual + layernorm** keep deep stacks trainable and magnitudes sane; the last position's vector, scored against the vocabulary, gives the next-token distribution.
- **Naive generation re-runs everything per token** and can loop or ramble (watch 'always' repeat). Caching K/V (Lesson 03) removes the recomputation without changing the math.
