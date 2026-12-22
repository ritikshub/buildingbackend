# KV Cache and Batching: Prefill and Decode

> Same model, same text, same laptop: 68 seconds without a cache, 11 seconds with one.

## The Problem

We asked a real 135M-parameter model to continue "The capital of France is" by six
tokens, twice. The first run works the way Lesson 02's loop does: for each new token,
push the whole sentence through again. The second keeps what it already computed.

```console
The capital of France is the capital of the country.
prompt 5 tokens, first token after 8.8 s; 5 more in 68.3 s; 45 token-passes through the model
The capital of France is the capital of the country.
prompt 5 tokens, first token after 8.8 s; 5 more in 11.0 s; 10 token-passes through the model
```

The words are identical. The slow run made 45 trips through the model, the fast one 10.
Look at the slow one again: to add the sixth token it re-read "The capital of France is"
for the sixth time, and got the same numbers it got the other five times.

That is the first half of this lesson. The second half is about the 14 GB of weights
that a 7B model reads for every token (Lesson 01). If eight people are waiting, can one
read serve all eight? It can, and that is why AI APIs are affordable at all.

## The Concept

### The KV cache: remember, do not recompute

In attention, each new token compares its **query** with the **keys** of all earlier
tokens and collects their **values** (Lesson 02). The causal mask guarantees that
earlier keys and values never change. So compute each token's K and V once, append them
to a list, and read the list from then on. That list is the **KV cache**.

Here is the work one attention layer does, counted exactly:

```console
== 1 · GENERATING TOKENS, WITH AND WITHOUT A CACHE ==
  work done by ONE attention layer, prompt = 20 tokens
   generated           K/V computed           attention scores
      tokens    no cache      cache        no cache      cache
           1          20         20             210        210       1x / 1x less
          10         245         29           3,165        435       8x / 7x less
          30       1,035         49          19,495      1,225      21x / 16x less
         300      50,850        319       5,459,950     51,040     159x / 107x less
        1000     519,500      1,019     176,866,500    519,690     510x / 340x less
  Row 1 is identical: the first token is pure prefill, and a
  cache cannot help before there is anything in it.
```

Without a cache, a 1,000-token answer computes half a million key-value pairs. With it,
1,019. And the longer the answer, the wider the gap. The saving comes in two parts:
fewer keys and values, *and* fewer attention scores, because only the newest token needs
its row of scores.

Look at the 1,019 as well. The prompt was 20 tokens and the answer 1,000, so why not
1,020? Because the last token is never fed back in. Nobody asks what comes after it.

### Two phases: prefill and decode

The cache splits every request into two jobs that behave differently:

| | Prefill | Decode |
|---|---|---|
| Works on | the prompt, all of it known | one new token at a time |
| Can run in parallel | yes, all prompt tokens at once | no, each needs the last |
| Limited by | arithmetic | reading weights from memory |
| User feels it as | the wait before the first word | how fast words appear |
| Measured as | **TTFT**, time to first token | **TPOT**, time per output token |

So "the model is slow" is two different complaints. A long pause and then a fast stream
means prefill or a queue. An instant start and a crawl means decode. They have different
fixes.

(Our Python script feeds the prompt one token at a time, so its prefill is not faster
per token. A GPU engine does the whole prompt in a few large matrix multiplies.)

### The price: the cache lives in the same memory as the weights

Every token in the conversation leaves behind a key and a value in every layer:

```text
bytes per token = layers x 2 x KV heads x numbers per head x bytes per number

Mistral-7B:       32  x 2 x    8     x       128        x   2   = 131,072 = 128 KiB
```

One token of text is about 4 bytes. In the cache it takes 128 KiB, some thirty thousand
times more. Now compare models:

```console
== 2 · THE PRICE: BYTES PER TOKEN OF CONTEXT ==
  model                        layers KV heads  per token   8k chat   32 x 8k
  7B, every head its own K/V       32       32    512 KiB  3.91 GiB 125.0 GiB
  Mistral-7B-v0.3                  32        8    128 KiB  0.98 GiB  31.2 GiB
  Qwen2.5-7B                       28        4     56 KiB  0.43 GiB  13.7 GiB
  SmolLM2-135M                     30        3     22 KiB  0.17 GiB   5.5 GiB
  The three 7B models are 9x apart. The KV head count in config.json
  decides how many users fit, and no model name mentions it.
```

Three models of the same size, and the middle column is what separates them. In the
original design every attention head keeps its own keys and values. **Grouped-query
attention** (GQA) lets several query heads share one set. Mistral has 32 query heads
sharing 8 sets, Qwen2.5 has 28 sharing 4. The effect is on your hardware bill: 32 chats
of 8,000 tokens need 125 GiB in the old design and 13.7 GiB in Qwen's.

So before you promise a number of users, open `config.json`, find `num_key_value_heads`,
and do this sum:

```text
users at once = (GPU memory - weights - some headroom) / (tokens per chat x bytes per token)

80 GB card, Mistral-7B in fp16 (14.5 GB), 5 GB headroom, 8,000-token chats:
(80 - 14.5 - 5) GB / (8,000 x 131,072 B) = 60.5 GB / 1.05 GB = 57 users
```

When the cache fills up, an engine has to do something: make new requests wait, or evict
a running one and rebuild its cache later. Both show up as latency spikes under load.

### Batching: one read, a token for everybody

Reading 14 GB of weights to produce one token for one person is wasteful. If eight
people are waiting, read the weights once and advance all eight:

```console
== 3 · BATCHING: ONE WEIGHT READ, ONE TOKEN FOR EVERYBODY ==
  7B in fp16 at 100 GB/s, 50 tokens per user
   users  steps  weights read    time   per user   all users
       1     50        700 GB   7.0 s    7.1/s        7/s
       8     50        700 GB   7.0 s    7.1/s       57/s
      32     50        700 GB   7.0 s    7.1/s      229/s
  Each user still sees 7 tokens/second. The machine produces 32
  times more. This counts weight reads only: arithmetic and KV
  reads grow with the batch and end the free lunch eventually.
```

Read the two right-hand columns. Nobody's stream got faster. The machine as a whole got
32 times more done, so each token costs a fraction of what it did. It is a bus instead
of a taxi: your trip is no quicker, but the fare is.

The limit is real, though. Each extra user adds arithmetic, and adds a cache that must
be read too. At some batch size those take over and everyone's stream slows down.

### Continuous batching: do not wait for the slowest passenger

The simple way to batch is to take whoever is waiting, up to three, run them until all
have finished, then take the next group. But answers have different lengths. If one
needs 8 tokens and another 30, the short one's seat stays empty for 22 steps while
people queue outside.

**Continuous batching** changes the group after every single token. The moment one
request finishes, the next one takes its slot. Same six requests, both ways:

```console
== 4 · SIX REQUESTS, THREE SLOTS, TWO SCHEDULERS ==
  static       60 ticks, slots 53% busy, mean wait 20.5 ticks
  continuous   37 ticks, slots 86% busy, mean wait 5.3 ticks
    req  arrives  tokens  static wait  continuous wait
      0        0      12            0                0
      1        0      30            0                0
      2        1       8           29                0
      3        2      20           28                7
      4        5      15           25                7
      5        9      10           41               18
```

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 350" width="100%" style="max-width:720px" role="img" aria-label="Two timelines of three slots. Static batching takes 60 ticks and leaves long gaps after short requests finish. Continuous batching fills each gap with the next request at once and finishes in 37 ticks.">
  <g font-family="'JetBrains Mono', ui-monospace, monospace" font-size="13" fill="currentColor">
    <text x="380" y="22" text-anchor="middle" font-size="14" font-weight="700">Same six requests, same three slots</text>
    <text x="60" y="50" font-weight="700">static: 60 ticks</text>
    <rect x="60" y="60" width="130" height="26" rx="4" fill="#0fa07f" fill-opacity="0.18" stroke="#0fa07f" stroke-width="1.5"/><text x="125" y="78" text-anchor="middle">0</text>
    <rect x="60" y="92" width="328" height="26" rx="4" fill="#0fa07f" fill-opacity="0.18" stroke="#0fa07f" stroke-width="1.5"/><text x="224" y="110" text-anchor="middle">1</text>
    <rect x="390" y="60" width="86" height="26" rx="4" fill="#0fa07f" fill-opacity="0.18" stroke="#0fa07f" stroke-width="1.5"/><text x="433" y="78" text-anchor="middle">2</text>
    <rect x="390" y="92" width="218" height="26" rx="4" fill="#0fa07f" fill-opacity="0.18" stroke="#0fa07f" stroke-width="1.5"/><text x="499" y="110" text-anchor="middle">3</text>
    <rect x="390" y="124" width="163" height="26" rx="4" fill="#0fa07f" fill-opacity="0.18" stroke="#0fa07f" stroke-width="1.5"/><text x="472" y="142" text-anchor="middle">4</text>
    <rect x="610" y="60" width="108" height="26" rx="4" fill="#0fa07f" fill-opacity="0.18" stroke="#0fa07f" stroke-width="1.5"/><text x="664" y="78" text-anchor="middle">5</text>
    <text x="50" y="78" text-anchor="end" fill-opacity="0.75">1</text><path d="M60 88 L720 88" stroke="currentColor" stroke-opacity="0.3" stroke-width="1"/>
    <text x="50" y="110" text-anchor="end" fill-opacity="0.75">2</text><path d="M60 120 L720 120" stroke="currentColor" stroke-opacity="0.3" stroke-width="1"/>
    <text x="50" y="142" text-anchor="end" fill-opacity="0.75">3</text><path d="M60 152 L720 152" stroke="currentColor" stroke-opacity="0.3" stroke-width="1"/>
    <text x="60" y="195" font-weight="700">continuous: 37 ticks</text>
    <rect x="60" y="205" width="130" height="26" rx="4" fill="#0fa07f" fill-opacity="0.18" stroke="#0fa07f" stroke-width="1.5"/><text x="125" y="223" text-anchor="middle">0</text>
    <rect x="60" y="237" width="328" height="26" rx="4" fill="#0fa07f" fill-opacity="0.18" stroke="#0fa07f" stroke-width="1.5"/><text x="224" y="255" text-anchor="middle">1</text>
    <rect x="71" y="269" width="86" height="26" rx="4" fill="#0fa07f" fill-opacity="0.18" stroke="#0fa07f" stroke-width="1.5"/><text x="114" y="287" text-anchor="middle">2</text>
    <rect x="159" y="269" width="218" height="26" rx="4" fill="#0fa07f" fill-opacity="0.18" stroke="#0fa07f" stroke-width="1.5"/><text x="268" y="287" text-anchor="middle">3</text>
    <rect x="192" y="205" width="163" height="26" rx="4" fill="#0fa07f" fill-opacity="0.18" stroke="#0fa07f" stroke-width="1.5"/><text x="274" y="223" text-anchor="middle">4</text>
    <rect x="357" y="205" width="108" height="26" rx="4" fill="#0fa07f" fill-opacity="0.18" stroke="#0fa07f" stroke-width="1.5"/><text x="411" y="223" text-anchor="middle">5</text>
    <text x="50" y="223" text-anchor="end" fill-opacity="0.75">1</text><path d="M60 233 L467 233" stroke="currentColor" stroke-opacity="0.3" stroke-width="1"/>
    <text x="50" y="255" text-anchor="end" fill-opacity="0.75">2</text><path d="M60 265 L467 265" stroke="currentColor" stroke-opacity="0.3" stroke-width="1"/>
    <text x="50" y="287" text-anchor="end" fill-opacity="0.75">3</text><path d="M60 297 L467 297" stroke="currentColor" stroke-opacity="0.3" stroke-width="1"/>
    <text x="380" y="330" text-anchor="middle" fill-opacity="0.75">each row is a slot, each box a request; empty space is paid for and unused</text>
  </g>
</svg>
```

23 fewer steps and a quarter of the waiting, with no change to the model and no new
hardware. Request 2 shows it best. It only wants 8 tokens. Under static batching it
waits 29 steps for a seat; under continuous batching it starts immediately.

### Shared prompts: the cheapest token is one already cached

If a thousand users all start with the same 2,000-token system prompt, their first 2,000
cache entries are identical. **Prefix caching** stores them once and starts everyone
from there. It is also why providers charge much less for cached input.

It only works from the start of the prompt, and only up to the first difference. This
prompt can never be shared:

```text
Current time: 14:02:31. You are a helpful assistant for Palm Street Cafe. <2,000 more tokens>
```

The clock changes every second, so everything after it is new. Move it to the end and
nearly the whole prompt is reusable. That is a one-line change to a prompt template that
can remove most of the prefill cost.

## Build It

[`code/kv_cache_batching.py`](code/kv_cache_batching.py) counts the work rather than
running a model, so every number is exact. The whole cache is the difference between
starting from `have` and starting from zero:

```python
for _ in range(new_tokens):
    start = have if cached else 0          # naive starts from zero
    for position in range(start, length):
        kv += 1                            # compute this K and V
        scores += position + 1             # look at itself + everything before
    have = length
    length += 1                            # the picked token joins
```

The scheduler is just as short, and the two policies differ by one condition:

```python
if continuous or not active:               # static waits for an empty bus
    while waiting and len(active) < MAX_BATCH and waiting[0][1] <= tick:
        ...                                # admit the next request
```

```bash
python3 phases/14-ai-inference/03-kv-cache-and-batching/code/kv_cache_batching.py
```

**Change one thing.** Give all six requests in `ARRIVALS` the same output length, 15.
Static batching improves from 53% busy to 67%, because nobody is waiting for a slow
neighbour any more. Uneven answers were a large part of its problem. Continuous batching
still wins (31 ticks against 45), because it also does not make late arrivals wait for a
whole batch.

To repeat the opening measurement with the real model (the slow one takes over a
minute):

```bash
S=phases/14-ai-inference/08-model-formats-and-running-locally/code/real_model.py
python3 $S generate "The capital of France is" -n 6
python3 $S generate "The capital of France is" -n 6 --no-cache
```

## Use It

| In the toy | In production |
|---|---|
| A Python list of keys and values | Fixed-size blocks handed out like memory pages (**PagedAttention**, in vLLM), so chats of any length fit without gaps |
| `MAX_BATCH = 3` | `--max-num-seqs`, plus a limit on total cached tokens |
| Requests join after any step | The same, with long prompts processed in chunks so they do not freeze everyone else's stream |
| Not shown | Prefix caching: on by default in some engines, a flag in others. Check yours |
| Not shown | Separate machines for prefill and decode at large scale, since they want different hardware |

Watch four numbers on a real engine: TTFT, time per output token, how full the KV cache
is, and how many requests are waiting. A full cache with a growing queue means you are
out of memory, not out of compute, and a faster chip will not help.

## Ship It

[`outputs/checklist-kv-capacity.md`](../outputs/checklist-kv-capacity.md) turns this
into a sizing sheet: bytes per token, users per card, and what to check before blaming
the model for latency.

## Key takeaways

- **The KV cache stores each token's key and value once.** Same output, 68 s down to 11
  s on a real model, and the gap grows with length.
- **Prefill and decode are different problems.** A slow first word and slow words after
  it have different causes.
- **The cache is paid for in GPU memory.** Check `num_key_value_heads`: models of the
  same size differ by 9x.
- **Batching does not speed up your stream.** It makes one read of the weights serve
  everyone.
- **Continuous batching refills a slot the moment it frees.** 60 steps became 37 for the
  same work.
- **Put the changing parts of a prompt last**, so the rest can be shared.
