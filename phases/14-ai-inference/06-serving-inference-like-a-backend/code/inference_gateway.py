"""
An inference gateway: admission, queueing, budgets, cancellation, cost.

Default run is a deterministic simulation. Ten requests meet a per-user
token bucket, a queue with a deadline, two decode slots, prefill time and
an output cap; every request ends in exactly one counter. The same
traffic is then replayed with other settings, so you can see what each
knob buys. With --serve the same rules run over real HTTP on
127.0.0.1:8770 with canned tokens in place of a model.

Docs: docs/en.md (Phase 14, Lesson 06). Standard library only.
Run:
    python3 phases/14-ai-inference/06-serving-inference-like-a-backend/code/inference_gateway.py
    python3 .../inference_gateway.py --serve   # then curl, see docs
"""

from __future__ import annotations

import json
import math
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# ---- every knob in one place --------------------------------------------
SLOTS = 2                # sequences decoding at once (Lesson 03)
WAIT_DEADLINE = 20       # ticks a request may queue before it is dropped
MAX_OUT = 25             # per-request output cap (tokens)
PREFILL_PER_TICK = 40    # prompt tokens one slot can process per tick
BUCKET_CAP = 200         # per-user bucket capacity (tokens)
BUCKET_REFILL = 15       # per-user refill (tokens per tick)
PRICE_IN = 3.0           # $ per 1M prompt tokens (example prices)
PRICE_OUT = 15.0         # $ per 1M output tokens (example prices)

# (arrival_tick, user, prompt_tokens, answer_tokens, hangs_up_at_tick)
# answer_tokens is how long the full answer turns out to be. The simulator
# needs it to know when to stop; the gateway must not peek, so every
# reservation uses MAX_OUT.
ARRIVALS = [
    (0, "A", 40, 12, None),
    (0, "A", 50, 18, None),
    (1, "B", 30, 10, None),
    (2, "A", 60, 15, None),
    (3, "C", 20, 8, None),
    (4, "A", 80, 30, None),     # A again, and A's bucket is nearly empty
    (6, "B", 25, 30, 28),       # B closes the tab while tokens stream
    (8, "C", 30, 12, None),
    (10, "D", 100, 20, None),   # long prompt, arrives in the rush
    (30, "B", 20, 30, None),    # needs 30, the cap is 25
]


def banner(n, title):
    print(f"\n== {n} · {title} ==")


class Bucket:
    """Refills steadily up to a cap; a request must afford its worst
    case (prompt + maximum output) before it may queue."""

    def __init__(self):
        self.balance, self.last = float(BUCKET_CAP), 0

    def refill(self, now, rate=BUCKET_REFILL):
        self.balance = min(BUCKET_CAP,
                           self.balance + rate * (now - self.last))
        self.last = now

    def charge(self, now, amount, rate=BUCKET_REFILL):
        self.refill(now, rate)
        if self.balance < amount:
            return False
        self.balance -= amount
        return True

    def refund(self, amount):
        self.balance = min(BUCKET_CAP, self.balance + amount)


def simulate(slots=SLOTS, deadline=WAIT_DEADLINE, propagate_cancel=True,
             speed=1):
    """Replay ARRIVALS; return (finished requests, ticks, busy slot-ticks)."""
    pending = [{"id": i, "arrival": a, "user": u, "prompt": p, "need": o,
                "hangup": h, "out": 0, "wasted": 0, "admitted": None,
                "first": None, "finish": None, "outcome": None,
                "refund": 0}
               for i, (a, u, p, o, h) in enumerate(ARRIVALS)]
    buckets = {r["user"]: Bucket() for r in pending}
    queue, active, results = [], [], []
    tick = busy = 0

    def close(r, outcome):
        r["finish"], r["outcome"] = tick, outcome
        results.append(r)
        # Refund what was reserved but never produced.
        used = 0 if r["admitted"] is None else r["prompt"] + r["out"]
        if outcome != "rejected":
            r["refund"] = r["reserved"] - used
            buckets[r["user"]].refund(r["refund"])
        r["after"] = buckets[r["user"]].balance

    while pending or queue or active:
        # 1. the door: afford the worst case now, or get a 429 now
        while pending and pending[0]["arrival"] == tick:
            r = pending.pop(0)
            r["reserved"] = r["prompt"] + MAX_OUT       # the worst case
            r["had"] = buckets[r["user"]].balance
            if buckets[r["user"]].charge(tick, r["reserved"]):
                queue.append(r)
            else:
                close(r, "rejected")
        # 2. the queue: nobody waits past the deadline
        for r in [r for r in queue if tick - r["arrival"] > deadline]:
            queue.remove(r)
            close(r, "dropped")
        for _ in range(speed):          # a faster engine does more per tick
            # 3. free slots go to whoever has waited longest
            while queue and len(active) < slots:
                r = queue.pop(0)
                r["admitted"] = tick
                r["prefill_left"] = math.ceil(r["prompt"] / PREFILL_PER_TICK)
                active.append(r)
            # 4. one engine step: prefill first, then one token per step
            for r in list(active):
                gone = r["hangup"] is not None and tick >= r["hangup"]
                if gone and propagate_cancel:
                    active.remove(r)
                    close(r, "cancelled")
                    continue
                busy += 1
                if r["prefill_left"] > 0:
                    r["prefill_left"] -= 1
                    continue
                r["out"] += 1
                r["wasted"] += gone
                if r["first"] is None:
                    r["first"] = tick
                if r["out"] == min(r["need"], MAX_OUT):
                    active.remove(r)
                    close(r, "completed")
        tick += 1
        for b in buckets.values():
            b.refill(tick)
    return results, tick, busy


def summary(results, ticks, busy, slots):
    done = [r for r in results if r["outcome"] == "completed"]
    served = [r for r in results if r["first"] is not None]
    count = {k: sum(r["outcome"] == k for r in results)
             for k in ("completed", "cancelled", "dropped", "rejected")}
    ttft = sorted(r["first"] - r["arrival"] + 1 for r in served)
    return {"count": count, "ttft": ttft, "done": done, "served": served,
            "util": busy / (ticks * slots), "ticks": ticks,
            "tok_in": sum(r["prompt"] for r in served),
            "tok_out": sum(r["out"] for r in served),
            "wasted": sum(r["wasted"] for r in results)}


def report():
    print("Phase 14 · Lesson 06 · Serving Inference Like a Backend")
    print(f"slots={SLOTS}  wait deadline={WAIT_DEADLINE} ticks  output cap="
          f"{MAX_OUT}  bucket={BUCKET_CAP}, +{BUCKET_REFILL}/tick  "
          f"prefill={PREFILL_PER_TICK} tokens/tick")
    results, ticks, busy = simulate()
    s = summary(results, ticks, busy, SLOTS)

    banner(1, "TEN REQUESTS, FOUR WAYS TO END")
    print(f"  {'req':>3} {'user':>4} {'arrives':>7} {'in':>4} {'out':>4}"
          f" {'queue':>6} {'prefill':>8} {'1st':>4} {'= TTFT':>7}  outcome")
    for r in sorted(results, key=lambda r: r["id"]):
        note = r["outcome"]
        if note == "completed":
            note += (" (finish_reason: length)" if r["need"] > MAX_OUT
                     else " (finish_reason: stop)")
        note += {"rejected": " (429 at the door)",
                 "dropped": " (deadline, refunded)",
                 "cancelled": " (client left, slot freed)"}.get(note, "")
        if r["first"] is None:
            cells = f"{'-':>6} {'-':>8} {'-':>4} {'-':>7}"
        else:
            q = r["admitted"] - r["arrival"]
            p = r["first"] - r["admitted"]
            cells = f"{q:>6} {p:>8} {1:>4} {q + p + 1:>7}"
        print(f"  {r['id']:>3} {r['user']:>4} {r['arrival']:>7}"
              f" {r['prompt']:>4} {r['out']:>4} {cells}  {note}")

    banner(2, "USER A'S BUCKET, TICK BY TICK")
    lines = []
    for r in sorted(results, key=lambda r: r["id"]):
        if r["user"] != "A":
            continue
        ok = r["outcome"] != "rejected"
        lines.append((r["arrival"], f"request {r['id']}: has {r['had']:.0f},"
                      f" needs {r['prompt']} + {MAX_OUT} = {r['reserved']} -> "
                      + (f"admitted, {r['had'] - r['reserved']:.0f} left"
                         if ok else "429")))
        if ok:
            lines.append((r["finish"], f"request {r['id']} {r['outcome']}:"
                          f" {r['out']} of {MAX_OUT} used,"
                          f" {r['refund']} given back"))
    for tick, line in sorted(lines, key=lambda x: x[0]):
        print(f"  tick {tick:>2}  {line}")

    banner(3, "TURN ONE KNOB, REPLAY THE SAME TRAFFIC")
    print(f"  {'setting':<28} {'done':>4} {'drop':>5} {'TTFT median':>12}"
          f" {'worst':>6} {'slots busy':>11}")
    for label, kw in ((f"as shipped ({SLOTS} slots)", {}),
                      ("1 slot", {"slots": 1}),
                      ("4 slots", {"slots": 4}),
                      ("engine twice as fast", {"speed": 2}),
                      ("no deadline", {"deadline": 10**9})):
        x = summary(*simulate(**kw),
                    kw.get("slots", SLOTS) * kw.get("speed", 1))
        print(f"  {label:<28} {x['count']['completed']:>4}"
              f" {x['count']['dropped']:>5}"
              f" {x['ttft'][len(x['ttft']) // 2]:>12} {x['ttft'][-1]:>6}"
              f" {x['util']:>11.0%}")

    banner(4, "THE CLIENT WHO LEFT")
    for label, flag in (("cancel reaches the engine", True),
                        ("cancel is ignored", False)):
        x = summary(*simulate(propagate_cancel=flag), SLOTS)
        print(f"  {label:<26} tokens generated for nobody: {x['wasted']:>2}"
              f"   completed {x['count']['completed']},"
              f" dropped {x['count']['dropped']}")

    banner(5, "THE BILL, AND THE COUNTERS BEHIND IT")
    cost_in = s["tok_in"] * PRICE_IN / 1e6
    cost_out = s["tok_out"] * PRICE_OUT / 1e6
    print(f"  input:  {s['tok_in']:>4} tokens x ${PRICE_IN:.0f}/1M"
          f"  = ${cost_in:.6f}")
    print(f"  output: {s['tok_out']:>4} tokens x ${PRICE_OUT:.0f}/1M"
          f" = ${cost_out:.6f}")
    for name, n in s["count"].items():
        print(f'  inference_requests_total{{outcome="{name}"}} {n}')
    print(f'  inference_tokens_total{{direction="in"}} {s["tok_in"]}')
    print(f'  inference_tokens_total{{direction="out"}} {s["tok_out"]}')


# ---- live mode: the same rules over HTTP ---------------------------------
CANNED = ["Hello", " from", " the", " gateway", ".", " It", " streams",
          " tokens", " as", " they", " land", "."]
TOKEN_SECONDS = 0.15          # pretend decode speed
LIVE_REFILL = 5               # tokens per second
LIVE_WAIT = 3.0               # seconds in the queue before a 503
lock = threading.Lock()
slots = threading.Semaphore(SLOTS)
live_buckets: dict[str, Bucket] = {}
live_count = {"completed": 0, "cancelled": 0, "dropped": 0, "rejected": 0}


def count(outcome):
    with lock:
        live_count[outcome] += 1


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def refuse(self, status, outcome, retry_after):
        count(outcome)
        body = json.dumps({"error": outcome}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Retry-After", str(retry_after))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(size))
            user, prompt = str(body["user"]), str(body["prompt"])
            limit = max(1, min(int(body.get("max_tokens", 20)), MAX_OUT))
        except (ValueError, KeyError, TypeError):
            self.send_error(400, "need JSON with user and prompt")
            return
        reserve = len(prompt.split()) + limit
        now = time.monotonic()
        with lock:
            bucket = live_buckets.get(user)
            if bucket is None:
                bucket = live_buckets[user] = Bucket()
                bucket.last = now
            ok = bucket.charge(now, reserve, LIVE_REFILL)
        if not ok:
            short = reserve - bucket.balance
            self.refuse(429, "rejected", math.ceil(short / LIVE_REFILL))
            return
        if not slots.acquire(timeout=LIVE_WAIT):
            with lock:
                bucket.refund(reserve)
            self.refuse(503, "dropped", 1)
            return
        sent = 0
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            for piece in CANNED[:limit]:
                time.sleep(TOKEN_SECONDS)
                self.event({"token": piece, "index": sent})
                sent += 1
            reason = "length" if limit < len(CANNED) else "stop"
            self.event({"finish_reason": reason, "output_tokens": sent})
            count("completed")
        except (BrokenPipeError, ConnectionResetError):
            count("cancelled")         # the write failed: nobody is there
        finally:
            slots.release()
            with lock:
                bucket.refund(limit - sent)

    def event(self, payload):
        self.wfile.write(f"data: {json.dumps(payload)}\n\n".encode())
        self.wfile.flush()

    def do_GET(self):
        if self.path != "/metrics":
            self.send_error(404)
            return
        with lock:
            text = "".join(
                f'inference_requests_total{{outcome="{k}"}} {n}\n'
                for k, n in live_count.items())
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4")
        self.end_headers()
        self.wfile.write(text.encode())


if __name__ == "__main__":
    if "--serve" in sys.argv:
        print("gateway on http://127.0.0.1:8770  (Ctrl-C to stop)",
              flush=True)
        ThreadingHTTPServer(("127.0.0.1", 8770), Handler).serve_forever()
    else:
        report()
