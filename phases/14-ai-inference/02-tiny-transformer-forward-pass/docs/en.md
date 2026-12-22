# A Tiny Transformer Forward Pass

> Attention is a weighted average where the words choose the weights. You can do it with a pencil.

## The Problem

Read this and finish the sentence:

> Asha ordered tea. Ravi ordered coffee. Asha ordered ...

You said "tea". Lesson 01's model cannot. It only looks at the last word, "ordered", and
after "ordered" it has seen "tea" once and "coffee" once. So it flips a coin.

To get this right you have to look back, find the earlier mention of Asha, and carry the
drink forward. **Attention** is the operation that does it, and a **transformer** is
attention plus a small amount of ordinary arithmetic, stacked in layers. In this lesson
you do attention by hand, then build a whole layer in about 60 lines of Python.

## The Concept

### Attention by hand: who ordered what?

Give every remembered word two short lists of numbers, and give the current position
one:

- a **key**: what this word can be found by. For the drinks, whose order it was.
- a **value**: what you get if you pick it. Here, which drink.
- a **query**: what the current position is looking for. Here, Asha's order.

We pick the numbers ourselves so the match is easy to see: Asha is `[1, 0]` and Ravi is
`[0, 1]`. Now do three steps.

**1. Score.** Multiply query and key position by position and add up. That is a **dot
product**, and it is large when two lists point the same way.

```text
query (Asha) = [3, 0]

tea    key [1, 0]:  3x1 + 0x0 = 3      a match
coffee key [0, 1]:  3x0 + 0x1 = 0      no match
```

**2. Turn scores into shares.** Divide by the square root of the list length (here √2)
and apply softmax from Lesson 01.

**3. Take the weighted average of the values.** Mostly tea, a little coffee.

The code does the same sums, and then asks for Ravi's order:

```console
== 1 · ATTENTION BY HAND: WHO ORDERED WHAT? ==
  text: Asha ordered tea. Ravi ordered coffee. Asha ordered ...
  bigram (Lesson 01) after 'ordered': tea 1 time, coffee 1 time -> 50% / 50%
  query for Asha: [3, 0]
    . key of tea    [1, 0] = 3   / sqrt(2) = 2.12   softmax = 0.893
    . key of coffee [0, 1] = 0   / sqrt(2) = 0.00   softmax = 0.107
    mix of values = [0.893, 0.107]  -> 'tea'
  query for Ravi: [0, 3]
    . key of tea    [1, 0] = 0   / sqrt(2) = 0.00   softmax = 0.107
    . key of coffee [0, 1] = 3   / sqrt(2) = 2.12   softmax = 0.893
    mix of values = [0.107, 0.893]  -> 'coffee'
```

The text did not change between the two halves. Only the question did, and attention
fetched a different word. If you know key-value stores, this is a lookup where the match
can be partial: every key answers a little, in proportion to how well it fits.

The √2 is there because longer lists give bigger dot products. Without it, softmax would
put nearly everything on one word, and training would have nothing to adjust.

### What a real model does with the same sentence

We ran that sentence through SmolLM2-135M, which has 270 of these attention units,
called **heads** (30 layers x 9). Nobody told any of them about orders or drinks. This
is the head that looked hardest at "tea" from the final word:

```console
  ' tea'          11.1%  ####
  ' a'             8.8%  ####
  ' milk'          4.0%  ##
heads looking hardest at 'tea' (token 3):
  layer 17, head 5: A=0.06 tea=0.55 coffee=0.38
  layer 24, head 4: A=0.27 tea=0.37 coffee=0.21 ha=0.06
  layer 18, head 6: A=0.60 tea=0.33 coffee=0.07
```

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 230" width="100%" style="max-width:720px" role="img" aria-label="Attention of layer 17, head 5 in SmolLM2-135M, from the last word 'ordered'. A thick arc goes to tea with weight 0.55, a thinner arc to coffee with weight 0.38, and a faint one to the first piece of Asha with weight 0.06.">
  <defs><marker id="p14b-m" markerWidth="8" markerHeight="8" refX="5" refY="3" orient="auto"><path d="M0,0 L6,3 L0,6 Z" fill="#c94a12"/></marker></defs>
  <g font-family="'JetBrains Mono', ui-monospace, monospace" font-size="14" fill="currentColor">
    <text x="380" y="24" text-anchor="middle" font-weight="700">Layer 17, head 5: where the last word looks</text>
    <path d="M705 162 C 640 20, 240 20, 190 158" fill="none" stroke="#c94a12" stroke-width="8" stroke-opacity="0.75" marker-end="url(#p14b-m)" style="marker-end:none"/>
    <path d="M705 162 C 670 70, 480 70, 443 158" fill="none" stroke="#c94a12" stroke-width="5.5" stroke-opacity="0.6"/>
    <path d="M705 162 C 620 -10, 100 -10, 45 158" fill="none" stroke="#c94a12" stroke-width="1" stroke-opacity="0.6"/>
    <g text-anchor="middle">
      <text x="45" y="184">Asha</text><text x="117" y="184">ordered</text><text x="190" y="184" font-weight="700">tea</text><text x="222" y="184">.</text>
      <text x="268" y="184">Ravi</text><text x="345" y="184">ordered</text><text x="443" y="184" font-weight="700">coffee</text><text x="488" y="184">.</text>
      <text x="568" y="184">Asha</text><text x="690" y="184" font-weight="700" fill="#c94a12">ordered</text>
      <text x="190" y="206" font-size="13">0.55</text><text x="443" y="206" font-size="13">0.38</text><text x="45" y="206" font-size="13">0.06</text>
    </g>
  </g>
</svg>
```

Out of thirteen tokens it picked out the two drinks, and leaned towards the right one.
The model's top guess was "tea".

Now the honest part. A good test changes the question, so we asked for Ravi's order too:

```console
  ' a'            12.5%  #####
  ' tea'           6.6%  ###
  ' milk'          2.8%  #
heads looking hardest at 'coffee' (token 8):
  layer 20, head 5: A=0.11 coffee=0.78
  layer 21, head 7: A=0.10 tea=0.08 coffee=0.74
  layer 23, head 3: A=0.11 tea=0.19 coffee=0.61
```

The attention is right: several heads stare at "coffee". The answer is still wrong. This
is a very small model, and looking at the right word is not the same as using it.
Attention maps are useful for seeing where information *could* flow. They are not proof
of reasoning, and one good example is not a test.

### Where the vectors come from: embeddings

The lists of numbers are not chosen by hand in a real model. Each token ID picks one row
from a big learned table, the **embedding table**. That row is the token's vector. No
arithmetic, just a row lookup.

Three other learned matrices, `Wq`, `Wk` and `Wv`, turn each vector into its query, key
and value. A fourth, the **output matrix** `Wo`, mixes the result before it is passed
on. Training finds numbers that make useful matches. Position needs help too, because a
weighted average does not care about order and "dog bites man" would equal "man bites
dog". Our toy adds a second vector for the position. Most current models rotate the
query and key by an angle that depends on position (**RoPE**), which does the same job.

### No looking ahead: the causal mask

While training, the model sees whole sentences, so it could cheat by attending to the
word it is supposed to predict. The **causal mask** blocks that: position *i* can only
look at positions up to *i*. In code, the blocked scores become -1,000,000,000 and
softmax turns them into zero. That is why the top-right half of this table is empty:

```console
== 3 · ATTENTION: EACH POSITION WEIGHS EVERY OTHER POSITION ==
  attention weights (rows sum to 1):
    the      [   1.00    0.00    0.00]   <- reading 'the', weights on ['the', 'model', 'reads']
    model    [   0.93    0.07    0.00]   <- reading 'model', weights on ['the', 'model', 'reads']
    reads    [   0.06    0.04    0.89]   <- reading 'reads', weights on ['the', 'model', 'reads']
  row i = how much position i listens to each position j, from
  softmax(QK^T / sqrt(d)). The matrix is n x n: at n=3 it is 3x3;
  the cost of this matrix grows with the SQUARE of context length.
```

(The weights here are random, so the pattern means nothing. The shape is the point.)

The mask has a consequence worth money. If no word can see the future, then adding a
word cannot change anything computed for the words before it. We checked:

```console
== 6 · THE CAUSAL MASK, PROVED: ADDING WORDS CANNOT CHANGE THE PAST ==
  attention rows for 'the model reads', alone and with one more
  word appended: identical = True. This is what makes the
  cache in Lesson 03 exact rather than an approximation.
```

So you can compute each word's keys and values once and keep them. That is the KV cache,
and it is Lesson 03.

### The rest of the layer

Attention moves information *between* tokens. The other half of a layer works on each
token *by itself*:

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 250" width="100%" style="max-width:720px" role="img" aria-label="One transformer layer. A token's vector passes through attention, which mixes in information from earlier tokens, and the result is added to the vector. It then passes through an MLP, which works on that token alone, and the result is added again. The original vector runs straight through along the top line.">
  <defs><marker id="p14b-ar" markerWidth="9" markerHeight="9" refX="6" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="currentColor"/></marker></defs>
  <g font-family="'JetBrains Mono', ui-monospace, monospace" font-size="13" fill="currentColor" text-anchor="middle">
    <text x="380" y="24" font-size="14" font-weight="700">One layer: two detours, each added back to the main road</text>
    <path d="M40 80 L347 80 M373 80 L607 80 M633 80 L710 80" stroke="currentColor" stroke-width="2.4" fill="none" marker-end="url(#p14b-ar)"/>
    <text x="78" y="66">vector in</text><text x="690" y="66">to next layer</text>
    <path d="M150 80 L150 170 L172 170" fill="none" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14b-ar)"/>
    <rect x="180" y="142" width="150" height="56" rx="8" fill="#c94a12" fill-opacity="0.12" stroke="#c94a12" stroke-width="1.7"/>
    <text x="255" y="166">attention</text><text x="255" y="185" fill-opacity="0.75">between tokens</text>
    <path d="M330 170 L360 170 L360 96" fill="none" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14b-ar)"/>
    <circle cx="360" cy="80" r="12" fill="#0fa07f" fill-opacity="0.25" stroke="#0fa07f" stroke-width="1.7"/><text x="360" y="85" font-weight="700">+</text>
    <path d="M430 80 L430 170 L452 170" fill="none" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14b-ar)"/>
    <rect x="460" y="142" width="130" height="56" rx="8" fill="#c94a12" fill-opacity="0.12" stroke="#c94a12" stroke-width="1.7"/>
    <text x="525" y="166">MLP</text><text x="525" y="185" fill-opacity="0.75">one token alone</text>
    <path d="M590 170 L620 170 L620 96" fill="none" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14b-ar)"/>
    <circle cx="620" cy="80" r="12" fill="#0fa07f" fill-opacity="0.25" stroke="#0fa07f" stroke-width="1.7"/><text x="620" y="85" font-weight="700">+</text>
    <text x="380" y="230" fill-opacity="0.75">stack this 30 times and you have SmolLM2-135M</text>
  </g>
</svg>
```

- **MLP** (multi-layer perceptron): widen the vector, zero out the negatives, narrow it
  again. Most of a model's weights usually live here. In SmolLM2 it is 80 million of the
  134.5 million.
- **Residual connection**: the `+` signs. Each step adds a correction to the vector
  instead of replacing it, so a layer with nothing to say can do no harm. Very deep stacks
  could not be trained without it.
- **Normalisation**: rescale the vector so numbers do not grow or shrink layer after
  layer. The toy does it after each addition, as the 2017 paper did. Current models do it
  just before attention and before the MLP.

After the last layer, the final word's vector is compared with every row of the
embedding table. One dot product per token in the vocabulary gives the logits, softmax
gives the probabilities, and you are back in Lesson 01.

### Counting the weights yourself

You can check a model card with the shapes from its `config.json`. For SmolLM2-135M:
width 576, MLP width 1,536, 30 layers, 49,152 tokens, 9 heads of 64 numbers, but only 3
sets of keys and values (Lesson 03 explains why).

| Part | Sum | Weights |
|---|---|---|
| Queries and output, per layer | 2 x 576 x 576 | 663,552 |
| Keys and values, per layer | 2 x 192 x 576 | 221,184 |
| MLP, per layer (3 matrices) | 3 x 1,536 x 576 | 2,654,208 |
| Normalisation, per layer | 2 x 576 | 1,152 |
| 30 layers | 30 x 3,540,096 | 106,202,880 |
| Embedding table | 49,152 x 576 | 28,311,552 |
| Final normalisation | 576 | 576 |
| **Total** | | **134,515,008** |

That matches the published file to the last weight. There is nothing else inside.

## Build It

[`code/tiny_transformer.py`](code/tiny_transformer.py) has one layer, vectors of 8
numbers, 12 words and 736 weights. The weights are random, so its output is noise. The
arithmetic is the real thing. This is the heart of attention (one more multiply, by
`Wo`, follows):

```python
q, k, v = matmul(x, self.Wq), matmul(x, self.Wk), matmul(x, self.Wv)
scores = [[(sum(q[i][t] * k[j][t] for t in range(D)) / math.sqrt(D)
            if j <= i else -1e9)               # the causal mask
           for j in range(n)] for i in range(n)]
weights = [softmax(row) for row in scores]     # each row adds up to 1
attended = matmul(weights, v)                  # weighted average of values
```

```bash
python3 phases/14-ai-inference/02-tiny-transformer-forward-pass/code/tiny_transformer.py
```

Then look at section 5 of the output. To produce each new word, the program runs the
whole sentence through the model again, including words it has already processed:

```console
== 5 · GENERATION, NAIVE: RE-RUN EVERYTHING PER TOKEN (NO CACHE) ==
  step 1: forward over 3 tokens -> 'always'   (p=0.42)   text so far: the model reads always
  step 2: forward over 4 tokens -> 'always'   (p=0.59)   text so far: the model reads always always
  step 3: forward over 5 tokens -> 'always'   (p=0.47)   text so far: the model reads always always always
  step 4: forward over 6 tokens -> 'always'   (p=0.66)   text so far: the model reads always always always always
  step 5: forward over 7 tokens -> 'always'   (p=0.84)   text so far: the model reads always always always always always
  step 6: forward over 8 tokens -> 'always'   (p=0.38)   text so far: the model reads always always always always always always
  each step re-embedded and re-attended ALL previous tokens.
  Lesson 03 caches the K/V vectors so a step only computes the
  new token -- same probabilities, a fraction of the work.
```

**Change one thing.** Replace `if j <= i else -1e9` with `if True else -1e9`. Section 6
flips to `False`: without the mask, a new word rewrites the past, and nothing can be
cached.

To run the sentence through the real model yourself (269 MB download, about 25 seconds):

```bash
python3 phases/14-ai-inference/08-model-formats-and-running-locally/code/real_model.py \
  attend "Asha ordered tea. Ravi ordered coffee. Asha ordered" tea
```

## Use It

| In the toy | In production |
|---|---|
| One head | Several heads side by side, each free to look for something different |
| Added position vector | RoPE rotation of queries and keys |
| Normalise after | Normalise before, usually RMSNorm |
| ReLU in the MLP | SwiGLU, which needs a third matrix |
| Build the full score table | FlashAttention: same result without ever storing the n x n table |
| Three nested loops | One GPU matrix multiply for all positions and all users |

The n x n table is why long context is expensive. Our thirteen-token sentence needs 169
scores. 128,000 tokens need 16 billion, per head, per layer.

## Ship It

[`outputs/checklist-transformer-shape.md`](../outputs/checklist-transformer-shape.md)
lists the parts in order, what breaks if you remove each one, and the weight-counting
sums above so you can check any model card.

## Key takeaways

- **Attention is a weighted average.** Query times key gives a score, softmax gives
  shares, and the values are mixed by those shares.
- **The same text answers different questions** because the query changes. In a bigram
  it cannot.
- **Seeing is not using.** A real model looked at "coffee" with weight 0.78 and still
  did not say it.
- **The causal mask means new words never change old ones.** That is what makes caching
  exact.
- **A layer is attention, then an MLP, each added to a running vector.** Most weights
  are in the MLP.
- **You can count a model's weights from its config** and match the published number
  exactly.
