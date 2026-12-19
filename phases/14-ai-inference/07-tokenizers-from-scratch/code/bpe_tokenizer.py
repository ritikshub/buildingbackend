"""
Byte-pair encoding (BPE): train a tokenizer by merging frequent pairs.

Starts from single characters (bytes), repeatedly merges the most
frequent adjacent pair into a new token, and records the merges in
order. Encoding then replays those merges. Byte-level start means ANY
text is encodable -- unseen words fall back to smaller pieces, never
to an unknown-token error.

Docs: docs/en.md (Phase 14, Lesson 07). Standard library only, seeded.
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

# Pretokenization: keep words (with their leading space) together, so
# merges never cross word boundaries -- a space belongs to the word
# that follows it, the convention GPT-style tokenizers use.
WORD_RE = re.compile(r"\S+|\s+")
MERGES_TO_LEARN = 10


def train_bpe(text, merges_wanted):
    words = Counter(WORD_RE.findall(text))
    # Each word starts as its characters (bytes at production scale).
    splits = {w: list(w) for w in words}
    merges = []
    for _ in range(merges_wanted):
        pair_counts = Counter()
        for word, pieces_count in words.items():
            pieces = splits[word]
            for pair in zip(pieces, pieces[1:]):
                pair_counts[pair] += pieces_count
        if not pair_counts:
            break
        best = max(pair_counts, key=lambda p: (pair_counts[p], p))
        merges.append((best, pair_counts[best]))
        merged = "".join(best)
        for word in splits:
            pieces = splits[word]
            out, i = [], 0
            while i < len(pieces):
                if i + 1 < len(pieces) and (pieces[i], pieces[i + 1]) == best:
                    out.append(merged)
                    i += 2
                else:
                    out.append(pieces[i])
                    i += 1
            splits[word] = out
    return splits, merges


def encode(word, merges):
    pieces = list(word)
    for (a, b), _count in merges:      # replay merges in learned order
        out, i = [], 0
        while i < len(pieces):
            if i + 1 < len(pieces) and pieces[i] == a and pieces[i + 1] == b:
                out.append(a + b)
                i += 2
            else:
                out.append(pieces[i])
                i += 1
        pieces = out
    return pieces


def banner(n, title):
    print(f"\n== {n} · {title} ==")


def main():
    print("Phase 14 · Lesson 07 · Tokenizers from Scratch (BPE)")
    print("standard library only; merges learned from a 5-sentence corpus")
    words = WORD_RE.findall(CORPUS)
    print(f"  corpus: {len(CORPUS)} chars, {len(words)} pretokenized pieces,"
          f" {len(set(words))} distinct")

    splits, merges = train_bpe(CORPUS, MERGES_TO_LEARN)

    banner(1, "TRAINING: MERGE THE MOST FREQUENT PAIR, REPEAT")
    alphabet = sorted({c for w in splits for c in w})
    print(f"  starting alphabet: {len(alphabet)} single characters")
    for rank, ((a, b), count) in enumerate(merges, 1):
        print(f"    merge {rank:>2}: {a!r} + {b!r} -> {a + b!r}"
              f"   (count {count})")
    print(f"  vocabulary size = alphabet + merges ="
          f" {len(alphabet)} + {len(merges)} = {len(alphabet) + len(merges)}"
          " tokens (toy scale; production vocabularies: 32k-256k)")

    banner(2, "ENCODING: REPLAY THE MERGES, IN ORDER")
    for demo in (" the", " tokens", " model", " predicts"):
        print(f"  {demo!r:<12} -> {encode(demo, merges)}")
    unseen = " inference"
    print(f"  unseen-ish {unseen!r} -> {encode(unseen, merges)}"
          "  (falls back to smaller pieces, never fails)")

    banner(3, "WHY BYTES AT THE BOTTOM: NOTHING IS UNENCODABLE")
    sample = "π ≈ 3.14, inference!"
    byte_pieces = [b for b in sample.encode("utf-8")]
    print(f"  {sample!r} as UTF-8 bytes: {byte_pieces}")
    print(f"  {len(sample)} characters -> {len(byte_pieces)} bytes."
          " Production BPE starts here: every byte value 0-255 is a")
    print("  guaranteed token, so any text in any language, emoji")
    print("  included, encodes to *something* -- then merges shorten")
    print("  the common cases. A word-level tokenizer has no such floor.")

    banner(4, "THE TRADE-OFF IN ONE CORNER:")
    text = "the tokenizer reads tokens and predicts the next token"
    # Encode the whole sentence word-piece by word-piece (pretokenized).
    per_word = [encode(w, merges) for w in WORD_RE.findall(text)]
    flat = [p for wp in per_word for p in wp]
    print(f"  {text!r}")
    print(f"  as characters: {len(text)} symbols")
    print(f"  as BPE tokens (10 toy merges): {len(flat)} tokens {flat}")
    print("  every token saved is one inference step not run (Lesson 01)")
    print("  and one KV-cache slot not filled (Lesson 03): a bigger")
    print("  vocabulary literally shortens generation. The costs move")
    print("  elsewhere -- a bigger embedding table, and rarer tokens")
    print("  the model sees less training data for.")


if __name__ == "__main__":
    main()
