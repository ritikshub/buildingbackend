"""
The KV cache and batching, counted honestly at toy scale.

Section 1 generates tokens two ways over a fake K/V function: recompute
every position's K/V every step (naive), or compute each position's K/V
once and cache it (what production engines do). The probabilities are
not modeled -- the OPERATION COUNTS are the lesson. Section 2 prices a
real KV cache in bytes. Section 3 prices batching as amortized weight
reads. Section 4 simulates continuous batching with a slot scheduler.

Docs: docs/en.md (Phase 14, Lesson 03). Standard library only.
Run:
    python3 phases/14-ai-inference/03-kv-cache-and-batching/code/kv_cache_batching.py
"""

from __future__ import annotations

import random

D_KV = 4  # toy K/V vector width


def kv_for(token: int, pos: int) -> list[float]:
    """Deterministic fake K/V for (token, position) -- in a real model
    these come from matmuls against Wk/Wv; here they are seeded draws so
    'computing' one costs a known, countable amount."""
    rng = random.Random(token * 100003 + pos)
    return [rng.gauss(0, 1) for _ in range(D_KV)]


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def banner(n, title):
    print(f"\n== {n} · {title} ==")


def main():
    print("Phase 14 · Lesson 03 · KV Cache and Batching: Prefill and Decode")
    print("standard library only; operation counts, not probabilities")

    prompt = [(i * 7) % 13 for i in range(20)]   # 20 prompt tokens
    new_tokens = 30

    # ---- 1 · naive vs cached decode ------------------------------------
    banner(1, "DECODE: RECOMPUTE EVERYTHING vs CACHE K/V ONCE")
    # Naive: every step recomputes K/V for the whole sequence.
    naive_kv_computed = 0
    naive_attn_reads = 0
    seq = list(prompt)
    for _ in range(new_tokens):
        all_kv = [kv_for(t, p) for p, t in enumerate(seq)]
        naive_kv_computed += len(all_kv)
        naive_attn_reads += len(all_kv)          # one dot per cached-free K
        seq.append(seq[-1] + 1)                  # pretend next token
    # Cached: prefill computes K/V for the prompt once; each decode step
    # computes K/V for the ONE new token and reads the cache.
    cache_kv, cache_tok = [], []
    cached_kv_computed = 0
    cached_attn_reads = 0
    for p, t in enumerate(prompt):               # prefill
        cache_kv.append(kv_for(t, p))
        cache_tok.append(t)
        cached_kv_computed += 1
    for step in range(new_tokens):               # decode
        t = cache_tok[-1] + 1
        pos = len(cache_tok)
        cache_kv.append(kv_for(t, pos))          # compute ONE new K/V
        cache_tok.append(t)
        cached_kv_computed += 1
        cached_attn_reads += len(cache_kv)       # read all cached K
    print(f"  prompt={len(prompt)} tokens, generated={new_tokens} tokens")
    print(f"  naive : K/V vectors computed = {naive_kv_computed}"
          f"   attention reads = {naive_attn_reads}")
    print(f"  cached: K/V vectors computed = {cached_kv_computed}"
          f"   attention reads = {cached_attn_reads}")
    print(f"  caching cut K/V computation by"
          f" {naive_kv_computed / cached_kv_computed:.1f}x here, and the gap")
    print("  grows quadratically: naive recomputes O(n) per step for O(n^2)")
    print("  total, cached computes O(1) per step. Attention READS are the")
    print("  same in both -- the cache trades memory for recomputation.")

    # ---- 2 · what the cache costs in bytes ------------------------------
    banner(2, "THE CACHE IS MEMORY: BYTES = LAYERS x 2(K,V) x TOKENS x d x BYTES")
    def kv_bytes(layers, d_model, tokens, bytes_per=2):
        return layers * 2 * tokens * d_model * bytes_per
    toy = kv_bytes(1, 8, 1, bytes_per=4)
    print(f"  toy model (1 layer, d=8, fp32): {toy} bytes per cached token")
    print("  a production-shaped model (32 layers, d=4096, fp16):")
    for tokens in (1_000, 8_000, 32_000, 128_000):
        gib = kv_bytes(32, 4096, tokens) / 2**30
        print(f"    {tokens:>7,} tokens in context -> {gib:6.2f} GiB of KV cache"
              f"  (one sequence)")
    per_seq_8k = kv_bytes(32, 4096, 8_000) / 2**30
    print(f"  32 concurrent sequences at 8k context: {32 * per_seq_8k:.1f} GiB")
    print("  -- on top of the 14 GB of fp16 weights. The KV cache, not the")
    print("  weights, is usually what caps how many users (or how long a")
    print("  context) one GPU can serve. That is a capacity-planning number.")

    # ---- 3 · batching amortizes the weight read -------------------------
    banner(3, "BATCHING: ONE WEIGHT READ SERVES EVERY TOKEN IN THE STEP")
    weights_gb = 14.0            # 7B params, fp16 (Lesson 01)
    bandwidth = 100.0            # GB/s, stated assumption from Lesson 01
    requests, out_len = 8, 50
    solo_steps = requests * out_len
    batched_steps = out_len      # all 8 decode together, 1 token each/step
    for label, steps in (("one request at a time", solo_steps),
                         ("8 requests batched together", batched_steps)):
        read_gb = steps * weights_gb
        print(f"  {label:<28} engine steps={steps:>4}  weights read="
              f"{read_gb:>7,.0f} GB  min time at {bandwidth:.0f} GB/s ="
              f" {read_gb / bandwidth:5.1f} s")
    print("  same 400 tokens either way. Batching does not make the model")
    print("  faster per token -- it makes one expensive weight read serve")
    print("  one token for EVERY sequence in the batch at once.")

    # ---- 4 · continuous batching: a slot scheduler ----------------------
    banner(4, "CONTINUOUS BATCHING: SLOTS, ARRIVALS, WAIT TIMES")
    # (arrival_tick, prompt_tokens, output_tokens)
    arrivals = [(0, 40, 12), (0, 120, 30), (1, 25, 8), (2, 80, 20),
                (5, 60, 15), (9, 35, 10)]
    max_batch = 3
    print(f"  max_batch={max_batch} sequences decode per engine step;"
          " a free slot admits the next arrival immediately")
    # request state: [id, arrival, prompt_len, out_len, generated]
    waiting = [(i, *a) for i, a in enumerate(arrivals)]
    active = []
    done = []
    tick = 0
    slot_ticks = 0
    while waiting or active:
        # admit while slots are free and the next request has arrived
        while waiting and len(active) < max_batch and waiting[0][1] <= tick:
            rid, arr, plen, olen = waiting.pop(0)
            active.append([rid, arr, plen, olen, 0, tick])  # admitted tick
        if not active:                       # idle gap: jump to next arrival
            tick = waiting[0][1]
            continue
        slot_ticks += len(active)
        still = []
        for r in active:
            r[4] += 1                        # one decode token this tick
            if r[4] == r[3]:
                done.append((r[0], r[1], r[5], tick))
            else:
                still.append(r)
        active = still
        tick += 1
    total_steps = tick
    wait_avg = sum(d[2] - d[1] for d in done) / len(done)
    print(f"  {'req':>4} {'arrival':>8} {'admitted':>9} {'finished':>9} {'wait':>5}")
    for rid, arr, adm, fin in done:
        print(f"  {rid:>4} {arr:>8} {adm:>9} {fin:>9} {adm - arr:>5}")
    print(f"  engine steps: {total_steps}; slot utilization:"
          f" {slot_ticks / (total_steps * max_batch):.0%}"
          f" of {max_batch} slots; mean admission wait {wait_avg:.1f} ticks")
    print("  a finished request frees its slot mid-stream -- that is the")
    print("  'continuous' in continuous batching. Static batching would")
    print("  hold the batch until the LONGEST request finished (30 steps")
    print("  here) while finished slots sat idle.")


if __name__ == "__main__":
    main()
