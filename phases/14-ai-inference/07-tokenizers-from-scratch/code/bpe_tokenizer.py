"""
Byte-pair encoding (BPE): learn a tokenizer from text, then use it.

Starts from the 256 possible bytes, repeatedly glues the most frequent
neighbouring pair into a new token, and records the merges in order.
Encoding replays those merges; decoding just joins bytes. Because every
byte is already a token, any text in any language can be encoded.

Docs: docs/en.md (Phase 14, Lesson 07). Standard library only.
Run:
    python3 phases/14-ai-inference/07-tokenizers-from-scratch/code/bpe_tokenizer.py
"""

from __future__ import annotations

import re
from collections import Counter

CORPUS = """
the model reads tokens and predicts the next token.
inference is predicting the next token again and again.
the tokenizer reads text and predicts tokens.
tokens are not words and words are not tokens.
the model reads the text and the tokens follow.
""".strip()

# Cut text into chunks first; merges never cross a chunk. A space sticks
# to the word AFTER it, which is why real tokens look like ' the'.
CHUNK_RE = re.compile(r" ?\w+| ?[^\w\s]+|\s+")


def merge(ids, pair, new_id):
    """Replace every neighbouring `pair` in ids with new_id."""
    out, i = [], 0
    while i < len(ids):
        if i + 1 < len(ids) and (ids[i], ids[i + 1]) == pair:
            out.append(new_id)
            i += 2
        else:
            out.append(ids[i])
            i += 1
    return out


def train(text, merges_wanted):
    """Return ({pair: new_id} in learned order, {id: bytes}, counts)."""
    chunks = Counter(CHUNK_RE.findall(text))
    pieces = {c: list(c.encode("utf-8")) for c in chunks}
    vocab = {i: bytes([i]) for i in range(256)}
    merges, counts = {}, []
    for new_id in range(256, 256 + merges_wanted):
        pairs = Counter()
        for chunk, times in chunks.items():
            for pair in zip(pieces[chunk], pieces[chunk][1:]):
                pairs[pair] += times
        if not pairs:
            break
        # Highest count wins; ties go to the smaller pair, so training
        # is repeatable on every machine.
        best = min(pairs, key=lambda p: (-pairs[p], p))
        merges[best] = new_id
        counts.append(pairs[best])
        vocab[new_id] = vocab[best[0]] + vocab[best[1]]
        for chunk in pieces:
            pieces[chunk] = merge(pieces[chunk], best, new_id)
    return merges, vocab, counts


def encode(text, merges):
    ids = []
    for chunk in CHUNK_RE.findall(text):
        part = list(chunk.encode("utf-8"))
        while len(part) > 1:
            # Of the pairs present, apply the one that was learned first.
            pair = min(zip(part, part[1:]),
                       key=lambda p: merges.get(p, float("inf")))
            if pair not in merges:
                break
            part = merge(part, pair, merges[pair])
        ids.extend(part)
    return ids


def decode(ids, vocab):
    return b"".join(vocab[i] for i in ids).decode("utf-8", "replace")


def show(ids, vocab):
    return "|".join(vocab[i].decode("utf-8", "backslashreplace")
                    for i in ids)


def banner(n, title):
    print(f"\n== {n} · {title} ==")


def main():
    print("Phase 14 · Lesson 07 · Tokenizers from Scratch (BPE)")
    print(f"standard library only; trained on 5 sentences,"
          f" {len(CORPUS.encode())} bytes")
    merges, vocab, counts = train(CORPUS, 40)

    banner(1, "TRAINING: GLUE THE MOST COMMON PAIR, REPEAT")
    for rank, ((a, b), new_id) in enumerate(merges.items()):
        if rank < 12:
            print(f"  merge {rank + 1:>2}: {show([a], vocab)!r:>8} +"
                  f" {show([b], vocab)!r:<7}-> id {new_id}"
                  f" {show([new_id], vocab)!r:<10} seen {counts[rank]} times")
    print(f"  ... {len(merges)} merges, so the vocabulary is"
          f" 256 bytes + {len(merges)} = {256 + len(merges)} tokens")

    banner(2, "ENCODE: REPLAY THE MERGES")
    for text in ("the tokens", "tokenization", "Token", "नमस्ते", "🍕"):
        ids = encode(text, merges)
        ok = decode(ids, vocab) == text
        print(f"  {text!r:<15} {len(text):>2} chars {len(text.encode()):>2}"
              f" bytes -> {len(ids):>2} tokens  {show(ids, vocab)}"
              f"   round trip {'ok' if ok else 'BROKEN'}")

    banner(3, "MORE MERGES, FEWER TOKENS, UNTIL THE CORPUS RUNS OUT")
    known = "the tokenizer reads tokens and predicts the next token."
    fresh = "your invoice for the month of March is ready to download."
    print(f"  {'merges':>7} {'seen-style text':>16} {'new text':>9}")
    for n in (0, 10, 40, 200):
        m, _, _ = train(CORPUS, n)
        print(f"  {len(m):>7} {len(encode(known, m)):>16}"
              f" {len(encode(fresh, m)):>9}")
    print(f"  both texts are about the same length ({len(known)} and"
          f" {len(fresh)} bytes). Merges only")
    print("  help text that looks like the training text.")

    banner(4, "THE SPACE BELONGS TO THE NEXT WORD")
    for text in ("the token", "the token "):
        ids = encode(text, merges)
        print(f"  {text!r:<12} -> {ids}  {show(ids, vocab)!r}")
    print("  a trailing space becomes a token of its own. The model almost")
    print("  never saw that in training, where spaces open the next word.")


if __name__ == "__main__":
    main()
