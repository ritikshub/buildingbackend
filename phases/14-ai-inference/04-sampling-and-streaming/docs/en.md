# Sampling and Streaming Tokens

> Temperature reshapes the lottery, top-p cuts its tail, then SSE carries each drawn token to the browser as it lands.

## The Problem

Lesson 01 ended with a choice the model refuses to make for you: given a
probability distribution over the vocabulary, *which token actually
happens?* Pick the argmax every time and text is deterministic, and
prone to the repetition loops Lesson 02 showed ("always always
always…"). Draw purely from the probabilities and the tail of the
distribution occasionally hands you a token the model itself rated at
0.001%, a nonsense word that then poisons everything after it, because
the loop feeds it back in.

Production APIs expose knobs for exactly this decision, `temperature`,
`top_p`, `top_k`, `max_tokens`, `seed`, and they are probability
surgery, not vibes. This lesson performs the surgery on one fixed logit
vector where every effect is visible in print, then solves the second
half of the problem: getting tokens to the user *as they are generated*,
over a byte stream that respects no frame boundaries at all.

## The Concept

The recipe card, before the cooking:

| You want | Reach for |
|---|---|
| Same answer every time (tests, extraction) | temperature 0, plus a seed where offered |
| Sane default chat | temperature ≈0.7 **or** top_p ≈0.9, one knob, not both |
| More variety | raise **one** of temperature / top_p |
| Stop repetition loops | a frequency/presence penalty |
| Guaranteed parseable JSON | constrained decoding (masking, below), not sampling luck |

### Temperature divides the logits before softmax

**Temperature** `T` rescales every logit before softmax:
`softmax(logits / T)`. `T=1` is the model's own distribution. `T<1`
(0.5, say) doubles every gap, sharpening toward the argmax; `T>1`
flattens toward uniform, giving tail tokens real chances. As `T→0` the
distribution collapses onto the argmax, greedy decoding is the limit
case, not a separate algorithm:

```text
  temperature=0.5   reads=0.59  predicts=0.32  writes=0.05  always=0.02
  temperature=1.0   reads=0.42  predicts=0.31  writes=0.13  always=0.08  tokens=0.04  .=0.02
  temperature=2.0   reads=0.30  predicts=0.26  writes=0.16  always=0.13  tokens=0.09  .=0.06
```

Same logits throughout, temperature changes only how flat the lottery
is. Two operational notes: at very low temperature, floating-point ties
and batch-dependent kernel reductions can still flip argmaxes, so
"temperature 0" is *usually* deterministic, not a proof; and a `seed`
parameter (where an API offers one) pins the random draws, which is
what makes a flaky generation reproducible in a bug report.

### Top-k and top-p delete the tail before drawing

Sampling from the raw distribution means eventually drawing from its
tail. Two filters cut the tail, in different currencies:

- **Top-k** keeps only the *k* most probable tokens, zeroes the rest,
  renormalizes. A fixed candidate count, regardless of confidence.
- **Top-p** (nucleus sampling) keeps the smallest set of tokens whose
  total probability reaches *p*, zeroes the rest. When the model is
  confident the set is tiny (`reads` at 0.59 under T=0.5 needs few
  companions); when it is torn between candidates the set grows.

```text
  top_k(k=2)       reads=0.57  predicts=0.43
  top_p(p=0.80)    reads=0.49  predicts=0.36  writes=0.15
  top_p(p=0.95)    reads=0.43  predicts=0.32  writes=0.13  always=0.09  tokens=0.04
```

Both renormalize after cutting, the kept probabilities are divided by
their sum so they again total 1. In APIs these compose (temperature
first, then nucleus, is the common order), and the practical guidance is
boring and correct: adjust **one** of temperature/top-p at a time, or
you will not know which knob caused the weird output.

### Seeded draws: reproducibility is a feature you switch on

With seed 42 this lesson's draws are fixed sequences,
`['predicts', 'reads', 'reads', 'reads', 'writes']` at T=1.0, which is
the property you want in tests and evals, and the opposite of what you
want in a product demo. Think of the seed as a preset sequence of dice
rolls: same seed, same rolls, same picks, every run. The same seed at T=0.5 produced
`['predicts', 'reads', 'reads', 'reads', 'predicts']`: note how the
sharper distribution mostly agrees with itself *and* with T=1.0, because
the top candidates are the same, temperature changes the odds, not the
ranking.

That last sentence is the mental model to keep: filters and temperature
reshape a fixed ranking. They cannot make the model "more creative" in
any sense beyond drawing further down its own list, and drawing from
further down is a quality tradeoff, not a creativity dial.

### Repetition penalties tax tokens already used

Even a well-tuned sampler loops, because once a phrase repeats, the
context now contains it twice and the model finds a third occurrence
ever more likely, autoregression's feedback again. A **frequency
penalty** subtracts a constant from a token's logit per prior occurrence
in the generated text (a *presence* variant subtracts once if used at
all):

```text
  greedy, no memory:        ['reads', 'reads', 'reads', 'reads']
  greedy + frequency pen.:  ['reads', 'predicts', 'reads', 'writes']
```

Each repeat makes the next repeat harder, "reads" wins once, then
"predicts" (untaxed) beats taxed "reads", then "reads" returns taxed
only once (1.4) against "writes" (1.2), then "writes" finally wins.
Crude, stateless arithmetic on the logit vector, offered by most APIs
under names like `frequency_penalty` / `repetition_penalty`.

### Beyond filters: masking tokens that cannot legally appear

Filters reshape probabilities; **constrained decoding** deletes
possibilities outright. A grammar or JSON schema defines which tokens
may legally come next at each position; the engine sets every other
token's logit to −∞ before sampling (a *logit mask*), so invalid output
is not unlikely but impossible. This is how structured-output modes
guarantee parseable JSON. The cost is real: masking fights the model's
distribution, can degrade quality if the grammar is wrong, and adds
per-step CPU work, which is why it is a mode you enable deliberately,
not a default.

### Streaming: tokens are events, not chunks

Because generation is sequential and per-token expensive (Lesson 03),
users should see tokens as they land instead of waiting for a 30-second
response, that wait is **time-to-first-token** vs total latency, and
streaming fixes the *perceived* half of both. The wire format in
wide use is **Server-Sent Events** (Phase 2's SSE): an HTTP response
with `Content-Type: text/event-stream`, carrying frames of the form

```text
data: {"token": "The", "index": 0}

data: {"token": " model", "index": 1}

```

Note the leading space in `" model"`: tokens are sub-word pieces, and
reassembly is plain concatenation, spaces and all. A final frame carries
the finish reason and usage counts, which is how the client learns the
stream ended normally rather than being cut.

The network, however, delivers bytes in arbitrary chunks: a 7-byte slice
can end mid-line, mid-JSON, mid-codepoint. The client rule is absolute:
**never parse a chunk; parse a frame.** Buffer bytes until the blank
line (`\n\n`) terminates a frame, then decode that frame whole:

```text
  delivered as 27 chunks of <=7 bytes (frames split mid-line, mid-UTF8);
  client reassembled: 'The model reads tokens.'
  exact match with the token stream: True
```

Done right, a mid-stream disconnect degrades to "everything up to the
last complete frame is valid text", resumable state, not corruption.
Done wrong (parsing per-chunk), the first unlucky TCP segmentation
boundary becomes a JSON error in production. Two more streaming
obligations follow from Lesson 03's economics: the server keeps
generating (and billing) whether or not a slow client reads, flow
control means buffering or backpressure, not hope, and idle timeouts
must distinguish "model thinking" from "connection dead", usually with
keep-alive comment frames (`: ping\n\n`).

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 320" width="100%" style="max-width:720px" role="img" aria-label="Sampling then streaming. Logits pass through temperature scaling, then top-k or top-p filtering, then a seeded draw picks one token. The token is framed as a Server-Sent Event and streamed over HTTP in arbitrary byte chunks. The client buffers until a blank line completes a frame, then appends the token. A final frame carries the finish reason.">
  <defs>
    <marker id="p14d-ar" markerWidth="9" markerHeight="9" refX="6" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="currentColor"/></marker>
  </defs>
  <text x="380" y="26" text-anchor="middle" font-family="'JetBrains Mono', ui-monospace, monospace" font-size="14" font-weight="700" fill="currentColor">Reshape the distribution, draw one token, stream the frame</text>
  <g font-family="'JetBrains Mono', ui-monospace, monospace" font-size="13" fill="currentColor">
    <rect x="20" y="70" width="150" height="52" rx="8" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/>
    <text x="95" y="92" text-anchor="middle">logits</text>
    <text x="95" y="110" text-anchor="middle" fill-opacity="0.7">top: reads 2.4</text>
    <rect x="210" y="70" width="190" height="52" rx="8" fill="#c94a12" fill-opacity="0.12" stroke="#c94a12" stroke-width="1.7"/>
    <text x="305" y="92" text-anchor="middle">temperature / T</text>
    <text x="305" y="110" text-anchor="middle" fill-opacity="0.7">T&lt;1 sharp · T&gt;1 flat</text>
    <rect x="420" y="70" width="150" height="52" rx="8" fill="#0fa07f" fill-opacity="0.12" stroke="#0fa07f" stroke-width="1.7"/>
    <text x="495" y="92" text-anchor="middle">top-k / top-p</text>
    <text x="495" y="110" text-anchor="middle" fill-opacity="0.7">cut the tail</text>
    <rect x="610" y="70" width="130" height="52" rx="8" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/>
    <text x="675" y="92" text-anchor="middle">seeded draw</text>
    <text x="675" y="110" text-anchor="middle" fill-opacity="0.7">one token</text>
    <line x1="170" y1="96" x2="200" y2="96" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14d-ar)"/>
    <line x1="404" y1="96" x2="414" y2="96" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14d-ar)"/>
    <line x1="570" y1="96" x2="600" y2="96" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14d-ar)"/>
    <rect x="140" y="170" width="220" height="52" rx="8" fill="#0fa07f" fill-opacity="0.12" stroke="#0fa07f" stroke-width="1.7"/>
    <text x="250" y="192" text-anchor="middle">SSE frame per token</text>
    <text x="250" y="210" text-anchor="middle" fill-opacity="0.7">data: {...} + blank line</text>
    <rect x="420" y="170" width="240" height="52" rx="8" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/>
    <text x="540" y="192" text-anchor="middle">client buffers frames</text>
    <text x="540" y="210" text-anchor="middle" fill-opacity="0.7">then appends the token</text>
    <path d="M675,122 L675,196 L668,196" fill="none" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14d-ar)"/>
    <line x1="360" y1="196" x2="410" y2="196" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14d-ar)"/>
    <text x="380" y="262" text-anchor="middle" fill-opacity="0.7">final frame: finish reason + usage · chunks may split anywhere</text>
  </g>
</svg>
```

## Build It

[`code/sampling_streaming.py`](code/sampling_streaming.py) operates on
one fixed logit vector, `reads 2.4, predicts 2.1, writes 1.2, always
0.8, tokens 0.0, . −0.8`, so every shaping effect is comparable across
sections. The three operations are each a few lines:

```python
def softmax_temp(logits, temperature=1.0):
    scaled = [x / temperature for x in logits]
    peak = max(scaled)
    exps = [math.exp(x - peak) for x in scaled]
    total = sum(exps)
    return [e / total for e in exps]

def top_p(probs, p):
    order = sorted(range(len(probs)), key=lambda i: probs[i], reverse=True)
    keep, mass = set(), 0.0
    for i in order:
        keep.add(i)
        mass += probs[i]
        if mass >= p:
            break
    # zero the rest, renormalize
    ...
```

And the streaming half is a frame buffer, the piece that survives real
networks:

```python
buffer, received = b"", []
for chunk in chunks:                      # arbitrary byte boundaries
    buffer += chunk
    while b"\n\n" in buffer:              # only complete frames parse
        frame, buffer = buffer.split(b"\n\n", 1)
        payload = frame.decode("utf-8").removeprefix("data: ")
        received.append(json.loads(payload)["token"])
```

Run it:

```bash
python3 phases/14-ai-inference/04-sampling-and-streaming/code/sampling_streaming.py
```

```console
== 1 · TEMPERATURE: SAME LOGITS, FOUR SHAPES OF LUCK ==
  temperature=0.5   reads=0.59  predicts=0.32  writes=0.05  always=0.02
  temperature=1.0   reads=0.42  predicts=0.31  writes=0.13  ...  .=0.02
  temperature=2.0   reads=0.30  predicts=0.26  writes=0.16  ...  .=0.06

== 4 · REPETITION PENALTY: GREEDY THAT REMEMBERS ==
  greedy, no memory:        ['reads', 'reads', 'reads', 'reads']
  greedy + frequency pen.:  ['reads', 'predicts', 'reads', 'writes']

== 5 · STREAMING: TOKENS AS SERVER-SENT EVENTS, CHUNKS BE DAMNED ==
  5 tokens -> 5 SSE frames, 188 bytes on the wire.
  delivered as 27 chunks of <=7 bytes; client reassembled: 'The model reads tokens.'
  exact match with the token stream: True
```

## Use It

| Toy (this lesson) | Production equivalent |
|---|---|
| `softmax_temp(logits, T)` | `temperature` request parameter; T=0 ≈ greedy (with floating-point caveats) |
| `top_k` / `top_p` filters | `top_k` / `top_p` parameters, composed after temperature in most stacks |
| Seeded `random.Random(42)` draws | `seed` parameter where offered, pins draws for tests/evals; batching can still jostle results |
| Frequency penalty subtraction | `frequency_penalty` / `repetition_penalty` request parameters |
| `data: {...}\n\n` frames | SSE streaming (`text/event-stream`) or chunked JSON in provider APIs; final frame carries `finish_reason` + token usage |
| Frame-buffer client parser | `EventSource`/fetch-stream readers in browsers and SDKs, buffering to `\n\n` is exactly their job |
| 7-byte chunk torture test | Real TCP/TLS chunking, proxies buffering, mobile reconnects, the reason the buffer exists |

The serving side has its own obligations the toy frames: flush per
token (a buffered proxy silently converts streaming back into
wait-for-everything, disable proxy buffering, e.g. `X-Accel-Buffering:
no` on nginx), send keep-alive comments on long thinking pauses, and
decide what a disconnected client's slot costs while its server-side
generation runs on (Lesson 06 budgets this).

## Ship It

The artifact is a sampling-and-streaming checklist:
[`outputs/checklist-sampling-streaming.md`](../outputs/checklist-sampling-streaming.md), which knob does what, sane starting values per use case, and the
streaming failure modes (buffered proxies, partial frames, slow
clients) to test before launch. Every claim in it is output you can
reproduce from this lesson's code.

## Key takeaways

- **Temperature divides logits before softmax**: T<1 sharpens toward greedy, T>1 flattens toward uniform. It reshapes odds, never the ranking.
- **Top-k fixes a candidate count; top-p fixes probability mass.** Both cut the tail (where nonsense lives) and renormalize. Adjust one knob at a time.
- **Seeds pin the lottery.** Same seed + same settings = same draws, the prerequisite for reproducible tests, evals, and bug reports. Temperature 0 is *usually*, not provably, deterministic.
- **Repetition is a decoding pathology** with a cheap partial fix: frequency/presence penalties tax already-used tokens per occurrence.
- **Stream tokens as SSE frames, parse frames never chunks.** Buffer to the blank line; disconnects then lose at most the partial frame. Flush per token, mind proxy buffering, and end with a finish/usage frame.
