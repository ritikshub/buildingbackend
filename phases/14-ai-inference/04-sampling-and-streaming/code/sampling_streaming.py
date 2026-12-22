"""
Sampling controls and SSE token streaming, built and measured.

Section 1: temperature, top-k, and top-p applied to one fixed logit
vector -- same model output, different picking rules, seeded draws. Section
4: a frequency penalty on greedy picks. Section 5: how often the unlikely
tail gets picked. Section 6: tokens framed as Server-Sent Events, chopped
into 7-byte chunks, and parsed back by a client that buffers until a full
frame arrives. Section 7: one emoji that is three tokens, and the server
bug it causes.

Docs: docs/en.md (Phase 14, Lesson 04). Standard library only, seeded.
Run:
    python3 phases/14-ai-inference/04-sampling-and-streaming/code/sampling_streaming.py
"""

from __future__ import annotations

import codecs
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

    banner(1, "TEMPERATURE: SAME LOGITS, THREE SHAPES OF LUCK")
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

    banner(4, "FREQUENCY PENALTY: GREEDY THAT REMEMBERS")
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
    print("  each use costs 1.0, so a repeat has to win by more every time.")

    banner(5, "HOW OFTEN DOES THE TAIL GET PICKED?")
    # A 50,000-token vocabulary has a long tail. Say the model gives 97%
    # to sensible tokens and spreads 3% over thousands of bad ones.
    for tail in (0.03, 0.01, 0.001):
        print(f"  tail holds {tail:>5.1%} -> chance a 200-token answer"
              f" contains at least one: {1 - (1 - tail) ** 200:.1%}")
    print("  every step is a fresh draw, so a small tail is nearly certain")
    print("  to be hit once in a long answer. That is the case for top-p.")

    banner(6, "STREAMING: TOKENS AS SERVER-SENT EVENTS, CHUNKS BE DAMNED")
    pieces = ["The", " model", " reads", " tokens", "."]
    frames = []
    for i, piece in enumerate(pieces):
        event = {"token": piece, "index": i}
        frames.append(f"data: {json.dumps(event)}\n\n".encode("utf-8"))
    frames.insert(2, b": ping\n\n")          # a comment: keeps the line open
    frames.append(b'data: {"finish_reason": "stop"}\n\n')
    wire = b"".join(frames)
    print(f"  {len(pieces)} tokens + 1 ping + 1 final event,"
          f" {len(wire)} bytes on the wire. First frame:")
    print(f"    {frames[0]!r}")
    # A network does not respect frame boundaries: deliver the byte
    # stream in 7-byte chunks and let the client buffer.
    chunks = [wire[i:i + 7] for i in range(0, len(wire), 7)]
    buffer, received, finished = b"", [], None
    for chunk in chunks:
        buffer += chunk
        while b"\n\n" in buffer:
            frame, buffer = buffer.split(b"\n\n", 1)
            if not frame.startswith(b"data: "):
                continue                       # ": ping" is only a comment
            event = json.loads(frame[len(b"data: "):])
            if "finish_reason" in event:
                finished = event["finish_reason"]
            else:
                received.append(event["token"])
    text = "".join(received)
    def careless_failures(pieces_of_wire):   # the bug: chunk == event
        bad = 0
        for chunk in pieces_of_wire:
            try:
                json.loads(chunk[6:] if chunk.startswith(b"data: ")
                           else chunk)
            except ValueError:
                bad += 1
        return f"{bad}/{len(pieces_of_wire)} fail"
    print("  parse every chunk as if it were an event:")
    print(f"    one event per chunk (your laptop):  "
          f"{careless_failures([f for f in frames if f[:1] != b':'])}")
    print(f"    chunks of 7 bytes (a bad network):  "
          f"{careless_failures(chunks)}")
    print(f"  buffer until the blank line, same 7-byte chunks:\n    {text!r}")
    print(f"  exact match with the token stream: {text == ''.join(pieces)}"
          f"   finish_reason: {finished!r}")
    print("  the rule: never parse a chunk, parse a FRAME. Buffer until")
    print("  the blank line, and a disconnect becomes 'last good token',")
    print("  not corrupted text.")

    banner(7, "ONE EMOJI, THREE TOKENS, AND A SERVER BUG")
    # The real SmolLM2 tokenizer splits this emoji into three tokens that
    # are not whole characters (Lesson 07 shows why).
    tokens = [b" pizza", b" \xf0\x9f", b"\x8d", b"\x95", b"!"]
    naive = "".join(t.decode("utf-8", "replace") for t in tokens)
    print(f"  token bytes:            {tokens}")
    print(f"  decode token by token:  {naive!r}")
    decoder = codecs.getincrementaldecoder("utf-8")()
    held = [decoder.decode(t) for t in tokens]
    print(f"  incremental decoder:    {held}")
    print(f"  joined:                 {''.join(held)!r}")
    print("  the fix is to send nothing until the character is complete.")


if __name__ == "__main__":
    main()
