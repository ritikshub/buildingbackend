"""
Sampling controls and SSE token streaming, built and measured.

Section 1: temperature, top-k, and top-p applied to one fixed logit
vector -- same model output, four different picking rules, seeded draws.
Section 2: a repetition penalty on greedy picks. Section 3: tokens
framed as Server-Sent Events, chopped into arbitrary 7-byte chunks, and
parsed back by a client that only buffers until a full frame arrives.

Docs: docs/en.md (Phase 14, Lesson 04). Standard library only, seeded.
Run:
    python3 phases/14-ai-inference/04-sampling-and-streaming/code/sampling_streaming.py
"""

from __future__ import annotations

import json
import math
import random

SEED = 42
# One fixed model output: logits over the candidate next tokens.
VOCAB = ["reads", "predicts", "writes", "always", "tokens", "."]
LOGITS = [2.4, 2.1, 1.2, 0.8, 0.0, -0.8]


def banner(n, title):
    print(f"\n== {n} · {title} ==")


def softmax_temp(logits, temperature=1.0):
    """softmax(logits / T). T<1 sharpens, T>1 flattens, T->0 is greedy."""
    scaled = [x / temperature for x in logits]
    peak = max(scaled)
    exps = [math.exp(x - peak) for x in scaled]
    total = sum(exps)
    return [e / total for e in exps]


def top_k(probs, k):
    """Keep only the k most probable tokens; renormalize the rest to 0."""
    keep = set(sorted(range(len(probs)), key=lambda i: probs[i],
                      reverse=True)[:k])
    out = [p if i in keep else 0.0 for i, p in enumerate(probs)]
    total = sum(out)
    return [p / total for p in out]


def top_p(probs, p):
    """Keep the smallest set of tokens whose probability mass >= p
    (the 'nucleus'); zero the rest and renormalize."""
    order = sorted(range(len(probs)), key=lambda i: probs[i], reverse=True)
    keep, mass = set(), 0.0
    for i in order:
        keep.add(i)
        mass += probs[i]
        if mass >= p:
            break
    out = [probs[i] if i in keep else 0.0 for i in range(len(probs))]
    total = sum(out)
    return [x / total for x in out]


def draw(probs, rng):
    r = rng.random()
    acc = 0.0
    for i, p in enumerate(probs):
        acc += p
        if r < acc:
            return i
    return len(probs) - 1


def show(label, probs):
    cells = "  ".join(f"{VOCAB[i]}={probs[i]:.2f}" for i in range(len(VOCAB))
                      if probs[i] > 0.001)
    print(f"  {label:<28} {cells}")


def main():
    print("Phase 14 · Lesson 04 · Sampling and Streaming Tokens")
    print("standard library only; one fixed logit vector, seeded draws")
    print(f"  logits: {dict(zip(VOCAB, LOGITS))}")

    banner(1, "TEMPERATURE: SAME LOGITS, FOUR SHAPES OF LUCK")
    for temp in (0.5, 1.0, 2.0):
        show(f"temperature={temp}", softmax_temp(LOGITS, temp))
    print("  T=0.5 doubles the gaps (reads dominates); T=2 halves them")
    print("  (even '.' becomes a real possibility). The model did not")
    print("  change -- only how flat the lottery is.")

    banner(2, "TOP-K AND TOP-P: CUT THE TAIL BEFORE DRAWING")
    base = softmax_temp(LOGITS, 1.0)
    show("top_k(k=2)", top_k(base, 2))
    show("top_p(p=0.80)", top_p(base, 0.80))
    show("top_p(p=0.95)", top_p(base, 0.95))
    print("  top-k fixes a count; top-p fixes a probability mass, so the")
    print("  candidate set shrinks when the model is confident and grows")
    print("  when it is not. Both delete the tail that produces nonsense")
    print("  tokens the model itself rated near-impossible.")

    banner(3, "SEEDED DRAWS: SAME RULE, DIFFERENT LOTTERY TICKETS")
    for label, probs in (("greedy (T->0)", None),
                         ("sample, T=1.0", base),
                         ("sample, T=0.5", softmax_temp(LOGITS, 0.5)),
                         ("sample, top_p=0.8", top_p(base, 0.8))):
        if probs is None:
            pick = VOCAB[max(range(len(LOGITS)), key=lambda i: LOGITS[i])]
            print(f"  {label:<20} -> {pick!r} every time")
        else:
            rng = random.Random(SEED)
            picks = [VOCAB[draw(probs, rng)] for _ in range(5)]
            print(f"  {label:<20} -> {picks}  (seed {SEED})")

    banner(4, "REPETITION PENALTY: GREEDY THAT REMEMBERS")
    def biased_pick(history, strength):
        # Frequency penalty: subtract strength once per prior occurrence
        # of the token (presence-only variants are offered by some APIs).
        adj = [logit - strength * history.count(VOCAB[i])
               for i, logit in enumerate(LOGITS)]
        return VOCAB[max(range(len(adj)), key=lambda i: adj[i])]
    history = []
    plain, penalized = [], []
    for _ in range(4):
        plain.append(biased_pick([], 0.0))
        pick = biased_pick(history, 1.0)
        penalized.append(pick)
        history.append(pick)
    print(f"  greedy, no memory:        {plain}  (Lesson 02's loop)")
    print(f"  greedy + frequency pen.:  {penalized}  (each prior use taxed 1.0)")
    print("  subtracting 1.0 per prior occurrence makes exact repeats lose")
    print("  their grip step by step. Crude, effective, widely offered.")

    banner(5, "STREAMING: TOKENS AS SERVER-SENT EVENTS, CHUNKS BE DAMNED")
    pieces = ["The", " model", " reads", " tokens", "."]
    frames = []
    for i, piece in enumerate(pieces):
        event = {"token": piece, "index": i}
        frames.append(f"data: {json.dumps(event)}\n\n".encode("utf-8"))
    wire = b"".join(frames)
    print(f"  {len(pieces)} tokens -> {len(frames)} SSE frames,"
          f" {len(wire)} bytes on the wire. First frame:")
    print(f"    {frames[0]!r}")
    # A network does not respect frame boundaries: deliver the byte
    # stream in 7-byte chunks and let the client buffer.
    chunks = [wire[i:i + 7] for i in range(0, len(wire), 7)]
    buffer, received = b"", []
    for chunk in chunks:
        buffer += chunk
        while b"\n\n" in buffer:
            frame, buffer = buffer.split(b"\n\n", 1)
            payload = frame.decode("utf-8").removeprefix("data: ")
            received.append(json.loads(payload)["token"])
    text = "".join(received)
    print(f"  delivered as {len(chunks)} chunks of <=7 bytes (frames split")
    print(f"  mid-line, mid-UTF8); client reassembled: {text!r}")
    print(f"  exact match with the token stream: {text == ''.join(pieces)}")
    print("  the rule: never parse a chunk, parse a FRAME. Buffer until")
    print("  the blank line, and a disconnect becomes 'last good token',")
    print("  not corrupted text.")


if __name__ == "__main__":
    main()
