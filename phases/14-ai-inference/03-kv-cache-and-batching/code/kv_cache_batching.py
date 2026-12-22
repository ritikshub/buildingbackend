"""
The KV cache and batching, counted honestly at toy scale.

Section 1 counts the work of generating tokens two ways: redo every
position every step, or compute each position once and keep it. Section
2 prices the kept vectors in bytes for real model shapes. Section 3
prices batching as shared weight reads. Section 4 runs the same six
requests through a static and a continuous batch scheduler.

Docs: docs/en.md (Phase 14, Lesson 03). Standard library only.
Run:
    python3 phases/14-ai-inference/03-kv-cache-and-batching/code/kv_cache_batching.py
"""

from __future__ import annotations

def banner(n, title):
    print(f"\n== {n} · {title} ==")


def generate_counts(prompt_len, new_tokens, cached):
    """Count the work one attention layer does to produce new_tokens.

    kv      = K/V pairs computed (each one is a matrix multiply)
    scores  = query-key dot products (position i looks at 1..i)
    """
    kv = scores = 0
    have = 0                                    # positions already cached
    length = prompt_len
    for _ in range(new_tokens):
        start = have if cached else 0           # naive starts from zero
        for position in range(start, length):
            kv += 1
            scores += position + 1              # itself + everything before
        have = length
        length += 1                             # the picked token joins
    return kv, scores


def kv_bytes(layers, kv_heads, head_dim, tokens=1, bytes_per=2):
    """2 = one key and one value; every KV head stores head_dim numbers."""
    return layers * 2 * kv_heads * head_dim * tokens * bytes_per


# (arrival_tick, output_tokens)
ARRIVALS = [(0, 12), (0, 30), (1, 8), (2, 20), (5, 15), (9, 10)]
MAX_BATCH = 3


def simulate(continuous):
    """One token per running request per tick. Continuous admits whenever
    a slot is free; static admits only when the whole batch is done."""
    waiting = [(i, *a) for i, a in enumerate(ARRIVALS)]
    active, done, tick, busy = [], [], 0, 0
    while waiting or active:
        if continuous or not active:
            while (waiting and len(active) < MAX_BATCH
                   and waiting[0][1] <= tick):
                rid, arrived, left = waiting.pop(0)
                active.append({"id": rid, "arrived": arrived,
                               "admitted": tick, "left": left})
        busy += len(active)
        for r in active:
            r["left"] -= 1
            if r["left"] == 0:
                r["finished"] = tick
                done.append(r)
        active = [r for r in active if r["left"] > 0]
        tick += 1
    return done, tick, busy / (tick * MAX_BATCH)


def main():
    print("Phase 14 · Lesson 03 · KV Cache and Batching: Prefill and Decode")
    print("standard library only; exact operation counts, no model needed")

    # ---- 1 · naive vs cached decode ------------------------------------
    banner(1, "GENERATING TOKENS, WITH AND WITHOUT A CACHE")
    print("  work done by ONE attention layer, prompt = 20 tokens")
    print(f"  {'generated':>10} {'K/V computed':>22} {'attention scores':>26}")
    print(f"  {'tokens':>10} {'no cache':>11} {'cache':>10}"
          f" {'no cache':>15} {'cache':>10}")
    for new in (1, 10, 30, 300, 1000):
        nkv, ns = generate_counts(20, new, cached=False)
        ckv, cs = generate_counts(20, new, cached=True)
        print(f"  {new:>10} {nkv:>11,} {ckv:>10,} {ns:>15,} {cs:>10,}"
              f"   {nkv / ckv:>5.0f}x / {ns / cs:.0f}x less")
    print("  Row 1 is identical: the first token is pure prefill, and a")
    print("  cache cannot help before there is anything in it.")

    # ---- 2 · what the cache costs in bytes ------------------------------
    banner(2, "THE PRICE: BYTES PER TOKEN OF CONTEXT")
    # Shapes read from each model's public config.json.
    shapes = [
        ("7B, every head its own K/V", 32, 32, 128),
        ("Mistral-7B-v0.3", 32, 8, 128),
        ("Qwen2.5-7B", 28, 4, 128),
        ("SmolLM2-135M", 30, 3, 64),
    ]
    print(f"  {'model':<28} {'layers':>6} {'KV heads':>8} {'per token':>10}"
          f" {'8k chat':>9} {'32 x 8k':>9}")
    for name, layers, heads, dim in shapes:
        one = kv_bytes(layers, heads, dim)
        chat = one * 8_000
        print(f"  {name:<28} {layers:>6} {heads:>8} {one / 1024:>6.0f} KiB"
              f" {chat / 2**30:>5.2f} GiB {32 * chat / 2**30:>5.1f} GiB")
    print("  The three 7B models are 9x apart. The KV head count in config.json")
    print("  decides how many users fit, and no model name mentions it.")

    # ---- 3 · batching amortizes the weight read -------------------------
    banner(3, "BATCHING: ONE WEIGHT READ, ONE TOKEN FOR EVERYBODY")
    weights_gb, bandwidth, out_len = 14.0, 100.0, 50
    print("  7B in fp16 at 100 GB/s, 50 tokens per user")
    print(f"  {'users':>6} {'steps':>6} {'weights read':>13} {'time':>7}"
          f" {'per user':>10} {'all users':>11}")
    for users in (1, 8, 32):
        secs = out_len * weights_gb / bandwidth
        print(f"  {users:>6} {out_len:>6} {out_len * weights_gb:>10,.0f} GB"
              f" {secs:>5.1f} s {out_len / secs:>6.1f}/s"
              f" {users * out_len / secs:>8.0f}/s")
    print("  Each user still sees 7 tokens/second. The machine produces 32")
    print("  times more. This counts weight reads only: arithmetic and KV")
    print("  reads grow with the batch and end the free lunch eventually.")

    # ---- 4 · static vs continuous batching ------------------------------
    banner(4, "SIX REQUESTS, THREE SLOTS, TWO SCHEDULERS")
    results = {}
    for label, mode in (("static", False), ("continuous", True)):
        done, ticks, used = simulate(mode)
        results[label] = {r["id"]: r for r in done}
        wait = sum(r["admitted"] - r["arrived"] for r in done) / len(done)
        print(f"  {label:<11} {ticks:>3} ticks, slots {used:.0%} busy,"
              f" mean wait {wait:.1f} ticks")
    print(f"  {'req':>5} {'arrives':>8} {'tokens':>7} {'static wait':>12}"
          f" {'continuous wait':>16}")
    for rid, (arrived, tokens) in enumerate(ARRIVALS):
        s, c = results["static"][rid], results["continuous"][rid]
        print(f"  {rid:>5} {arrived:>8} {tokens:>7}"
              f" {s['admitted'] - arrived:>12} {c['admitted'] - arrived:>16}")


if __name__ == "__main__":
    main()
