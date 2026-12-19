"""
Quantization by hand: fewer bits per weight, measured error.

Builds one seeded 64x64 weight matrix (with a few planted outliers),
quantizes it four ways -- int8/int4, per-tensor/per-row symmetric
scales -- and reports size, error, and matvec fidelity for each. Then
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


def main():
    print("Phase 14 · Lesson 05 · Quantization and the Memory Bill")
    print(f"standard library only; one seeded {N}x{N} matrix, 4 quantizers")
    rng = random.Random(SEED)
    w = [[rng.gauss(0, 1) for _ in range(N)] for _ in range(N)]
    # Planted outliers, the way real weight matrices have them: a few
    # channels with magnitudes 25-30x the typical value.
    w[3][10], w[17][40], w[42][5] = 30.0, -25.0, 28.0
    x = [rng.gauss(0, 1) for _ in range(N)]
    flat = [v for row in w for v in row]
    print(f"  elements={len(flat)}  max|w|={max(abs(v) for v in flat):.1f}"
          f"  typical |w| ~ {sorted(abs(v) for v in flat)[len(flat)//2]:.2f}"
          " (median)")

    banner(1, "FOUR QUANTIZERS: SIZE AND ERROR ON THE SAME MATRIX")
    variants = []
    for name, dq, bits in (
        ("fp32 (original)", w, 32),
        ("int8 per-tensor", quantize_tensor(w, 127)[0], 8),
        ("int8 per-row", quantize_rows(w, 127), 8),
        ("int4 per-tensor", quantize_tensor(w, 7)[0], 4),
        ("int4 per-row", quantize_rows(w, 7), 4),
    ):
        mx, mean, rel = errors(w, dq)
        size_kb = len(flat) * bits / 8 / 1024
        variants.append((name, dq))
        print(f"  {name:<17} {size_kb:6.1f} KiB  max_err={mx:6.3f}"
              f"  mean_err={mean:.4f}  rel_err={rel:.3f}")
    print("  per-row scales quarantine the outliers: int4-per-row's error")
    print("  is a fraction of int4-per-tensor's, for the price of one extra")
    print("  float per row. Production quantizers (GPTQ, AWQ) go further --")
    print("  they choose values to minimize OUTPUT error, not weight error.")

    banner(2, "DOES THE ANSWER CHANGE? MATVEC FIDELITY")
    y = matvec(w, x)
    for name, dq in variants[1:]:
        yq = matvec(dq, x)
        rel = math.sqrt(sum((a - b) ** 2 for a, b in zip(y, yq))) / \
            math.sqrt(sum(a * a for a in y))
        print(f"  {name:<17} cosine(y, yq)={cosine(y, yq):.4f}"
              f"  output rel_err={rel:.3f}")
    print("  direction survives quantization remarkably well -- downstream")
    print("  softmax is mostly sensitive to relative logits (Lesson 04),")
    print("  which is why aggressively quantized models still answer sanely")
    print("  even though every individual weight moved a little.")

    banner(3, "PACKING INT4: TWO WEIGHTS PER BYTE")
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

    banner(4, "REPRICING LESSON 01: BYTES, AND THE BANDWIDTH CEILING")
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
    print("  the same trick shrinks the KV cache (Lesson 03): int8 KV at")
    print("  0.25 MiB/token instead of 0.5 MiB doubles the tokens that fit")
    print("  beside the weights. Precision is a capacity decision.")


if __name__ == "__main__":
    main()
