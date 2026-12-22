"""
Quantization by hand: fewer bits per weight, measured error.

Builds one seeded 64x64 weight matrix (with a few planted outliers),
quantizes it six ways -- int8/int4 with one scale per tensor, per row,
per 32 weights -- and reports size, error, and matvec fidelity. Then
packs int4 two-per-byte and reprices Lesson 01's 7B model at several
precisions. No ML libraries; round/clamp/divide only.

Docs: docs/en.md (Phase 14, Lesson 05). Standard library only, seeded.
Run:
    python3 phases/14-ai-inference/05-quantization-and-the-memory-bill/code/quantization.py
"""

from __future__ import annotations

import math
import random

SEED = 7
N = 64


def banner(n, title):
    print(f"\n== {n} · {title} ==")


def clamp_round(x, lo, hi):
    return max(lo, min(hi, round(x)))


def quantize_tensor(w, levels):
    """One scale for the whole matrix: scale = max|w| / (levels range)."""
    peak = max(abs(v) for row in w for v in row)
    scale = peak / levels
    q = [[clamp_round(v / scale, -levels, levels) for v in row] for row in w]
    dq = [[v * scale for v in row] for row in q]
    return dq, scale


def quantize_rows(w, levels):
    """One scale PER ROW: an outlier only wrecks its own row's precision."""
    dq = []
    for row in w:
        scale = max(abs(v) for v in row) / levels
        dq.append([clamp_round(v / scale, -levels, levels) * scale
                   for v in row])
    return dq


def quantize_groups(w, levels, size=32):
    """One scale per `size` neighbours: what GGUF-style formats do."""
    dq = []
    for row in w:
        out = []
        for i in range(0, len(row), size):
            out.extend(quantize_rows([row[i:i + size]], levels)[0])
        dq.append(out)
    return dq


def errors(w, dq):
    diffs = [abs(a - b) for ra, rb in zip(w, dq) for a, b in zip(ra, rb)]
    num = math.sqrt(sum((a - b) ** 2 for ra, rb in zip(w, dq)
                        for a, b in zip(ra, rb)))
    den = math.sqrt(sum(a * a for ra in w for a in ra))
    return max(diffs), sum(diffs) / len(diffs), num / den


def matvec(w, x):
    return [sum(a * b for a, b in zip(row, x)) for row in w]


def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb)


def by_hand():
    """Four weights, a 4-bit ruler, and what one outlier does to it."""
    for label, row in (("calm row", [0.7, -0.3, 0.5, 0.1]),
                       ("same row, one outlier", [0.7, -0.3, 0.5, 30.0])):
        scale = max(abs(v) for v in row) / 7
        q = [round(v / scale) for v in row]
        print(f"  {label}: {row}")
        print(f"    scale = {max(abs(v) for v in row)} / 7 = {scale:.3f}"
              f"   stored = {q}   rebuilt = {[round(i * scale, 2) for i in q]}")
    print("  the outlier stretched the ruler until 0.7 rounds to zero.")


def main():
    print("Phase 14 · Lesson 05 · Quantization and the Memory Bill")
    print(f"standard library only; one seeded {N}x{N} matrix, 6 quantizers")
    rng = random.Random(SEED)
    w = [[rng.gauss(0, 1) for _ in range(N)] for _ in range(N)]
    # Planted outliers. Not an exaggeration: in SmolLM2-135M's first
    # attention matrix the largest weight is 43x the median (docs).
    w[3][10], w[17][40], w[42][5] = 30.0, -25.0, 28.0
    flat = [v for row in w for v in row]
    print(f"  elements={len(flat)}  max|w|={max(abs(v) for v in flat):.1f}"
          f"  typical |w| ~ {sorted(abs(v) for v in flat)[len(flat)//2]:.2f}"
          " (median)")

    banner(1, "FOUR WEIGHTS BY HAND")
    by_hand()

    banner(2, "SIX QUANTIZERS: SIZE AND ERROR ON THE SAME MATRIX")
    variants = []
    n = len(flat)
    print(f"  {'':<17} {'weights':>8} {'scales':>7} {'bits/weight':>12}"
          f" {'mean_err':>9} {'rel_err':>8}")
    for name, dq, bits, scales in (
        ("fp32 (original)", w, 32, 0),
        ("int8 per-tensor", quantize_tensor(w, 127)[0], 8, 1),
        ("int8 per-row", quantize_rows(w, 127), 8, N),
        ("int8 per-32", quantize_groups(w, 127), 8, n // 32),
        ("int4 per-tensor", quantize_tensor(w, 7)[0], 4, 1),
        ("int4 per-row", quantize_rows(w, 7), 4, N),
        ("int4 per-32", quantize_groups(w, 7), 4, n // 32),
    ):
        _, mean, rel = errors(w, dq)
        variants.append((name, dq))
        body, extra = n * bits // 8, scales * 2      # each scale is fp16
        print(f"  {name:<17} {body:>6} B {extra:>5} B"
              f" {(body + extra) * 8 / n:>12.2f} {mean:>9.4f} {rel:>8.3f}")
    print("  the scales are not free: per-32 int4 is 4.5 bits, not 4.")
    print("  A real matrix row is 576 to 4,096 wide, so per-row scales cost")
    print("  almost nothing there. Rows here are 64 wide.")

    banner(3, "DOES THE ANSWER CHANGE? MATVEC FIDELITY")
    trials = [[rng.gauss(0, 1) for _ in range(N)] for _ in range(200)]
    exact = [matvec(w, x) for x in trials]
    print(f"  average over {len(trials)} random inputs")
    print(f"  {'':<17} {'weight error':>12} {'output error':>13}"
          f" {'cosine':>8}")
    for name, dq in variants[1:]:
        rels, coss = [], []
        for x, y in zip(trials, exact):
            yq = matvec(dq, x)
            rels.append(math.dist(y, yq) / math.hypot(*y))
            coss.append(cosine(y, yq))
        print(f"  {name:<17} {errors(w, dq)[2]:>12.1%}"
              f" {sum(rels) / len(rels):>13.1%}"
              f" {sum(coss) / len(coss):>8.4f}")
    print("  each output adds up 64 products, yet its error is about the")
    print("  same size as the error in the weights: scattered errors do not pile up.")

    banner(4, "PACKING INT4: TWO WEIGHTS PER BYTE")
    qrow = [clamp_round(v / (max(abs(u) for u in w[0]) / 7), -7, 7)
            for v in w[0]]
    packed = bytes(((a + 8) << 4) | (b + 8)
                   for a, b in zip(qrow[0::2], qrow[1::2]))
    back = []
    for byte in packed:
        back.extend([(byte >> 4) - 8, (byte & 0xF) - 8])
    mismatches = sum(1 for a, b in zip(back, qrow) if a != b)
    print(f"  {len(qrow)} values -> {len(packed)} bytes;"
          f" round-trip mismatches: {mismatches}")
    print("  biasing by +8 maps signed -8..7 into unsigned nibbles 0..15;")
    print("  offset/packing mistakes here are silent quality bugs")

    banner(5, "REPRICING LESSON 01: BYTES, AND THE BANDWIDTH CEILING")
    bandwidth = 100e9  # bytes/s, the stated assumption from Lesson 01
    print(f"  {'model':>8}  {'fp32':>8}  {'fp16':>8}  {'int8':>8}  {'int4':>8}"
          "   (GB of weights)")
    for params in (7e9, 70e9):
        cells = [params * b / 1e9 for b in (4, 2, 1, 0.5)]
        print(f"  {params / 1e9:>6.0f}B  " +
              "  ".join(f"{c:8.1f}" for c in cells))
    print("  7B model, one token reads (nearly) all weights once; ceiling")
    print("  at the assumed 100 GB/s:")
    for label, bpp in (("fp16", 2), ("int8", 1), ("int4", 0.5)):
        gb = 7e9 * bpp / 1e9
        print(f"    {label:<5} {gb:4.1f} GB/token -> at most"
              f" {bandwidth / (gb * 1e9):4.1f} tokens/second (one user)")
    print("  with one fp16 scale per 32 weights, int4 is 4.5 bits: 3.9 GB")
    print("  and 25.4 tokens/second. Quote the file size, not the bit count.")


if __name__ == "__main__":
    main()
