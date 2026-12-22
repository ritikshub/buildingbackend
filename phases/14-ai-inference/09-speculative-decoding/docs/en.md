# Speculative Decoding: Draft, Verify, Repeat

> A small model guesses four words. The big one checks all four in the time it takes to write one.

## The Problem

Lesson 03 made a server faster for a crowd. It did nothing for one person: each token
still needs a full read of the big model, and token 7 cannot start until token 6 exists.

But consider how easy most tokens are. After "Monday, Tuesday, Wednesday," even a tiny
model gives "Thursday" 80%. You do not need a 70-billion-weight model for that one. You
need it for the hard ones. The trouble is that you do not know in advance which ones are
hard.

**Speculative decoding** lets a small **draft** model guess several tokens ahead, and
has the big **target** model check them all at once. Here it is with two toy models:

```console
== 4 · SPECULATIVE: DRAFT BLOCKS, ONE TARGET PASS PER BLOCK ==
  block 1: draft next model reads tokens -> next token   (kept 1, then the target's own word)
  block 2: draft . predicting the model -> . predicting the weights   (kept 3, then the target's own word)
  block 3: draft predicts token cache the -> .   (kept 0, then the target's own word)
  block 4: draft and . with and -> and . with a   (kept 3, then the target's own word)
  block 5: draft makes a deadline is -> deadline   (kept 0, then the target's own word)
  block 6: draft beside sheds file makes -> beside sheds file makes is   (kept all + a free token)
  block 7: draft reads tokens and and -> reads tokens and again   (kept 3, then the target's own word)
  block 8: draft beside . makes -> beside . makes   (kept all)
  text: the next token . predicting the weights . and . with a deadline beside sheds file makes is reads tokens and again beside . makes
  tokens generated: 24
  target passes: 8 (vs 24 naive)  -> speedup 3.0x on target passes
  accepted out of everything drafted: 17/31 (55%)
  accepted out of those the target got to check: 17/23 (74%)  <- the rate section 5 uses
```

24 tokens needed 8 passes of the expensive model instead of 24. The surprising part is
that **the output is not a compromise**. It has exactly the same odds as if the big
model had written every word alone. This lesson shows why, and also when the trick makes
things slower.

## The Concept

### Why checking is cheaper than writing

To write four tokens, the big model needs four passes, because each one depends on the
last. To *check* four tokens that already exist, it needs one. All four are known, so
they can be processed side by side, just like a prompt in prefill (Lesson 03). One read
of the weights, four answers.

It is the difference between writing a page and proofreading one.

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 270" width="100%" style="max-width:720px" role="img" aria-label="Block 2 of the run. The draft proposes: full stop, predicting, the, model. The target checks all four in one pass and accepts the first three. It rejects model and writes weights instead. Four tokens come out of one expensive pass.">
  <defs><marker id="p14i-a" markerWidth="9" markerHeight="9" refX="6" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="currentColor"/></marker></defs>
  <g font-family="'JetBrains Mono', ui-monospace, monospace" font-size="13" fill="currentColor" text-anchor="middle">
    <text x="380" y="24" font-size="14" font-weight="700">Block 2: four tokens from one expensive pass</text>
    <text x="20" y="74" text-anchor="start">draft guesses</text><text x="20" y="92" text-anchor="start" fill-opacity="0.75">4 cheap steps</text>
    <text x="20" y="156" text-anchor="start">target checks</text><text x="20" y="174" text-anchor="start" fill-opacity="0.75">1 costly pass</text>
    <text x="20" y="238" text-anchor="start">you get</text>
    <g fill="currentColor" fill-opacity="0.07" stroke="currentColor" stroke-width="1.6"><rect x="180" y="58" width="90" height="40" rx="7"/><rect x="310" y="58" width="120" height="40" rx="7"/><rect x="470" y="58" width="90" height="40" rx="7"/><rect x="600" y="58" width="110" height="40" rx="7"/></g>
    <text x="225" y="83">.</text><text x="370" y="83">predicting</text><text x="515" y="83">the</text><text x="655" y="83">model</text>
    <rect x="170" y="140" width="550" height="40" rx="8" fill="#c94a12" fill-opacity="0.12" stroke="#c94a12" stroke-width="1.7"/>
    <text x="225" y="165">yes</text><text x="370" y="165">yes</text><text x="515" y="165">yes</text><text x="655" y="165" font-weight="700" fill="#c94a12">no</text>
    <g stroke="currentColor" stroke-width="1.6"><path d="M225 98 L225 132" marker-end="url(#p14i-a)"/><path d="M370 98 L370 132" marker-end="url(#p14i-a)"/><path d="M515 98 L515 132" marker-end="url(#p14i-a)"/><path d="M655 98 L655 132" marker-end="url(#p14i-a)"/></g>
    <g fill="#0fa07f" fill-opacity="0.13" stroke="#0fa07f" stroke-width="1.6"><rect x="180" y="214" width="90" height="38" rx="7"/><rect x="310" y="214" width="120" height="38" rx="7"/><rect x="470" y="214" width="90" height="38" rx="7"/><rect x="600" y="214" width="110" height="38" rx="7"/></g>
    <text x="225" y="238">.</text><text x="370" y="238">predicting</text><text x="515" y="238">the</text><text x="655" y="238" font-weight="700">weights</text>
  </g>
</svg>
```

Everything after a rejected word is thrown away, because it was written to follow a word
that is no longer there. But a rejection is not a wasted pass: the big model supplies
the right word on the spot. And if it accepts all four, it adds a fifth for free, since
it has already worked out what comes next. That happened in block 6. So every pass gives
between 1 and 5 tokens.

### The rule that keeps it honest

Suppose the big model gives "reads" 50%, and the draft thinks 20%. How do you use the
draft's guesses without its opinions leaking into the output?

For each guessed token, compare the target's probability *p* with the draft's
probability *q*:

- **Accept** with probability p/q, or always if p is larger.
- If you **reject**, choose a replacement from what the draft under-rated: take p - q
  for every token, drop the negatives, and scale to 1.

Three possible words, with the numbers:

```console
== 1 · THE ACCEPTANCE RULE, ON ONE POSITION ==
  draft guessed 'reads': p=0.50 q=0.20  accept with prob min(1, p/q) = 1.00
  draft guessed 'predicts': p=0.30 q=0.50  accept with prob min(1, p/q) = 0.60
  draft guessed 'tokens': p=0.20 q=0.30  accept with prob min(1, p/q) = 0.67
  on rejection, replacement is drawn from max(0,p-q) normalized = [1.0, 0.0, 0.0]
  'predicts' by hand: drafted 0.50 x accepted 0.60 = 0.30 = p
  'reads' by hand:    0.20 x 1.00 + rejected 0.30 x 1.00 = 0.50 = p
```

Follow "predicts". The draft proposes it 50% of the time, which is too often, since the
target only wants 30%. Accepting 60% of those gives 0.50 x 0.60 = **0.30**, exactly
right.

Follow "reads". The draft proposes it 20% of the time and it is always accepted: 0.20.
It also receives every rejection. Those are 0.50 x 0.40 from "predicts" and 0.30 x 0.33
from "tokens", 0.30 in total. 0.20 + 0.30 = **0.50**. Right again.

If that feels too neat, roll the dice 200,000 times:

```console
== 2 · DO NOT TAKE IT ON TRUST: 200,000 DRAWS ==
  token       draft q  target p  with the rule  trusting the draft
  reads         0.200     0.500          0.500               0.201
  predicts      0.500     0.300          0.300               0.500
  tokens        0.300     0.200          0.200               0.300
  accepted 70.0%; theory says sum of min(p, q) = 70.0%
```

The column with the rule matches the target to three decimals. The last column shows
what happens if you skip the check and trust the draft: you get the *small* model's
opinions at the big model's price.

So the text may differ from run to run, as any sampled text does, but its quality is the
big model's. If a mode that uses this rule gives measurably worse answers, it has a bug.
Some engines offer looser rules that accept more guesses on purpose, trading exactness
for speed, so check which one you have.

### Two acceptance rates, and only one is useful

The run reported 55% and 74%. Both are correct:

- **17 of 31 drafted** (55%) counts guesses that were discarded without anyone looking
  at them, because an earlier one failed.
- **17 of 23 checked** (74%) counts only guesses the target actually judged.

If each checked guess is accepted with probability *a*, one pass gives on average 1 + a
+ a² + ... + aᵏ tokens. With a = 0.74 and four guesses, that is 1 + 0.74 + 0.55 + 0.41 +
0.30 = **3.0**. That is what we measured: 24 tokens in 8 passes. Put 0.55 in the same
formula and you get 2.1, and you would wrongly think something was broken. When you read
an acceptance rate on a dashboard, find out which one it is.

### When it makes things slower

"3 times fewer passes" is not "3 times faster". The draft model takes time too. This
table includes it:

```console
== 5 · WHEN DOES IT PAY? TOKENS PER UNIT OF TIME, PLAIN DECODING = 1.0 ==
  one draft token costs 5% of a target pass
    accept rate      k=1     k=2     k=4     k=8    k=16
            30%     1.24    1.26    1.19    1.02    0.79
            50%     1.43    1.59    1.61    1.43    1.11
            74%     1.66    2.08    2.49    2.56    2.12
            90%     1.81    2.46    3.41    4.38    4.63
  one draft token costs 30% of a target pass
    accept rate      k=1     k=2     k=4     k=8    k=16
            30%     1.00    0.87    0.65    0.42    0.25
            50%     1.15    1.09    0.88    0.59    0.34
            74%     1.34    1.43    1.36    1.06    0.66
            90%     1.46    1.69    1.86    1.80    1.44
  below 1.0 means speculation made it SLOWER.
```

- **A cheap draft and easy text**: 4.6 times faster at best.
- **A draft that costs 30%**: at most 1.9 times, even when it is right 90% of the time.
- **A poor, costly draft guessing 16 ahead**: 0.25, a *quarter* of the original speed.

So a longer guess is not better. The best length depends on how often the draft is
right, which depends on the text. Code and boilerplate are easy to guess. Poetry is not.

There is one more cost that the table leaves out. On a busy server, batching (Lesson 03)
already keeps the hardware occupied, and guesses that get thrown away take compute from
other users. **Speculation helps most when the machine is quiet** and can hurt when it
is full. Good engines turn it down under load.

## Build It

[`code/speculative.py`](code/speculative.py) uses two word-counting models like the one
in Lesson 01. The target read eight sentences, the draft only two of them. The core is
short:

```python
for i, x in enumerate(proposals):
    prev = seq[-1] if i == 0 else proposals[i - 1]     # the word before x
    p = target[prev]                                   # the big model's odds
    if rng.random() < min(1.0, p[x] / q_dists[i][x]):
        appended.append(x)                             # accepted
    else:
        appended.append(sample_from(adjusted(p, q_dists[i]), rng))
        break                                          # drop the rest
```

One simplification: this loop asks the target one position at a time and we *count* it
as a single pass. On a GPU it really is one.

```bash
python3 phases/14-ai-inference/09-speculative-decoding/code/speculative.py
```

**Change one thing.** Make the draft as good as the target with `DRAFT_CORPUS =
TARGET_CORPUS`. Every guess is accepted and 24 tokens take 5 passes. That is the ceiling
for four guesses, and it is not worth having: a draft as big as the target saves
nothing.

## Use It

| Where the guesses come from | Good for |
|---|---|
| A small model from the same family | General use. It must share the target's tokenizer |
| Extra output layers trained onto the big model (**Medusa**, **EAGLE**) | No second model to host |
| Copying from the prompt (**prompt lookup**) | Editing and summarising, where the output repeats the input. No model at all |

The last one is worth trying first. If someone asks you to fix one line in a 200-line
file, 199 lines of the answer are already in the prompt, and guessing them costs
nothing.

In practice, expect about 2 to 3 times on suitable work; that is what the original paper
reported. Watch three things: the acceptance rate, tokens per second *with your real
traffic*, and whether speed drops when the server is full. Rejected tokens must also be
removed from the KV cache.

## Ship It

[`outputs/checklist-speculative.md`](../outputs/checklist-speculative.md) has the tests
to run before switching it on, and the signs that you should switch it off.

## Key takeaways

- **Checking known tokens takes one pass; writing them takes one each.** That gap is the
  whole trick.
- **The output has the big model's odds exactly.** We checked it with 200,000 draws, and
  you can check it with a pencil.
- **Accept with probability p/q; replace from what is left of p - q.** Skip this and you
  ship the small model.
- **Ask which acceptance rate you are looking at.** Drafted and checked gave 55% and 74%
  for the same run.
- **It can make things slower.** Poor guesses, a costly draft, or a full server all turn
  the gain into a loss.
