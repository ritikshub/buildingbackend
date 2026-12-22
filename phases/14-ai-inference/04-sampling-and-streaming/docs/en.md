# Sampling and Streaming Tokens

> The model hands you odds. Turning odds into words, and words into bytes on a wire, is your job.

## The Problem

We let a real model continue "The capital of France is", always taking the most likely
token. This is what came out:

```console
The capital of France is the capital of the country.

The capital of France is the capital of the country.

The capital of
prompt 5 tokens, first token after 11.4 s; 23 more in 56.2 s; 28 token-passes through the model
```

It is stuck. It wrote a sentence, and the most likely thing to follow that sentence is
the same sentence. Taking the best option at every step gave a bad result overall.

The obvious fix is to roll a die instead. That has its own problem, which is a matter of
arithmetic. Suppose the model puts 97% on sensible tokens and spreads the last 3% over
thousands of silly ones:

```console
== 5 · HOW OFTEN DOES THE TAIL GET PICKED? ==
  tail holds  3.0% -> chance a 200-token answer contains at least one: 99.8%
  tail holds  1.0% -> chance a 200-token answer contains at least one: 86.6%
  tail holds  0.1% -> chance a 200-token answer contains at least one: 18.1%
  every step is a fresh draw, so a small tail is nearly certain
  to be hit once in a long answer. That is the case for top-p.
```

So always picking the top token loops, and picking freely goes wrong once in nearly
every long answer. The settings on every model API (`temperature`, `top_p`, penalties)
exist to find a way between those two. This lesson builds them, then deals with what
happens next: getting tokens to a browser over a network that cuts your data wherever it
likes.

## The Concept

### Temperature: stretch or squeeze the gaps

**Temperature** divides every logit by T before softmax. Do it by hand for the top two
tokens, "reads" at 2.4 and "predicts" at 2.1. The gap is 0.3:

| T | Gap becomes | "reads" is more likely by |
|---|---|---|
| 0.5 | 0.6 | e^0.6 = 1.8 times |
| 1 | 0.3 | e^0.3 = 1.35 times |
| 2 | 0.15 | e^0.15 = 1.16 times |

Low temperature makes the favourite stronger. High temperature gives outsiders a chance.
All six tokens together:

```console
== 1 · TEMPERATURE: SAME LOGITS, THREE SHAPES OF LUCK ==
  temperature=0.5              reads=0.59  predicts=0.32  writes=0.05  always=0.02  tokens=0.00
  temperature=1.0              reads=0.42  predicts=0.31  writes=0.13  always=0.08  tokens=0.04  .=0.02
  temperature=2.0              reads=0.30  predicts=0.26  writes=0.16  always=0.13  tokens=0.09  .=0.06
  T=0.5 doubles the gaps (reads dominates); T=2 halves them
  (even '.' becomes a real possibility). The model did not
  change -- only how flat the lottery is.
```

The *order* never changes, only the odds. High temperature is not a creativity dial; it
makes the model pick further down its own list. At T = 0 there is nothing to divide by,
so APIs treat it as "take the top one".

### Top-k and top-p: cut off the tail

Instead of making silly tokens rare, remove them:

- **Top-k** keeps the *k* best. Simple, but blind: 40 candidates when one is obvious,
  and 40 when a thousand would do.
- **Top-p** keeps the smallest group that adds up to *p*. When the model is sure, that
  is one or two tokens. When it is not, it is many.

After cutting, the survivors are scaled up so they add to 1 again:

```console
== 2 · TOP-K AND TOP-P: CUT THE TAIL BEFORE DRAWING ==
  top_k(k=2)                   reads=0.57  predicts=0.43
  top_p(p=0.80)                reads=0.49  predicts=0.36  writes=0.15
  top_p(p=0.95)                reads=0.43  predicts=0.32  writes=0.13  always=0.09  tokens=0.04
  top-k fixes a count; top-p fixes a probability mass, so the
  candidate set shrinks when the model is confident and grows
  when it is not. Both delete the tail that produces nonsense
  tokens the model itself rated near-impossible.
```

Check the top-p 0.80 row yourself. "reads" 0.42 + "predicts" 0.31 = 0.73, not enough.
Add "writes" at 0.13 and you pass 0.80, so three stay.

A sensible start is temperature 0.7 *or* top-p 0.9. Change one at a time, or you will
not know which one did what.

### Seeds, and why temperature 0 is not a promise

The die is a random number generator, so fixing its **seed** fixes the rolls:

```console
== 3 · SEEDED DRAWS: SAME RULE, DIFFERENT LOTTERY TICKETS ==
  greedy (T->0)        -> 'reads' every time
  sample, T=1.0        -> ['predicts', 'reads', 'reads', 'reads', 'writes']  (seed 42)
  sample, T=0.5        -> ['predicts', 'reads', 'reads', 'reads', 'predicts']  (seed 42)
  sample, top_p=0.8    -> ['predicts', 'reads', 'reads', 'reads', 'predicts']  (seed 42)
```

The rows look alike because the same seed gives the same five rolls each time. Only a
roll near a boundary lands differently when the odds shift.

You might expect temperature 0 to be perfectly repeatable. On a hosted API it often is
not. In 2025, engineers at Thinking Machines traced the main cause: the server batches
your request with whoever else is there (Lesson 03), the batch size changes how sums are
grouped inside the GPU, and floating-point addition gives slightly different results
when regrouped. When two tokens are nearly tied, that is enough to flip the winner. So
**other people's traffic can change your output**. Do not write a test that compares
model text byte for byte.

### Penalties: charge for repeats

A **frequency penalty** subtracts a fixed amount from a token's logit for each time it
has been used. With a penalty of 1.0:

| Step | reads | predicts | writes | Picked |
|---|---|---|---|---|
| 1 | 2.4 | 2.1 | 1.2 | reads |
| 2 | 1.4 | 2.1 | 1.2 | predicts |
| 3 | 1.4 | 1.1 | 1.2 | reads |
| 4 | 0.4 | 1.1 | 1.2 | writes |

Without it, greedy would say "reads" four times. A **presence penalty** charges once,
however often the token was used. `repetition_penalty`, found in many open-source
engines, *divides or multiplies* the logit instead, so its neutral value is 1 and not 0.
Copying a number from one setting to the other is a common mistake.

Penalties hit everything that repeats, including things that should. In JSON, quotes and
braces appear constantly, and a strong penalty will push the model away from them.

### Streaming: read frames, never chunks

A 500-token answer can take ten seconds. Nobody waits for that in silence, so servers
send each token as it is made, usually as **Server-Sent Events** (Phase 2, Lesson 12).
Each event is a line starting with `data:` and ends with a blank line:

```text
data: {"token": "The", "index": 0}

data: {"token": " model", "index": 1}

```

The space in `" model"` belongs to the token. Join tokens with nothing in between and
the text is right.

TCP moves bytes, not events. It may deliver half an event, or three at once. We cut the
stream every 7 bytes and tried both ways of reading it:

```console
== 6 · STREAMING: TOKENS AS SERVER-SENT EVENTS, CHUNKS BE DAMNED ==
  5 tokens + 1 ping + 1 final event, 229 bytes on the wire. First frame:
    b'data: {"token": "The", "index": 0}\n\n'
  parse every chunk as if it were an event:
    one event per chunk (your laptop):  0/6 fail
    chunks of 7 bytes (a bad network):  32/33 fail
  buffer until the blank line, same 7-byte chunks:
    'The model reads tokens.'
  exact match with the token stream: True   finish_reason: 'stop'
  the rule: never parse a chunk, parse a FRAME. Buffer until
  the blank line, and a disconnect becomes 'last good token',
  not corrupted text.
```

Look at the three chunks that did *not* fail. They were the pieces `"token"`, `"token"`
and `"index"`, which happen to be valid JSON strings. So the careless parser does not
even fail cleanly. And the line above it is why the bug ships: on your own machine every
chunk tends to hold exactly one event, and the careless version passes every test.

### One emoji, three tokens

A token is a run of bytes, and it does not have to be a whole character. The real
SmolLM2 tokenizer turns 🍕 into three tokens, none of which means anything alone. A
server that converts each token to text as it arrives produces the black diamonds you
may have seen in chat apps:

```console
== 7 · ONE EMOJI, THREE TOKENS, AND A SERVER BUG ==
  token bytes:            [b' pizza', b' \xf0\x9f', b'\x8d', b'\x95', b'!']
  decode token by token:  ' pizza ���!'
  incremental decoder:    [' pizza', ' ', '', '🍕', '!']
  joined:                 ' pizza 🍕!'
  the fix is to send nothing until the character is complete.
```

The fix is one standard-library object, an **incremental decoder**. It holds back
incomplete bytes and returns an empty string until the character is finished. Hindi,
Chinese and emoji all hit this. English does not, which is why it reaches production.

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 210" width="100%" style="max-width:720px" role="img" aria-label="Three tokens arrive one after another holding the bytes F0 9F, then 8D, then 95. The incremental decoder outputs nothing for the first two and the pizza emoji after the third, when all four bytes are present.">
  <defs><marker id="p14d-a" markerWidth="9" markerHeight="9" refX="6" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="currentColor"/></marker></defs>
  <g font-family="'JetBrains Mono', ui-monospace, monospace" font-size="14" fill="currentColor" text-anchor="middle">
    <text x="380" y="24" font-weight="700">Hold the bytes until they make a character</text>
    <rect x="60" y="50" width="180" height="44" rx="8" fill="#c94a12" fill-opacity="0.12" stroke="#c94a12" stroke-width="1.7"/><text x="150" y="77">F0 9F</text>
    <rect x="290" y="50" width="180" height="44" rx="8" fill="#c94a12" fill-opacity="0.12" stroke="#c94a12" stroke-width="1.7"/><text x="380" y="77">8D</text>
    <rect x="520" y="50" width="180" height="44" rx="8" fill="#c94a12" fill-opacity="0.12" stroke="#c94a12" stroke-width="1.7"/><text x="610" y="77">95</text>
    <g stroke="currentColor" stroke-width="1.7"><path d="M150 98 L150 124" marker-end="url(#p14d-a)"/><path d="M380 98 L380 124" marker-end="url(#p14d-a)"/><path d="M610 98 L610 124" marker-end="url(#p14d-a)"/></g>
    <rect x="60" y="132" width="180" height="44" rx="8" fill="none" stroke="currentColor" stroke-dasharray="4 4" stroke-width="1.4"/><text x="150" y="159" fill-opacity="0.75">send nothing</text>
    <rect x="290" y="132" width="180" height="44" rx="8" fill="none" stroke="currentColor" stroke-dasharray="4 4" stroke-width="1.4"/><text x="380" y="159" fill-opacity="0.75">send nothing</text>
    <rect x="520" y="132" width="180" height="44" rx="8" fill="#0fa07f" fill-opacity="0.14" stroke="#0fa07f" stroke-width="1.7"/><text x="610" y="160">send 🍕</text>
  </g>
</svg>
```

## Build It

[`code/sampling_streaming.py`](code/sampling_streaming.py) uses one fixed set of six
logits, so you can see exactly what each setting does. Top-p is the only one with any
logic in it:

```python
def top_p(probs, p):
    order = sorted(range(len(probs)), key=lambda i: probs[i], reverse=True)
    keep, mass = set(), 0.0
    for i in order:                 # best first
        keep.add(i)
        mass += probs[i]
        if mass >= p:               # enough probability collected
            break
    out = [probs[i] if i in keep else 0.0 for i in range(len(probs))]
    total = sum(out)
    return [x / total for x in out]
```

And this is a streaming reader. The inner `while` matters: one chunk can complete
several events. So does skipping lines that carry no data, because servers send comments
such as `: ping` to keep a quiet connection open.

```python
for chunk in chunks:
    buffer += chunk
    while b"\n\n" in buffer:
        frame, buffer = buffer.split(b"\n\n", 1)
        if not frame.startswith(b"data: "):
            continue                       # ": ping" is only a comment
        event = json.loads(frame[len(b"data: "):])
        if "finish_reason" in event:
            finished = event["finish_reason"]
        else:
            received.append(event["token"])
```

If `finished` is still empty when the connection closes, the answer was cut off. This
reader handles the streams in this module. The full SSE format has a few more rules
(several `data:` lines in one event, Windows line endings), so use a library for other
people's servers.

```bash
python3 phases/14-ai-inference/04-sampling-and-streaming/code/sampling_streaming.py
```

**Change one thing.** In section 7, add `"नमस्ते"` to the tokens, one byte at a time.
The naive decoder turns it into 18 black diamonds. The incremental one gets all of it
right.

Then ask the real model for something less repetitive:

```bash
python3 phases/14-ai-inference/08-model-formats-and-running-locally/code/real_model.py \
  generate "Once upon a time" -n 14 --temperature 0.8 --seed 1
```

```console
Once upon a time, during the great depression, there lived a man named Mr. and
prompt 4 tokens, first token after 9.5 s; 13 more in 33.8 s; 17 token-passes through the model
```

## Use It

| You want | Start with |
|---|---|
| Extraction, classification | temperature 0 |
| Chat | temperature 0.7 or top-p 0.9, not both |
| It keeps repeating itself | a small frequency penalty, 0.2 to 0.5 |
| Valid JSON every time | structured output (Lesson 11), not low temperature |

Check that your model still accepts these. Several recent hosted models have removed
them: Anthropic's documentation, for example, says its newest Claude models return a 400
error when you send `temperature`, `top_p` or `top_k`. There you steer with instructions
instead.

On the server side of a stream:

- **Flush after every event**, and turn off proxy buffering (`X-Accel-Buffering: no` for
  nginx). Otherwise the proxy collects the whole answer and delivers it at once.
- **Send a comment line** such as `: ping` during long silences, so idle timeouts do not
  close the connection.
- **End with a final event** that says why it stopped and how many tokens were used. If
  it never arrives, the stream was cut, and the client must not treat the text as
  complete.

## Ship It

[`outputs/checklist-sampling-streaming.md`](../outputs/checklist-sampling-streaming.md)
has starting values by task and the streaming failures to test before launch.

## Key takeaways

- **Always taking the best token can loop.** A real model wrote the same sentence over
  and over.
- **Temperature changes the odds, never the order.** Top-p removes the tail, and adapts
  to how sure the model is.
- **A 1% tail is hit in 87% of 200-token answers.** Small risks per token are large
  risks per answer.
- **Temperature 0 is not a guarantee of identical output** on a shared server, because
  batching changes the arithmetic.
- **Read frames, not chunks.** Buffer to the blank line, and end every stream with a
  finish reason.
- **A token may be part of a character.** Use an incremental decoder, or non-English
  users get broken text.
