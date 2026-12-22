# Serving Inference Like a Backend

> The model is one box in the diagram. Who gets in, who waits, who pays, and what happens when they leave is the rest of it.

## The Problem

You have an engine that can run two answers at once. Ten requests arrive close together.
User A sends four of them. User B closes the tab halfway through an answer. Somebody has
to decide what happens to each one.

If nobody decides, this happens by default: A's requests fill the engine and everyone
else waits; people wait so long that they give up and retry, which adds more load; the
engine keeps writing B's answer for nobody; and at the end of the month no one can say
who spent the money.

The piece that decides is the **inference gateway**. It is ordinary backend work, made
from parts you have already built: a token bucket (Phase 3, Lesson 9), a queue with a
deadline (Phase 9, Lesson 11), and counters (Phase 10, Lesson 5). What is new is that
every request has a different, unknown size.

## The Concept

### Four ways a request can end

Here are the ten requests, replayed by this lesson's simulator. A **tick** is one step
of the engine, which gives each running request one token:

```console
== 1 · TEN REQUESTS, FOUR WAYS TO END ==
  req user arrives   in  out  queue  prefill  1st  = TTFT  outcome
    0    A       0   40   12      0        1    1       2  completed (finish_reason: stop)
    1    A       0   50   18      0        2    1       3  completed (finish_reason: stop)
    2    B       1   30   10     12        1    1      14  completed (finish_reason: stop)
    3    A       2   60   15     18        2    1      21  completed (finish_reason: stop)
    4    C       3   20    0      -        -    -       -  dropped (deadline, refunded)
    5    A       4   80    0      -        -    -       -  rejected (429 at the door)
    6    B       6   25    3     18        1    1      20  cancelled (client left, slot freed)
    7    C       8   30    0      -        -    -       -  dropped (deadline, refunded)
    8    D      10  100   20     19        3    1      23  completed (finish_reason: stop)
    9    B      30   20   25      7        1    1       9  completed (finish_reason: length)
```

Every request ends in exactly one of four ways, and each has its own counter:

| Outcome | What happened | Tell the client |
|---|---|---|
| **completed** | Got an answer, whole or cut at the limit | 200, with a finish reason |
| **rejected** | This user has used up their allowance | **429**, try again in N seconds |
| **dropped** | The system is busy and the wait got too long | **503**, not your fault |
| **cancelled** | The client left | nothing, there is nobody there |

Keep 429 and 503 apart. The first means "you, slow down". The second means "we are
full". If you return the same code for both, your clients cannot react properly and you
cannot tell a greedy user from an undersized cluster.

Look at request 9 too. Its answer needed 30 tokens and the limit is 25, so it stopped
early with `finish_reason: length`. Always send that. Without it, users report "the AI
stops in the middle of a sentence" and you go looking for a bug.

### Charge at the door, for the worst case

A normal rate limit counts requests. That does not work here, because one request may
cost 50 tokens and another 50,000. So each user gets a bucket of **tokens** that refills
over time, and a request must afford its prompt plus the *longest* answer it might get:

```console
== 2 · USER A'S BUCKET, TICK BY TICK ==
  tick  0  request 0: has 200, needs 40 + 25 = 65 -> admitted, 135 left
  tick  0  request 1: has 135, needs 50 + 25 = 75 -> admitted, 60 left
  tick  2  request 3: has 90, needs 60 + 25 = 85 -> admitted, 5 left
  tick  4  request 5: has 35, needs 80 + 25 = 105 -> 429
  tick 12  request 0 completed: 12 of 25 used, 13 given back
  tick 19  request 1 completed: 18 of 25 used, 7 given back
  tick 36  request 3 completed: 15 of 25 used, 10 given back
```

At tick 4, user A has 35 and needs 105, so the answer is no, immediately, before using
any engine time. B, C and D have their own buckets and do not notice.

Why reserve the maximum of 25 every time? Because you do not know the real length yet,
and finding out halfway that someone cannot pay helps nobody. When the answer ends, give
back what was not used, as at tick 12: the answer took 12 tokens, so 13 go back. That
refund is easy to forget, and forgetting it means users who ask for `max_tokens: 4000`
and get 50 tokens are charged for 4,000.

### Time to first token is three waits added up

Users judge speed by how long the screen stays empty. That is **TTFT**, and the table
splits it:

```text
request 8:   queue 19  +  prefill 3  +  first token 1  =  23 ticks
request 0:   queue  0  +  prefill 1  +  first token 1  =   2 ticks
```

Same model, same machine, one is eleven times slower. And 19 of its 23 ticks were spent
**before the model was involved**. When someone says "the model got slow", ask for this
split first. A long queue needs more capacity or fewer requests. Long prefill needs
shorter or cached prompts (Lesson 03).

### Every knob moves the problem somewhere else

The same ten requests with one setting changed each time:

```console
== 3 · TURN ONE KNOB, REPLAY THE SAME TRAFFIC ==
  setting                      done  drop  TTFT median  worst  slots busy
  as shipped (2 slots)            6     2           14     23         90%
  1 slot                          3     6            5     16        100%
  4 slots                         8     0            3     14         66%
  engine twice as fast            8     0           10     17         90%
  no deadline                     8     0           21     31         90%
```

- **4 slots** serves everyone quickly, but a third of the machine now sits idle. You are
  paying for that speed.
- **An engine twice as fast** also drops nobody, although nobody touched the queue. The
  time you spend waiting *is* other people's answers being written, so a faster engine is
  one more way to add capacity.
- **No deadline** drops nobody either. The price is a worst wait of 31 ticks instead of
  23.
- **1 slot** looks wonderful at first: a median TTFT of 5, the second best here, on a
  machine that is 100% busy.

The 1-slot row is a trap. With one slot, six of ten requests were dropped, and **dropped
requests have no TTFT**. The median only counts people who got served. A latency graph
can improve because the service got worse, so never show latency without the drop rate
next to it.

### When the client leaves, stop working

People close tabs constantly. Unless you do something, the engine does not know, and
keeps generating:

```console
== 4 · THE CLIENT WHO LEFT ==
  cancel reaches the engine  tokens generated for nobody:  0   completed 6, dropped 2
  cancel is ignored          tokens generated for nobody: 22   completed 6, dropped 3
```

22 tokens written for nobody is a small waste. The second number is the one to notice:
with cancellation, one fewer request was dropped. B leaving at tick 28 freed a slot in
time for someone who was about to run out of patience. Without it, that slot was busy
talking to a closed tab.

How do you notice? The simplest sign is that **a write to the socket fails**, which is
what our server uses. It comes late: the first write after the client leaves often still
succeeds, and there is nothing to write during the queue and prefill. Web frameworks
also offer a disconnect event, which works in those phases too. Either way, you have to
pass it on to the engine as a cancel. Test it by closing a tab and watching the GPU,
because proxies often hide the disconnect.

### The bill has two prices

```console
== 5 · THE BILL, AND THE COUNTERS BEHIND IT ==
  input:   325 tokens x $3/1M  = $0.000975
  output:  103 tokens x $15/1M = $0.001545
  inference_requests_total{outcome="completed"} 6
  inference_requests_total{outcome="cancelled"} 1
  inference_requests_total{outcome="dropped"} 2
  inference_requests_total{outcome="rejected"} 1
  inference_tokens_total{direction="in"} 325
  inference_tokens_total{direction="out"} 103
```

325 tokens in and 103 tokens out, and the output cost more. Output tokens are commonly
priced several times higher, for the reason in Lesson 03: a prompt is processed in
parallel, while each output token needs its own step. (The $3 and $15 are example
prices.) Count the two directions separately. A single "tokens used" number cannot be
turned into money.

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 270" width="100%" style="max-width:720px" role="img" aria-label="The path of a request. It passes the bucket, which may answer 429, then the queue, which may answer 503, then the slots, from which it can be completed or cancelled. Every exit increments its own counter.">
  <defs><marker id="p14f-a" markerWidth="9" markerHeight="9" refX="6" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="currentColor"/></marker></defs>
  <g font-family="'JetBrains Mono', ui-monospace, monospace" font-size="13" fill="currentColor" text-anchor="middle">
    <text x="380" y="24" font-size="14" font-weight="700">Three gates, four exits, one counter on each exit</text>
    <text x="50" y="92">request</text>
    <rect x="130" y="60" width="150" height="56" rx="8" fill="#c94a12" fill-opacity="0.12" stroke="#c94a12" stroke-width="1.7"/><text x="205" y="84">bucket</text><text x="205" y="103" fill-opacity="0.75">can you pay?</text>
    <rect x="340" y="60" width="150" height="56" rx="8" fill="#c94a12" fill-opacity="0.12" stroke="#c94a12" stroke-width="1.7"/><text x="415" y="84">queue</text><text x="415" y="103" fill-opacity="0.75">20 ticks at most</text>
    <rect x="550" y="60" width="170" height="56" rx="8" fill="#0fa07f" fill-opacity="0.12" stroke="#0fa07f" stroke-width="1.7"/><text x="635" y="84">engine slots</text><text x="635" y="103" fill-opacity="0.75">prefill, then stream</text>
    <g stroke="currentColor" stroke-width="1.7" fill="none"><path d="M86 88 L122 88" marker-end="url(#p14f-a)"/><path d="M280 88 L332 88" marker-end="url(#p14f-a)"/><path d="M490 88 L542 88" marker-end="url(#p14f-a)"/>
    <path d="M205 116 L205 170" marker-end="url(#p14f-a)"/><path d="M415 116 L415 170" marker-end="url(#p14f-a)"/><path d="M580 116 L580 170" marker-end="url(#p14f-a)"/><path d="M690 116 L690 170" marker-end="url(#p14f-a)"/></g>
    <text x="205" y="192" font-weight="700">rejected</text><text x="205" y="212" fill-opacity="0.75">429</text>
    <text x="415" y="192" font-weight="700">dropped</text><text x="415" y="212" fill-opacity="0.75">503 + refund</text>
    <text x="575" y="192" font-weight="700">completed</text><text x="575" y="212" fill-opacity="0.75">200</text>
    <text x="695" y="192" font-weight="700">cancelled</text><text x="695" y="212" fill-opacity="0.75">slot freed</text>
    <text x="380" y="250" fill-opacity="0.75">the four counters must add up to the number of requests that arrived</text>
  </g>
</svg>
```

## Build It

[`code/inference_gateway.py`](code/inference_gateway.py) has two modes: the simulator
above, and a small real server that follows the same rules. The door is the bucket:

```python
def charge(self, now, amount, rate=BUCKET_REFILL):
    self.refill(now, rate)
    if self.balance < amount:
        return False              # 429, and nothing was spent
    self.balance -= amount
    return True
```

In the server, look at where things are given back. `finally` runs whether the answer
finished, was cut off, or the client vanished:

```python
except (BrokenPipeError, ConnectionResetError):
    count("cancelled")            # the write failed: nobody is there
finally:
    slots.release()               # always, or the slot is lost for good
    with lock:
        bucket.refund(limit - sent)
```

Miss that `release` on one path and each disconnect loses a slot permanently. The
service gets slower over days until somebody restarts it, and then it is fine again, for
days.

```bash
python3 phases/14-ai-inference/06-serving-inference-like-a-backend/code/inference_gateway.py
```

Now the live version. Start it in one terminal and use another:

```bash
python3 phases/14-ai-inference/06-serving-inference-like-a-backend/code/inference_gateway.py --serve
```

```bash
curl -N http://127.0.0.1:8770/v1/generate -d '{"user":"A","prompt":"hello gateway","max_tokens":5}'
```

```console
data: {"token": "Hello", "index": 0}

data: {"token": " from", "index": 1}

data: {"token": " the", "index": 2}

data: {"token": " gateway", "index": 3}

data: {"token": ".", "index": 4}

data: {"finish_reason": "length", "output_tokens": 5}
```

Send nine at once as the same user, and you can see both refusals:

```bash
for i in 1 2 3 4 5 6 7 8 9; do
  curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8770/v1/generate \
    -d '{"user":"H","prompt":"hi","max_tokens":25}' &
done; wait
curl http://127.0.0.1:8770/metrics
```

In our run, two got **429** at once (the bucket covers seven), three got **503** after
three seconds (two slots, too much queue), and four were served. Press Ctrl-C during a
stream and check `/metrics` again: `cancelled` goes up by one.

**Change one thing.** Be generous: set `BUCKET_CAP` to 400. User A's fourth request now
gets in and is answered. Now find D, who sent one request all day. It was answered
before, and now it is dropped. The extra allowance you gave A came out of D's pocket,
and nothing in A's experience would tell you.

## Use It

| In the toy | In production |
|---|---|
| Two slots | A limit on running sequences *and* on cached tokens, because one huge chat can take the room of fifty small ones |
| Buckets in a dictionary | Redis, so all gateway copies share one balance |
| First come, first served | Priority classes, with a rule that low priority still gets served eventually |
| Four outcomes | A fifth, **failed**, for when the engine crashes or runs out of memory. Alert on that one |
| `Retry-After` header | The same. Clients should wait that long, plus some randomness |
| Simulated engine | vLLM, SGLang or TensorRT-LLM behind an OpenAI-style HTTP API |

Two things to settle before launch:

- **Retries.** If a client times out and retries, you may generate and charge twice.
  Accept an idempotency key (Phase 3, Lesson 7).
- **What to scale on.** GPU use sits near 100% on a healthy batching engine, so it tells
  you nothing. Scale on queue length and cache use (Phase 12, Lesson 13).

## Ship It

[`outputs/checklist-gateway-policy.md`](../outputs/checklist-gateway-policy.md) lists
the decisions to write down before launch, and the counters that must exist first.

## Key takeaways

- **Every request ends one of four ways**, each with its own counter: completed,
  rejected, dropped, cancelled.
- **429 means "you", 503 means "us".** Do not mix them.
- **Reserve the worst case, refund the rest.** You cannot know the length in advance.
- **TTFT is queue + prefill + first token.** Split it before blaming the model.
- **A latency graph without a drop rate can lie.** People who were turned away are not
  in it.
- **A closed tab must stop the engine.** The freed slot goes to someone who is still
  waiting.
