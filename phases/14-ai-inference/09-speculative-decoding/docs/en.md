# Speculative Decoding: Draft, Verify, Repeat

> Let a cheap model guess four tokens, then let the expensive model check all four in the time one check used to take.

## The Problem

Lesson 03 left decode looking fundamentally sequential: token *N+1*
depends on token *N*, so generation is one expensive forward pass per
token, each reading all the weights (Lesson 01's bill). Batching helps
*across* users. But can one user's generation be sped up at all, when
every token depends on the last?

**Speculative decoding** says yes, by changing who guesses. A small,
cheap **draft model** proposes the next *k* tokens quickly. The large
**target model** then verifies the whole block in a single parallel
pass (prefill-style, Lesson 03: known tokens can be processed in
parallel, like proofreading a finished page instead of writing it word
by word). Accepted tokens keep their place; the first rejected token
is replaced by a target-sampled one and the rest of the block is
discarded; if all pass, a bonus token comes free from the same pass.
One target pass can yield up to *k*+1 tokens.

The subtle part, and the part that makes this legitimate rather than a
quality tradeoff, is the acceptance rule, which guarantees the output
is distributed *exactly* as if the target had sampled alone. This
lesson implements that rule with two bigram models and measures the
speedup: 3.0× fewer target passes at 55% draft acceptance.

## The Concept

### The intern and the expert, in one paragraph

Picture an intern drafting a paragraph and an expert red-penning the
whole page in one read. The expert does not rewrite accepted sentences;
she only corrects the first wrong one and discards everything after it
(since it was written continuing a sentence she has now changed). If the
intern's whole page is right, she adds one more sentence herself,
because her read-through also priced what comes next. The intern here
is a small draft model (10–100× cheaper per token); the expert is the
target. The page-checking trick is what parallel hardware (Lesson 03's
prefill) makes cheap: verifying *k* known tokens costs about one decode
step, not *k*.

### The acceptance rule: correction, not trust

Never trust the draft's choices directly, correct them
statistically. For each drafted token *x* sampled from the draft's
distribution *q*, compare against the target's probability *p(x)* for
that same position, and accept with probability
`min(1, p(x)/q(x))`. On rejection, discard the rest of the block and
sample a replacement from the adjusted distribution
`max(0, p−q)` normalized. The lesson's worked numbers:

```text
  draft guessed 'reads':    p=0.50 q=0.20  accept prob = 1.00
  draft guessed 'predicts': p=0.30 q=0.50  accept prob = 0.60
  draft guessed 'tokens':   p=0.20 q=0.30  accept prob = 0.67
  replacement on rejection ~ max(0,p-q) = [1.0, 0.0, 0.0]
```

Read the incentives: tokens the draft *underrates* (q < p) are always
accepted, the target would have wanted them *more* often than the
draft offered. Tokens the draft *overrates* get accepted only partly,
and rejections resample from exactly the mass the draft under-covered.
Bookkeeping proves the net distribution equals sampling from *p*
alone; the draft's only influence is on speed. (In greedy/temperature-0
mode the rule simplifies to matching the target's argmax, with the same
guarantee.)

### What the run shows: passes, acceptance, and the k dial

```text
  block 1: draft ['next', 'model', 'reads', 'tokens'] -> kept 2 (reject at 1)
  block 6: draft ['beside', 'sheds', 'file', 'makes'] -> kept 5 (all + bonus)
  tokens generated: 24
  target passes: 8 (vs 24 naive)  -> speedup 3.0x on target passes
  draft calls: 31; draft tokens accepted: 17/31 (55%)
```

Three numbers to reason with in production:

- **Target passes** are the expensive unit (Lesson 01's weight read).
  24 tokens in 8 passes = 3× speedup *if* a verifying pass over 4 known
  tokens really costs ≈ one decode step, true on parallel hardware
  for modest *k*, which is why block sizes live around 4–8.
- **Acceptance rate** (55% here with a deliberately weak 2-sentence
  draft) is the draft quality dial. Better drafts (trained on the same
  distribution, or the target's own early layers in some designs,
  "self-speculative" variants) accept 70–90%.
- **Block length k** trades waste against gain: each wasted draft call
  is cheap but not free, and rejected tokens after the first rejection
  are discarded work (their KV cache entries too. Lesson 03's cache
  must roll back to the accepted prefix).

The two generated texts in the run *differ*, correctly. Speculative
decoding preserves the target's distribution, not its exact random
draws; expect statistically identical quality, different samples, at
several times the speed. If a vendor's "speculative" mode changes your
model's answers systematically, it is not implementing the correction.

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 330" width="100%" style="max-width:720px" role="img" aria-label="Speculative decoding. A cheap draft model proposes k tokens sequentially. One parallel target pass verifies the block: tokens are accepted with probability min(1, p over q), the first rejection is replaced from the adjusted distribution and the rest discarded, and if all are accepted a bonus token is sampled from the same pass. The accepted prefix is appended and the loop repeats with a fraction of the target passes.">
  <defs>
    <marker id="p14i-ar" markerWidth="9" markerHeight="9" refX="6" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="currentColor"/></marker>
  </defs>
  <text x="380" y="26" text-anchor="middle" font-family="'JetBrains Mono', ui-monospace, monospace" font-size="14" font-weight="700" fill="currentColor">Draft k cheap guesses; verify all k in one expensive pass</text>
  <g font-family="'JetBrains Mono', ui-monospace, monospace" font-size="13" fill="currentColor">
    <rect x="20" y="60" width="200" height="56" rx="8" fill="#0fa07f" fill-opacity="0.12" stroke="#0fa07f" stroke-width="1.7"/>
    <text x="120" y="84" text-anchor="middle">draft model (cheap)</text>
    <text x="120" y="103" text-anchor="middle" fill-opacity="0.7">proposes k tokens fast</text>
    <rect x="280" y="60" width="220" height="56" rx="8" fill="#c94a12" fill-opacity="0.12" stroke="#c94a12" stroke-width="1.7"/>
    <text x="390" y="84" text-anchor="middle">target pass (one)</text>
    <text x="390" y="103" text-anchor="middle" fill-opacity="0.7">checks all k in parallel</text>
    <rect x="540" y="60" width="210" height="56" rx="8" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/>
    <text x="645" y="84" text-anchor="middle">accept min(1, p/q)</text>
    <text x="645" y="103" text-anchor="middle" fill-opacity="0.7">else resample max(0,p-q)</text>
    <line x1="220" y1="88" x2="270" y2="88" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14i-ar)"/>
    <line x1="504" y1="88" x2="536" y2="88" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14i-ar)"/>
    <rect x="170" y="160" width="360" height="56" rx="8" fill="#0fa07f" fill-opacity="0.12" stroke="#0fa07f" stroke-width="1.7"/>
    <text x="350" y="184" text-anchor="middle">append accepted prefix (+ bonus)</text>
    <text x="350" y="203" text-anchor="middle" fill-opacity="0.7">discard the rest, roll KV cache back</text>
    <path d="M645,116 L645,188 L538,188" fill="none" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14i-ar)"/>
    <text x="380" y="272" text-anchor="middle" fill-opacity="0.7">24 tokens: 24 target passes naive → 8 speculative (3.0x)</text>
  </g>
</svg>
```

## Build It

[`code/speculative.py`](code/speculative.py) builds two bigram models
over one 27-token vocabulary, target on 8 sentences, draft on 2, and
generates 24 tokens both ways. The verify loop is the lesson:

```python
for i, x in enumerate(proposals):
    prev = seq[-1] if i == 0 else proposals[i - 1]
    p = target[prev]
    accept_prob = min(1.0, p[x] / q_dists[i][x])
    if rng.random() < accept_prob:
        appended.append(x)                      # accepted
    else:
        appended.append(sample_from(adjusted(p, q_dists[i]), rng))
        break                                   # discard rest of block
```

One honest simplification: in the simulator, computing the target's
per-position distributions loops sequentially over the block, but it
is *counted* as one pass, because on parallel hardware a pass over
known tokens is one batched matmul (Lesson 03's prefill regime), not
*k* sequential ones. The draft, which must guess sequentially, really
does pay per token.

Run it:

```bash
python3 phases/14-ai-inference/09-speculative-decoding/code/speculative.py
```

```console
    accept prob = 1.00 / 0.60 / 0.67 for the three worked guesses
  naive:       tokens generated: 24; target passes: 24
  speculative: target passes: 8 (vs 24 naive) -> speedup 3.0x
               draft calls: 31; accepted: 17/31 (55%)
```

## Use It

| Toy (this lesson) | Production equivalent |
|---|---|
| 2-sentence draft bigram | A small sibling model (e.g. 1B draft for a 70B target), an early-exit layer set, or a distilled draft head |
| `min(1, p/q)` acceptance + `max(0,p-q)` resample | Speculative sampling in vLLM/TensorRT-LLM, same correction, batched over positions and users |
| 1 counted pass per block verification | One parallel target forward over block+prefix, KV entries for rejected tokens rolled back |
| Bonus token on full accept | The "free" token from the verification pass's last distribution |
| k=4 blocks, 55% acceptance | Tuned per deployment: acceptance rate measured online, k adapted; gains of 2–3× typical when draft quality is high |

Where it fits the phase's economics: speculative decoding attacks
Lesson 01's bill from the *latency* side, fewer target weight-reads
per token for a single sequence, complementary to batching's
amortization across sequences (Lesson 03). It costs draft compute and
verification waste on rejections, shines when the draft agrees often
(chat, code completion), and goes quiet when acceptance craters
(unfamiliar domains), engines therefore monitor acceptance as a
first-class metric (Lesson 06's counters) and can disable it per
traffic class.

## Ship It

The artifact is a speculative-decoding checklist:
[`outputs/checklist-speculative.md`](../outputs/checklist-speculative.md), the acceptance rule in plain words, the k/acceptance economics, and
the correctness checks (distribution preservation, KV rollback,
metric split) before enabling it. All counts are this lesson's run.

## Key takeaways

- **Speculation breaks decode's sequentiality safely**: a cheap draft proposes k tokens; one parallel target pass verifies them, up to k+1 tokens per expensive pass.
- **The correction is the contract**: accept drafted token *x* with probability `min(1, p(x)/q(x))`, else resample from `max(0, p−q)`. Output distribution = target's exactly; the draft buys speed only.
- **Measure acceptance rate**: toy 55% (weak draft) still yielded 3.0× fewer target passes (8 vs 24 for 24 tokens). Production drafts reach 70–90%, k tuned to agreement.
- **Rejection discards work**: the rest of the block and its KV entries are rolled back, the waste is the price of the wins, and it is metered in draft calls.
- **Different text, same statistics** is expected and correct; systematically different quality means the correction is missing.
