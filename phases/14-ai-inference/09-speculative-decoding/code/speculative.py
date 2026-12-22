"""
Speculative decoding: draft proposes, target verifies in one pass.

Two bigram models over one vocabulary: a TARGET trained on 8 sentences
(expensive, trusted) and a DRAFT trained on 2 (cheap, sloppy). Naive
generation asks the target once per token. Speculative generation lets
the draft propose a block of k tokens, then verifies the whole block
with ONE target pass, accepting/rejecting each drafted token with the
speculative-sampling correction so the output distribution is exactly
the target's -- the draft only changes the speed, never the statistics.

Docs: docs/en.md (Phase 14, Lesson 09). Standard library only, seeded.
Run:
    python3 phases/14-ai-inference/09-speculative-decoding/code/speculative.py
"""

from __future__ import annotations

import random
from collections import Counter

SEED = 42
K_BLOCK = 4        # tokens the draft proposes per round
N_TOKENS = 24      # tokens to generate per strategy
ALPHA = 0.05       # add-alpha smoothing so no probability is exactly 0

TARGET_CORPUS = [
    "the model reads tokens .",
    "the model predicts the next token .",
    "inference predicts the next token .",
    "the model reads and predicts tokens .",
    "inference is predicting the next token again and again .",
    "the tokenizer is a file beside the weights .",
    "a cache makes generation faster .",
    "the gateway sheds load with a deadline .",
]
DRAFT_CORPUS = TARGET_CORPUS[:2]     # the intern only read two sentences


def build_probs(corpus, vocab, index):
    """Row-normalized bigram transition counts (+ smoothing)."""
    size = len(vocab)
    counts = [[ALPHA] * size for _ in range(size)]
    for sentence in corpus:
        toks = sentence.split()
        for a, b in zip(toks, toks[1:]):
            counts[index[a]][index[b]] += 1.0
    probs = []
    for row in counts:
        total = sum(row)
        probs.append([c / total for c in row])
    return probs


def sample_from(dist, rng):
    r = rng.random()
    acc = 0.0
    for i, p in enumerate(dist):
        acc += p
        if r < acc:
            return i
    return len(dist) - 1


def adjusted(p, q):
    """Residual distribution max(0, p-q), normalized: the sampling
    distribution for the replacement token after a rejection."""
    rem = [max(0.0, a - b) for a, b in zip(p, q)]
    total = sum(rem)
    if total <= 0:
        return list(p)
    return [x / total for x in rem]


def one_token(p, q, rng):
    """Draft one token from q, then accept or replace it using p."""
    x = sample_from(q, rng)
    if rng.random() < min(1.0, p[x] / q[x]):
        return x, True
    return sample_from(adjusted(p, q), rng), False


def banner(n, title):
    print(f"\n== {n} · {title} ==")


def main():
    print("Phase 14 · Lesson 09 · Speculative Decoding")
    print("standard library only; two bigram models, seeded draws")
    vocab = []
    for s in TARGET_CORPUS:
        for t in s.split():
            if t not in vocab:
                vocab.append(t)
    index = {t: i for i, t in enumerate(vocab)}
    target = build_probs(TARGET_CORPUS, vocab, index)
    draft = build_probs(DRAFT_CORPUS, vocab, index)
    start = index["the"]
    print(f"  vocab={len(vocab)} tokens; draft saw {len(DRAFT_CORPUS)}"
          f" sentences, target saw {len(TARGET_CORPUS)}")

    banner(1, "THE ACCEPTANCE RULE, ON ONE POSITION")
    p = [0.50, 0.30, 0.20]
    q = [0.20, 0.50, 0.30]
    names = ["reads", "predicts", "tokens"]
    for i in range(3):
        ratio = p[i] / q[i]
        print(f"  draft guessed {names[i]!r}: p={p[i]:.2f} q={q[i]:.2f}"
              f"  accept with prob min(1, p/q) = {min(1.0, ratio):.2f}")
    adj = adjusted(p, q)
    print(f"  on rejection, replacement is drawn from"
          f" max(0,p-q) normalized = {[round(x, 2) for x in adj]}")
    print("  'predicts' by hand: drafted 0.50 x accepted 0.60 = 0.30 = p")
    print("  'reads' by hand:    0.20 x 1.00 + rejected 0.30 x 1.00 = 0.50 = p")

    banner(2, "DO NOT TAKE IT ON TRUST: 200,000 DRAWS")
    rng = random.Random(SEED)
    trials = 200_000
    fair, sloppy, accepted = Counter(), Counter(), 0
    for _ in range(trials):
        x, ok = one_token(p, q, rng)
        fair[x] += 1
        accepted += ok
        sloppy[sample_from(q, rng)] += 1
    print(f"  {'token':<10} {'draft q':>8} {'target p':>9}"
          f" {'with the rule':>14} {'trusting the draft':>19}")
    for i, name in enumerate(names):
        print(f"  {name:<10} {q[i]:>8.3f} {p[i]:>9.3f}"
              f" {fair[i] / trials:>14.3f} {sloppy[i] / trials:>19.3f}")
    print(f"  accepted {accepted / trials:.1%}; theory says"
          f" sum of min(p, q) = {sum(map(min, p, q)):.1%}")

    banner(3, "NAIVE: ONE TARGET PASS PER TOKEN")
    rng = random.Random(SEED)
    seq = [start]
    target_calls = 0
    while len(seq) - 1 < N_TOKENS:
        target_calls += 1
        seq.append(sample_from(target[seq[-1]], rng))
    print(f"  tokens generated: {len(seq) - 1}; target passes: {target_calls}")
    print(f"  text: {' '.join(vocab[i] for i in seq)}")

    banner(4, "SPECULATIVE: DRAFT BLOCKS, ONE TARGET PASS PER BLOCK")
    rng = random.Random(SEED)
    seq = [start]
    target_passes = 0
    draft_calls = 0
    drafted_total = 0
    accepted_total = 0
    examined_total = 0
    block_no = 0
    while len(seq) - 1 < N_TOKENS:
        block_no += 1
        remaining = N_TOKENS - (len(seq) - 1)
        k = min(K_BLOCK, remaining)
        # draft phase (cheap model, k sequential guesses)
        proposals, q_dists = [], []
        cur = seq[-1]
        for _ in range(k):
            q = draft[cur]
            x = sample_from(q, rng)
            proposals.append(x)
            q_dists.append(q)
            cur = x
            draft_calls += 1
        drafted_total += len(proposals)
        # verify phase: ONE target pass over the whole block
        target_passes += 1
        appended = []
        rejected = False
        for i, x in enumerate(proposals):
            examined_total += 1
            prev = seq[-1] if i == 0 else proposals[i - 1]
            p = target[prev]
            qx = q_dists[i][x]
            accept_prob = min(1.0, p[x] / qx) if qx > 0 else 1.0
            if rng.random() < accept_prob:
                appended.append(x)
                accepted_total += 1
            else:
                appended.append(sample_from(adjusted(p, q_dists[i]), rng))
                rejected = True
                break
        if not rejected:
            # bonus token: the target pass also yields the distribution
            # after the last drafted token -- one extra token, free.
            if len(seq) - 1 + len(appended) < N_TOKENS:
                appended.append(sample_from(target[proposals[-1]], rng))
        seq.extend(appended)
        print(f"  block {block_no}: draft"
              f" {' '.join(vocab[i] for i in proposals)}"
              f" -> {' '.join(vocab[i] for i in appended)}"
              + (f"   (kept {len(appended) - 1}, then the target's own word)"
                 if rejected else "   (kept all"
                 + (" + a free token)" if len(appended) > k else ")")))
    generated = len(seq) - 1
    print(f"  text: {' '.join(vocab[i] for i in seq)}")
    print(f"  tokens generated: {generated}")
    print(f"  target passes: {target_passes} (vs {N_TOKENS} naive)"
          f"  -> speedup {N_TOKENS / target_passes:.1f}x on target passes")
    print(f"  accepted out of everything drafted: {accepted_total}/"
          f"{drafted_total} ({accepted_total / drafted_total:.0%})")
    print(f"  accepted out of those the target got to check:"
          f" {accepted_total}/{examined_total}"
          f" ({accepted_total / examined_total:.0%})  <- the rate section 5 uses")

    banner(5, "WHEN DOES IT PAY? TOKENS PER UNIT OF TIME, PLAIN DECODING = 1.0")
    # Expected tokens per target pass when each draft token is accepted
    # with probability a: 1 + a + a^2 + ... + a^k  (Leviathan et al. 2023)
    def tokens_per_pass(a, k):
        return sum(a ** i for i in range(k + 1))
    for cost in (0.05, 0.30):
        print(f"  one draft token costs {cost:.0%} of a target pass")
        print("    accept rate " + "".join(f"{'k=' + str(k):>8}"
                                           for k in (1, 2, 4, 8, 16)))
        for a in (0.3, 0.5, 0.74, 0.9):
            row = [tokens_per_pass(a, k) / (1 + k * cost)
                   for k in (1, 2, 4, 8, 16)]
            print(f"    {a:>11.0%} " + "".join(f"{v:>8.2f}" for v in row))
    print("  below 1.0 means speculation made it SLOWER.")


if __name__ == "__main__":
    main()
