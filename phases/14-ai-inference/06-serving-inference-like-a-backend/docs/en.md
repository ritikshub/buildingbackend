# Serving Inference Like a Backend

> The model is one component. Slots, queues, budgets, and bills are the product.

## The Problem

Lessons 01–05 built and priced the engine: a loop that generates one
token per step, attention over a growing cache, weights streamed from
memory. None of that is a service yet. A service has *many* users, arriving
at inconvenient moments, some of them greedy, all of them impatient, and
an engine with a fixed number of decode slots (Lesson 03) and a fixed
memory budget (Lessons 03 and 05).

Without a policy layer in front of the engine, the failure modes write
themselves: one user submits a thousand requests and starves everyone
else; requests queue past any reasonable wait and then bill for work
nobody is waiting for; a client disconnects but generation runs on,
burning tokens; nobody can say what a request cost. The component that
prevents all of this, sitting between your users and the engine, is
the **inference gateway**, and it is reassuringly ordinary backend
engineering: admission control, a bounded queue, per-user rate limits, a
per-request budget, streaming responses, and metrics. This lesson builds
one as a deterministic simulation (plus a live HTTP mode), with every
request accounted for.

## The Concept

### The whole gateway in one picture

Think of a bouncer at a small club, with a door policy you can write on
an index card:

- The club (GPU) has a fixed number of **slots**: sequences it can
  decode at once (Lesson 03's `max_batch`). No slot, no service yet.
- You join a **queue**, but only for so long: after a **wait deadline**,
  you are turned away with an apology (and, in our policy, a refund of
  the tokens we charged you). Nobody queues forever.
- Everyone carries an **allowance bucket** that refills steadily. Each
  request spends tokens from *your* bucket, prompt plus expected
  output. Empty bucket? Instant **429 rate-limited**, no queue at all.
- Every answer has a **maximum length** (`max_tokens`). Even if the
  model wants to talk for 10,000 tokens, the budget stops it.
- Answers **stream** (Lesson 04) and every token is metered, in and out
  separately, because they cost differently, see the bill below.

That is the entire design. The rest of this lesson is what those five
rules do to latency, fairness, and money when real traffic hits them.

### Admission control: pay first, queue second

Two different rejections happen at the door, and confusing them causes
real incidents:

- **Rate-limited (429)**: your bucket cannot cover this request *now*.
  Fast, cheap, retryable. The hot user in the simulation hits exactly
  this: user A sends request after request (52 + 68 + 75 tokens charged
  against a 200-token bucket), and request 5, an 80-token prompt asking
  for 30 more, is refused at the door while other users sail through.
- **Dropped (wait deadline)**: you paid, you queued, and no slot freed
  within the deadline. Slower failure, but it is a *policy choice*:
  better to shed load explicitly at a known wait than to let the queue
  grow unboundedly and have every request time out at the default
  client timeout instead (Phase 9's load shedding, verbatim).

Charging the full estimated cost (prompt + requested output) upfront is
the conservative choice: worst case is fully reserved, no request can
overrun the bucket mid-flight. The price is inaccuracy, a request that
stops early overpaid, which is why real systems either refund the
unused estimate (our simulation refunds on deadline-drop) or meter as
they go and cut off at zero. Pick one and write it down; billing
surprises live in the gap between the two.

### Time-to-first-token is a budget with three line items

Users experience **TTFT** (time to first token), and it decomposes:

```text
TTFT = queue wait + prefill time + first decode step
```

In the simulation's runs, completed requests waited a mean of 9.9 ticks
for a slot and up to 20 (p95), pure queueing, before any model work,
while slot utilization sat at 93%. That is Phase 9's central trade in
inference dress: running the engine hot maximizes throughput and
minimizes cost per token, and every point of utilization is paid for in
wait. The per-token time after the first (**TPOT**, time per output
token) is Lesson 03's decode regime and mostly stops caring about the
gateway once admitted.

Senior habit worth forming: never accept a latency complaint about
"the model" until TTFT is split into its three line items. A p95 TTFT
regression is as often "the queue" or "one huge prompt's prefill" as it
is the model.

### Fairness: per-user buckets, per-user slots

A single global queue is a fairness disaster waiting for its first
scripted user. The simulation's per-user buckets give the first layer:
A's burst is refused while B, C, and D (arriving later) still complete.
Production gateways add a second layer, per-user (or per-key/per-tenant)
**concurrency caps**, because bucket tokens measure *cost*, while slots
measure *occupancy*: a user with many small requests can still occupy
every slot. Which resource you ration is a product decision with abuse
cases attached; ration the one that is actually scarce (usually slots,
i.e. KV-cache memory tokens-in-flight from Lesson 03). Priority
classes (paid tenants jump the queue) pull the same lever with a price
tag: they improve p95 TTFT for those who pay by worsening it for those
who don't, so they need aging, low-priority requests must eventually
be admitted or deadline-dropped by policy, never starved silently.
Split the drop counters by class or starvation is invisible.

Note request 9 in the run: user B returns at tick 30 asking for 30
output tokens, gets truncated at the 25-token cap, and the outcome is
recorded honestly as `completed (truncated: length)`, the client asked
for more than policy allows, got the maximum, and a `finish_reason` says
so. Silent truncation without that signal is how "the API cut off my
answer" bugs are born.

### Cancellation and backpressure: disconnects are normal

Clients disconnect mid-stream constantly: closed tabs, mobile tunnels,
timeouts. Each disconnect orphans a running generation that would
otherwise keep decoding (and billing) into the void. The gateway must
propagate cancellation to the engine, freeing the slot and its KV cache
immediately. Symmetrically, a slow reader cannot be allowed to buffer
unboundedly: generation outruns consumption, memory grows, and Phase 9's
backpressure patterns (bounded buffers, shed or disconnect slow
consumers) apply with "tokens" substituted for "messages". In the live
mode of this lesson's code the handler streams frame-by-frame with
flushes; a production engine ties the generation loop itself to the
socket's write readiness, the principle is identical, the plumbing is
stricter.

### The bill: input tokens and output tokens are different products

```text
  billed tokens: in=320  out=108   cost=$0.002580 at $3/1M in, $15/1M out
```

Output tokens cost 5× input tokens in this (example, stated) price list,
and that asymmetry is structural, not marketing: a prompt token is
processed in parallel during prefill (cheap per token, Lesson 03),
while an output token is one sequential, bandwidth-bound decode step
reading all weights (Lesson 01). Every generated token is also a token
of KV cache growth. Metering the two directions separately, as the
code's `inference_tokens_total{direction=...}` does, is therefore not
bookkeeping trivia; it is the difference between knowing your unit
economics and averaging them into fiction. The same counters, exported
in Prometheus format (Phase 10), are what alerting and autoscaling
(Lesson 12's control loops) actually consume.

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 340" width="100%" style="max-width:720px" role="img" aria-label="The inference gateway. Requests pass a per-user token bucket, then a bounded FIFO queue with a wait deadline, then fixed decode slots in the engine. Completed, truncated, dropped and rejected requests are counted separately, tokens are metered in and out, and the counters are exported as metrics.">
  <defs>
    <marker id="p14f-ar" markerWidth="9" markerHeight="9" refX="6" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="currentColor"/></marker>
  </defs>
  <text x="380" y="26" text-anchor="middle" font-family="'JetBrains Mono', ui-monospace, monospace" font-size="14" font-weight="700" fill="currentColor">Pay at the door, wait your turn, stream every token</text>
  <g font-family="'JetBrains Mono', ui-monospace, monospace" font-size="13" fill="currentColor">
    <rect x="20" y="70" width="170" height="56" rx="8" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/>
    <text x="105" y="94" text-anchor="middle">requests</text>
    <text x="105" y="113" text-anchor="middle" fill-opacity="0.7">many users, bursts</text>
    <rect x="220" y="70" width="170" height="56" rx="8" fill="#c94a12" fill-opacity="0.12" stroke="#c94a12" stroke-width="1.7"/>
    <text x="305" y="94" text-anchor="middle">token bucket / user</text>
    <text x="305" y="113" text-anchor="middle" fill-opacity="0.7">fail fast: 429</text>
    <rect x="440" y="70" width="170" height="56" rx="8" fill="#0fa07f" fill-opacity="0.12" stroke="#0fa07f" stroke-width="1.7"/>
    <text x="525" y="94" text-anchor="middle">queue + deadline</text>
    <text x="525" y="113" text-anchor="middle" fill-opacity="0.7">drop &amp; refund</text>
    <rect x="640" y="70" width="110" height="56" rx="8" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/>
    <text x="695" y="94" text-anchor="middle">slots</text>
    <text x="695" y="113" text-anchor="middle" fill-opacity="0.7">the engine</text>
    <line x1="194" y1="98" x2="210" y2="98" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14f-ar)"/>
    <line x1="390" y1="98" x2="430" y2="98" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14f-ar)"/>
    <line x1="614" y1="98" x2="636" y2="98" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14f-ar)"/>
    <rect x="120" y="180" width="300" height="60" rx="8" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/>
    <text x="270" y="206" text-anchor="middle">streamed tokens · finish reason</text>
    <text x="270" y="225" text-anchor="middle" fill-opacity="0.7">truncation reported, never silent</text>
    <rect x="470" y="180" width="270" height="60" rx="8" fill="#0fa07f" fill-opacity="0.12" stroke="#0fa07f" stroke-width="1.7"/>
    <text x="605" y="206" text-anchor="middle">metrics + cost counters</text>
    <text x="605" y="225" text-anchor="middle" fill-opacity="0.7">in/out separately, per outcome</text>
    <path d="M695,126 L695,150 L270,150 L270,176" fill="none" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14f-ar)"/>
    <path d="M605,150 L605,176" fill="none" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14f-ar)"/>
    <text x="380" y="292" text-anchor="middle" fill-opacity="0.7">three outcomes, three counters: completed · dropped · rejected</text>
  </g>
</svg>
```

## Build It

[`code/inference_gateway.py`](code/inference_gateway.py) has two modes.
The default is the simulation: ten hand-placed requests (a hot user, a
long-prompt latecomer, an over-long answer) through a bucket, a FIFO
queue, a deadline, two slots, and a length cap. A *tick* in the
simulation is one engine step across all slots, an abstract unit of
time. Real gateways measure the same waits in milliseconds and promise
p95 TTFT in ms; the queueing arithmetic is identical. The bucket is the
whole admission policy in twelve lines:

```python
class Bucket:
    def __init__(self):
        self.balance = float(BUCKET_CAP)   # 200
        self.last_tick = 0

    def charge(self, tick, amount):        # prompt + requested output
        self.refill(tick)                  # +15/tick, capped
        if self.balance >= amount:
            self.balance -= amount
            return True
        return False
```

Run it:

```bash
python3 phases/14-ai-inference/06-serving-inference-like-a-backend/code/inference_gateway.py
```

```console
     0     A    0    0   11   40    12  completed
     9     B   30   33   57   20    25  completed (truncated: length)
     5     A    4    -    -   80     0  rejected (429 rate-limited)
     6     B    6    -    -   25     0  dropped (wait deadline, refunded)

  outcomes: {'rejected': 1, 'completed': 7, 'dropped': 2}
  completed requests waited for a slot: mean 9.9 ticks, p95 20 ticks
  billed tokens: in=320  out=108   cost=$0.002580 at $3/1M in, $15/1M out
  engine ran 58 ticks for 108 output tokens; slot utilization 93%
```

**Try it yourself (2 minutes):** set `MAX_BATCH` to 1 at the top of the
file and rerun. Every request queues alone, waits explode, and
utilization falls. Then set `WAIT_DEADLINE` very large instead and
watch drops turn into completions with long waits. That seesaw, slots
against patience, is the whole lesson in two knobs.

Read the four outcome families in the table: the hot user's third big
request is refused instantly (429, no queueing cost to anyone); two
requests that queued behind long generations exceed the 20-tick deadline
and are dropped *with refund*; one over-long answer completes truncated
at 25 tokens with the reason recorded; everything else streams and
bills. Every request lands in exactly one counter, the property that
makes the metrics trustworthy.

The same bucket, over real HTTP (the engine is canned tokens; the
gateway logic is not):

```bash
python3 phases/14-ai-inference/06-serving-inference-like-a-backend/code/inference_gateway.py --serve &
curl -s -N -X POST http://127.0.0.1:8770/v1/generate \
  -H 'Content-Type: application/json' \
  -d '{"user":"A","prompt":"hello gateway","max_tokens":5}'
curl -s http://127.0.0.1:8770/metrics
```

```console
data: {"token": "Hello", "index": 0}
data: {"token": " from", "index": 1}
...
data: {"finish_reason": "stop", "index": 5}

inference_requests_total{outcome="completed"} 1
inference_requests_total{outcome="rejected"} 0
```

## Use It

| Toy (this lesson) | Production equivalent |
|---|---|
| Per-user `Bucket` with upfront charge | API-gateway rate limiting (Phase 3) keyed per user/API key, charged on estimated tokens; meter-and-cut-off variants meter as generated |
| FIFO queue + 20-tick deadline + refund | Engine scheduler queue with request deadlines; load shedding policies (429 vs 503+dropped) under overload, the *policy choice* is the product |
| 2 decode slots | `max_num_seqs` and KV-cache token budget in vLLM/TensorRT-LLM; slots are really "tokens in flight" |
| `MAX_OUT=25` cap, `finish_reason` | `max_tokens` + `finish_reason: "length"` in every major API |
| SSE frames + flush per token | Streaming chat completions; gateway must also defeat proxy buffering and propagate client disconnects as cancellations |
| Counters + cost lines | Prometheus metrics (Phase 10) feeding dashboards/SLOs: TTFT p95, TPOT, tokens/sec, cost per 1K, and Phase 12 autoscaling on tokens-in-flight |
| Hot user A refused, others served | Per-tenant quotas and concurrency caps in multi-tenant serving (LiteLLM-style routers, cloud gateways) |

What the toy leaves out, deliberately: a real engine's prefill chunking
(Lesson 03), prefix-cache hits that make a "full-price" prompt nearly
free, priority queues for paid tiers, and retries, a client-side
concern (Phase 3's idempotency, Lesson 03 of Phase 3) that interacts
dangerously with generation billing if retries re-charge. The gateway
rules above are the load-bearing core those features hang from.

## Ship It

The artifact is a gateway policy checklist:
[`outputs/checklist-gateway-policy.md`](../outputs/checklist-gateway-policy.md), the five door rules with starting values, the TTFT budget split, and
the outcome counters that must exist before any SLO is promised. Its
starting numbers are this simulation's runs, with the assumptions
attached.

## Key takeaways

- **The gateway is ordinary backend engineering**: per-user token buckets (429 fast-fail), a bounded FIFO queue with a wait deadline (drop + refund), fixed engine slots, per-request length caps, streamed tokens, metered outcomes.
- **Two rejections, two meanings**: rate-limited means "your allowance is empty now"; deadline-dropped means "the system is busy and chose to shed you rather than queue you forever". Both are policy, both must be observable.
- **TTFT = queue wait + prefill + first decode.** In the run, completed requests waited a mean of 9.9 ticks (p95 20) at 93% slot utilization, utilization is bought with queue latency, Phase 9's trade verbatim.
- **Ration the scarce resource**: buckets ration cost, concurrency caps ration slots/KV tokens. A hot user must not be able to spend either one on behalf of everyone else.
- **Input and output tokens are different products** (parallel prefill vs sequential decode), meter and price them separately, export the counters, and let finish reasons tell the truth.
