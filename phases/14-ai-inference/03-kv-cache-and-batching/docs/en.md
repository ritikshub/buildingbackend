# KV Cache and Batching: Prefill and Decode

> Compute each token's K once, cache it forever, then make one read of the weights serve every user at once.

## The Problem

Lesson 02 ended with an embarrassment: generating token *N* re-ran the
forward pass over tokens 1..N−1, whose embeddings, queries, keys, and
values are *identical* to what they were in the previous step. The only
genuinely new computation per step is the new token's. Everything else is
recomputation, quadratic waste hiding in plain sight.

Production engines remove that waste twice over. First, they **cache**
each token's key and value vectors the moment they are computed, so
decode steps only compute the newest token. Second, they **batch**:
many users' decode steps are fused into one engine step, so the
14 GB weight read from Lesson 01's bill serves a token for *every*
sequence in the batch, not just one. This lesson counts both savings
exactly, prices the cache in bytes, and simulates the scheduler that
keeps slots full.

## The Concept

### Prefill and decode are different regimes

Inference splits into two phases with opposite bottlenecks:

- **Prefill** processes the prompt tokens. They are all known upfront,
  so they can be computed in parallel, one big matrix operation over
  the whole prompt. Compute-bound, fast per token, and it produces the
  first output token plus every K/V vector for the prompt.
- **Decode** generates one token at a time, sequentially, because each
  token depends on the last. One token per step means the hardware
  mostly streams weights from memory (Lesson 01's bill). Bandwidth-bound,
  slow per token.

Time-to-first-token (**TTFT**) is dominated by prefill (and queueing);
tokens-per-second after that is decode's story. Any serious inference
latency discussion starts by asking which regime hurts.

### The KV cache trades memory for recomputation

In attention, token *i*'s output depends on keys/values of *all* tokens
up to *i*, but once computed, the K/V of token *j* never change as
generation proceeds; only new tokens get new K/V. So an engine stores
them: the **KV cache**, per layer, per token, two vectors (K and V).
If you have met **memoization** in CS1 (remember a function's result
instead of recomputing it), the KV cache is that exact idea at
datacenter scale: never compute the same token's K/V twice. The only
new ingredient is the price, measured in gigabytes below.

```text
  prompt=20 tokens, generated=30 tokens
  naive : K/V vectors computed = 1035   attention reads = 1035
  cached: K/V vectors computed = 50   attention reads = 1065
  caching cut K/V computation by 20.7x here
```

At toy scale: 20.7× fewer K/V computations. The attention *reads* are
essentially unchanged (each step still attends over the whole cached
context), the cache deletes recomputation, not attention. In exchange
it costs memory, and the bill is linear in everything:

```text
KV bytes = layers × 2 (K and V) × tokens × d_model × bytes-per-value
```

For a 32-layer, d=4096 model in fp16 that is ~0.5 MiB **per token**: 
62.5 GiB for a single 128k-token context, 125 GiB for 32 concurrent 8k
conversations, on top of the 14 GB of weights. On real hardware the KV
cache, not the weights, is usually what caps concurrent users. Capacity
planning for inference means budgeting tokens-in-flight × per-token KV
bytes the way Phase 12 budgets database connections.

Two refinements worth naming now: **prefix caching** (identical prompt
prefixes, a system prompt, a shared document, reuse one cached K/V
rather than recomputing per user) and **PagedAttention**-style block
allocation (vLLM tracks KV in fixed-size blocks, so variable-length
contexts don't fragment GPU memory the way malloc would). Both are
memory management, Phase 4 style, applied to vectors.

And when the cache budget *runs out* mid-generation, the engine must do
something observable, never silent: reject new requests, **preempt** a
running sequence (discard its KV cache and recompute it later, correct
but expensive), or truncate the oldest context. Each trades latency,
cost, and quality differently, and each needs a metric (Lesson 06's
outcome counters include this family).

### Batching amortizes the weight read

Decode is bandwidth-bound: each step costs one read of all weights.
If eight users wait, serving them one at a time reads the weights eight
times per round of tokens. Fused into one batch, the same read produces
one token for each of the eight. The code's arithmetic, at Lesson 01's
assumed 100 GB/s:

```text
  one request at a time        engine steps= 400  weights read=  5,600 GB  min time =  56.0 s
  8 requests batched together  engine steps=  50  weights read=    700 GB  min time =   7.0 s
```

Same 400 tokens, 8× less weight traffic. Batching does not speed up any
individual token's arithmetic, it makes the *memory* cost per token
fall with batch size, until compute or cache memory becomes the binding
constraint instead. This is Phase 4's buffer pool and Phase 9's queueing
theory wearing new clothes: utilization up, per-unit cost down, latency
per request traded against total throughput. Which side of that trade
you want is a product decision with an SLO attached (Lesson 06).

### Continuous batching: slots that free mid-stream

The naive batch waits for its slowest member: a request that finishes in
5 tokens idles its slot until the 50-token member finishes. **Continuous
batching** (iteration-level scheduling) fixes the shape: the engine runs
step by step, and the moment a sequence finishes or a new request
arrives, the batch composition changes, slots are admitted and released
per step, not per batch. (Picture a quiet reading room with fixed
seats: readers swap out the moment they finish, newcomers take free
chairs immediately. Continuous batching is that room, with tokens as
the reading.) The simulator in this lesson runs exactly that
discipline (max 3 concurrent sequences, FIFO admission):

```text
   req  arrival  admitted  finished  wait
     2        1         1         8     0
     0        0         0        11     0
     4        5        12        26     7
     3        2         9        28     7
     1        0         0        29     0
     5        9        27        36    18
  engine steps: 37; slot utilization: 86% of 3 slots; mean admission wait 5.3 ticks
```

Read the waits: request 5 arrived at tick 9 and waited 18 ticks for a
slot, that wait is queueing delay (Phase 9's Little's Law again), and
it is part of TTFT. Engines also interleave prefill chunks of new
arrivals with ongoing decode so one long prompt cannot stall everyone's
next token, the scheduling gets genuinely intricate from here, but the
primitives are the ones in the table: slots, arrivals, per-step
admission.

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 320" width="100%" style="max-width:720px" role="img" aria-label="Prefill and decode. Prefill computes keys and values for all prompt tokens in parallel and stores them in the KV cache. Each decode step computes keys and values for only the newest token, attends over the whole cache, and appends the new vectors. With continuous batching several sequences decode in the same engine step, and finished slots admit new requests.">
  <defs>
    <marker id="p14c-ar" markerWidth="9" markerHeight="9" refX="6" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="currentColor"/></marker>
  </defs>
  <text x="380" y="26" text-anchor="middle" font-family="'JetBrains Mono', ui-monospace, monospace" font-size="14" font-weight="700" fill="currentColor">Prefill fills the cache once; decode extends it one token per step</text>
  <g font-family="'JetBrains Mono', ui-monospace, monospace" font-size="13" fill="currentColor">
    <rect x="30" y="60" width="220" height="56" rx="8" fill="#c94a12" fill-opacity="0.12" stroke="#c94a12" stroke-width="1.7"/>
    <text x="140" y="84" text-anchor="middle">prefill (parallel)</text>
    <text x="140" y="103" text-anchor="middle" fill-opacity="0.7">all prompt tokens at once</text>
    <rect x="300" y="60" width="200" height="56" rx="8" fill="#0fa07f" fill-opacity="0.12" stroke="#0fa07f" stroke-width="1.7"/>
    <text x="400" y="84" text-anchor="middle">KV cache</text>
    <text x="400" y="103" text-anchor="middle" fill-opacity="0.7">per token, per layer</text>
    <rect x="550" y="60" width="190" height="56" rx="8" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/>
    <text x="645" y="84" text-anchor="middle">decode step</text>
    <text x="645" y="103" text-anchor="middle" fill-opacity="0.7">1 token · attend all</text>
    <line x1="254" y1="88" x2="290" y2="88" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14c-ar)"/>
    <line x1="504" y1="88" x2="540" y2="88" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14c-ar)"/>
    <path d="M645,116 L645,150 L400,150 L400,122" fill="none" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14c-ar)"/>
    <text x="562" y="170" text-anchor="middle" fill-opacity="0.7">append new K,V</text>
    <rect x="60" y="150" width="300" height="60" rx="8" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/>
    <text x="210" y="176" text-anchor="middle">batch slots: seq A · seq B · seq C</text>
    <text x="210" y="196" text-anchor="middle" fill-opacity="0.7">one engine step = 1 token for each</text>
    <text x="380" y="262" text-anchor="middle" fill-opacity="0.7">finished slot -> admit next arrival (continuous batching)</text>
  </g>
</svg>
```

## Build It

[`code/kv_cache_batching.py`](code/kv_cache_batching.py) has no model at
all, deliberately. Sections 1–2 count operations and bytes for a fake
K/V function (`kv_for(token, pos)`), which isolates the lesson's claims
from any particular weights: recomputation vs caching is arithmetic,
not modeling. Section 3 is Lesson 01's bandwidth bill with a batch
dimension. Section 4 is a 25-line scheduler: FIFO waiting room, slot
cap, one token per active sequence per tick, admission on arrival.

The cached decode loop, the whole trick, is this:

```python
for p, t in enumerate(prompt):          # prefill: compute + store all
    cache_kv.append(kv_for(t, p))
for step in range(new_tokens):          # decode: compute + store ONE
    t = cache_tok[-1] + 1
    cache_kv.append(kv_for(t, len(cache_tok)))
    cached_attn_reads += len(cache_kv)  # attend over everything cached
```

Run it:

```bash
python3 phases/14-ai-inference/03-kv-cache-and-batching/code/kv_cache_batching.py
```

```console
== 1 · DECODE: RECOMPUTE EVERYTHING vs CACHE K/V ONCE ==
  prompt=20 tokens, generated=30 tokens
  naive : K/V vectors computed = 1035   attention reads = 1035
  cached: K/V vectors computed = 50   attention reads = 1065

== 2 · THE CACHE IS MEMORY: BYTES = LAYERS x 2(K,V) x TOKENS x d x BYTES ==
    128,000 tokens in context ->   62.50 GiB of KV cache  (one sequence)
  32 concurrent sequences at 8k context: 125.0 GiB

== 4 · CONTINUOUS BATCHING: SLOTS, ARRIVALS, WAIT TIMES ==
  engine steps: 37; slot utilization: 86% of 3 slots; mean admission wait 5.3 ticks
```

Notice what did *not* change between naive and cached: attention reads.
The cache is not an approximation, it returns identical K/V values,
because it stores the very vectors naive recomputes. (Floating-point
non-determinism in parallel reductions can make results differ in the
last bits at production scale; the algorithm is exact. The cached run's
1,065 reads vs naive 1,035 differ only by counting convention, cached
decode also attends to the just-appended token; the comparison that
matters is computation: 50 vs 1,035.)

## Use It

| Toy (this lesson) | Production equivalent |
|---|---|
| `kv_for` recomputed per step | Naive re-encoding, what a careless loop over Lesson 02's `forward()` does |
| `cache_kv` list, append per token | The KV cache in vLLM / TensorRT-LLM / llama.cpp, often paged in blocks (PagedAttention) |
| Prefill loop over the prompt | Engine prefill: parallel, compute-bound; chunked prefill interleaves it with other users' decode |
| 8 requests sharing one weight read | Continuous batching in the serving engine; scheduler admits/frees per step |
| Slot scheduler with waits | The engine's scheduler plus your gateway's admission control (Lesson 06), queueing delay lands directly in TTFT |
| Per-token KV byte formula | Capacity math: max concurrent tokens = (GPU memory − weights) / KV bytes per token |

One production subtlety the toy abstracts away: prefill and decode want
different things from the hardware (parallel compute vs sequential
bandwidth), and a long prefill can stall decode for everyone. Engines
therefore chunk prefills and even split prefill/decode onto different
GPUs (disaggregated serving). The primitives stay the ones counted here:
cache bytes, weight reads, slots, and waits.

## Ship It

The artifact is a capacity checklist:
[`outputs/checklist-kv-capacity.md`](../outputs/checklist-kv-capacity.md), the KV-byte formula with worked numbers, the batching amortization
table, and the slot/queue questions to ask before blaming the model for
latency. Every number in it is a number this lesson's code printed.

## Key takeaways

- **Prefill is parallel and compute-bound; decode is sequential and bandwidth-bound.** TTFT comes from the first, tokens-per-second from the second.
- **The KV cache stores each token's K/V once** (per layer), cutting K/V computation from O(n²) total to O(n), at a memory cost of layers × 2 × tokens × d_model × bytes-per-value. It changes no probabilities.
- **Cache memory, not weights, usually caps concurrency**: 32 layers × d=4096 × fp16 ≈ 0.5 MiB per token, before batching multiplies it by every live sequence.
- **Batching amortizes the weight read**: B sequences per step means B tokens per full read of the weights, throughput up, per-request latency traded against it (Phase 9's bargain, again).
- **Continuous batching** admits/frees slots per step as sequences finish and arrive; the wait for a slot is queueing delay and belongs in your TTFT budget.
