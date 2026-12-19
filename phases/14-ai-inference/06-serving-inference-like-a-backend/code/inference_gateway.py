"""
An inference gateway: admission, queueing, budgets, metrics, cost.

Default run is a deterministic discrete-tick simulation: requests
arrive, a per-user token bucket decides admission, a FIFO queue with a
wait deadline feeds a fixed number of decode slots, generation is capped
per request, and every outcome is metered and priced. With --serve it
runs the same bucket logic over real HTTP (127.0.0.1:8770) and streams
canned tokens as SSE -- the gateway shape is the lesson; a real engine
would sit behind it (Lessons 03-05).

Docs: docs/en.md (Phase 14, Lesson 06). Standard library only.
Run:
    python3 phases/14-ai-inference/06-serving-inference-like-a-backend/code/inference_gateway.py
    python3 .../inference_gateway.py --serve   # then curl, see docs
"""

from __future__ import annotations

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# ---- simulation configuration (all knobs in one place) ------------------
MAX_BATCH = 2            # decode slots (Lesson 03)
WAIT_DEADLINE = 20       # ticks a request may queue before it is dropped
MAX_OUT = 25             # per-request generation cap (tokens)
BUCKET_CAP = 200         # per-user token-bucket capacity (tokens)
BUCKET_REFILL = 15       # per-user refill, tokens per tick
PRICE_IN = 3.0           # $ per 1M prompt tokens (example prices)
PRICE_OUT = 15.0         # $ per 1M generated tokens (example prices)

# (arrival_tick, user, prompt_tokens, requested_output_tokens)
ARRIVALS = [
    (0, "A", 40, 12),
    (0, "A", 50, 18),
    (1, "B", 30, 10),
    (2, "A", 60, 15),
    (3, "C", 20, 8),
    (4, "A", 80, 30),    # the hot user arrives again, big: bucket says no
    (6, "B", 25, 30),    # will be truncated by MAX_OUT=25
    (8, "C", 30, 12),
    (10, "D", 100, 20),  # long prompt, late arrival: waits longest
    (30, "B", 20, 30),   # arrives after the rush; truncated by MAX_OUT
]


def banner(n, title):
    print(f"\n== {n} · {title} ==")


class Bucket:
    """Per-user token bucket: capacity-bounded, refills linearly.
    A request is admitted only if its full estimated cost
    (prompt + requested output) fits the current balance."""

    def __init__(self):
        self.balance = float(BUCKET_CAP)
        self.last_tick = 0

    def refill(self, tick):
        self.balance = min(BUCKET_CAP,
                           self.balance + BUCKET_REFILL * (tick - self.last_tick))
        self.last_tick = tick

    def charge(self, tick, amount):
        self.refill(tick)
        if self.balance >= amount:
            self.balance -= amount
            return True
        return False

    def refund(self, tick, amount):
        self.refill(tick)
        self.balance = min(BUCKET_CAP, self.balance + amount)


def simulate():
    print("Phase 14 · Lesson 06 · Serving Inference Like a Backend")
    print(f"slots={MAX_BATCH}  wait_deadline={WAIT_DEADLINE}t  "
          f"max_out={MAX_OUT}  bucket/user={BUCKET_CAP}"
          f"(+{BUCKET_REFILL}/tick)")
    buckets = {}
    def bucket(user):
        return buckets.setdefault(user, Bucket())

    # queue/active entries: dicts carrying the request + bookkeeping
    pending = [(i, *a) for i, a in enumerate(ARRIVALS)]
    queue, active, results = [], [], []
    tick = 0
    while pending or queue or active:
        # 1. arrivals: pay the bucket or get a 429 immediately
        while pending and pending[0][1] == tick:
            rid, arr, user, plen, olen = pending.pop(0)
            cost = plen + olen
            entry = {"id": rid, "arrival": arr, "user": user,
                     "prompt": plen, "requested": olen, "cost": cost,
                     "generated": 0, "admitted": None, "finish": None}
            if bucket(user).charge(tick, cost):
                queue.append(entry)
            else:
                entry["outcome"] = "rejected (429 rate-limited)"
                results.append(entry)
        # 2. deadline expiry for anything still queued
        still = []
        for e in queue:
            if tick - e["arrival"] > WAIT_DEADLINE:
                bucket(e["user"]).refund(tick, e["cost"])
                e["outcome"] = "dropped (wait deadline, refunded)"
                results.append(e)
            else:
                still.append(e)
        queue = still
        # 3. admit FIFO into free slots
        while queue and len(active) < MAX_BATCH:
            e = queue.pop(0)
            e["admitted"] = tick
            active.append(e)
        if not active:
            if pending:
                tick = pending[0][1]
                continue
            break
        # 4. one decode token per active sequence (Lesson 03)
        still_active = []
        for e in active:
            e["generated"] += 1
            capped = e["generated"] >= MAX_OUT
            finished = e["generated"] >= e["requested"]
            if capped or finished:
                e["finish"] = tick
                e["outcome"] = ("completed (truncated: length)"
                                if capped and e["requested"] > MAX_OUT
                                else "completed")
                results.append(e)
            else:
                still_active.append(e)
        active = still_active
        tick += 1

    banner(1, "OUTCOMES: EVERY REQUEST, ACCOUNTED FOR")
    print(f"  {'req':>4} {'user':>5} {'arr':>4} {'adm':>4} {'fin':>4}"
          f" {'in':>4} {'out':>5}  outcome")
    for e in sorted(results, key=lambda r: (r["finish"] is None,
                                            r["finish"] or 10**9, r["id"])):
        adm = "-" if e["admitted"] is None else e["admitted"]
        fin = "-" if e["finish"] is None else e["finish"]
        print(f"  {e['id']:>4} {e['user']:>5} {e['arrival']:>4} {adm:>4}"
              f" {fin:>4} {e['prompt']:>4} {e['generated']:>5}  {e['outcome']}")

    banner(2, "METRICS AND COST (EXAMPLE PRICES, STATED)")
    done = [e for e in results if e["outcome"].startswith("completed")]
    waits = sorted(e["admitted"] - e["arrival"] for e in done)
    import math
    p95_wait = waits[math.ceil(0.95 * len(waits)) - 1] if waits else 0
    tok_in = sum(e["prompt"] for e in done)
    tok_out = sum(e["generated"] for e in done)
    cost = tok_in * PRICE_IN / 1e6 + tok_out * PRICE_OUT / 1e6
    counts = {}
    for e in results:
        key = e["outcome"].split(" ")[0]
        counts[key] = counts.get(key, 0) + 1
    print(f"  outcomes: {counts}")
    print(f"  completed requests waited for a slot: mean"
          f" {sum(waits) / len(waits):.1f} ticks, p95 {p95_wait} ticks"
          "  (wait is inside time-to-first-token)")
    print(f"  billed tokens: in={tok_in}  out={tok_out}   "
          f"cost=${cost:.6f} at ${PRICE_IN:.0f}/1M in, ${PRICE_OUT:.0f}/1M out")
    print(f"  engine ran {tick} ticks for {tok_out} output tokens;"
          f" slot utilization {tok_out / max(1, tick * MAX_BATCH):.0%}")
    banner(3, "THE SAME NUMBERS, PROMETHEUS TEXT FORMAT")
    for key in sorted(counts):
        print(f"  inference_requests_total{{outcome=\"{key}\"}} {counts[key]}")
    print(f"  inference_tokens_total{{direction=\"in\"}} {tok_in}")
    print(f"  inference_tokens_total{{direction=\"out\"}} {tok_out}")
    print(f"  inference_cost_usd_total {cost:.6f}")


# ---- optional live mode: same bucket logic over HTTP --------------------
CANNED = ["Hello", " from", " the", " gateway", ".", " It ", "streams",
          " tokens", " as", " they", " land", "."]
LIVE_BUCKETS: dict[str, list] = {}   # user -> [balance, last_time]
LIVE_LOCK = threading.Lock()
LIVE_COUNT = {"ok": 0, "limited": 0}


def live_charge(user, amount):
    now = time.time()
    with LIVE_LOCK:
        bal, last = LIVE_BUCKETS.get(user, [float(BUCKET_CAP), now])
        bal = min(BUCKET_CAP, bal + BUCKET_REFILL * 10 * (now - last))
        if bal >= amount:
            LIVE_BUCKETS[user] = [bal - amount, now]
            LIVE_COUNT["ok"] += 1
            return True
        LIVE_BUCKETS[user] = [bal, now]
        LIVE_COUNT["limited"] += 1
        return False


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        user = str(body.get("user", "anon"))
        prompt = str(body.get("prompt", ""))
        max_tokens = min(int(body.get("max_tokens", 20)), MAX_OUT)
        cost = len(prompt.split()) + max_tokens
        if not live_charge(user, cost):
            self.send_response(429)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"error":"rate_limited"}')
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        for i, piece in enumerate(CANNED[:max_tokens]):
            frame = f"data: {json.dumps({'token': piece, 'index': i})}\n\n"
            self.wfile.write(frame.encode())
            self.wfile.flush()
        done = {"finish_reason": "stop", "index": max_tokens}
        self.wfile.write(f"data: {json.dumps(done)}\n\n".encode())
        self.wfile.flush()

    def do_GET(self):
        if self.path != "/metrics":
            self.send_response(404)
            self.end_headers()
            return
        with LIVE_LOCK:
            text = (f"inference_requests_total{{outcome=\"completed\"}} "
                    f"{LIVE_COUNT['ok']}\n"
                    f"inference_requests_total{{outcome=\"rejected\"}} "
                    f"{LIVE_COUNT['limited']}\n")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(text.encode())


def serve():
    print("gateway on http://127.0.0.1:8770  (Ctrl-C to stop)")
    print("  POST /v1/generate  {\"user\":\"A\",\"prompt\":\"hi\",\"max_tokens\":8}")
    print("  GET  /metrics")
    ThreadingHTTPServer(("127.0.0.1", 8770), Handler).serve_forever()


if __name__ == "__main__":
    if "--serve" in sys.argv:
        serve()
    else:
        simulate()
