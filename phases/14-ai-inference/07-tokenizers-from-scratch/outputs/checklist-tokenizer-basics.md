---
name: checklist-tokenizer-basics
description: BPE in plain words beside the toy run that shows it, plus the practical checks for any tokenizer that ships with a model: coverage, compression on your traffic, and billing consequences.
phase: 14
lesson: 07
---

# Checklist: Tokenizers, From Bytes to Bill

Run `code/bpe_tokenizer.py` first; every figure below is its output.

## Part A: the vocabulary, tied to the toy

- [ ] **Token**: a piece of text with an integer ID. Toy: `token` and
  `tokens` are single tokens after merges 5 and 8.
- [ ] **Byte-pair encoding (BPE)**: learn tokens by repeatedly merging
  the most frequent adjacent pair. Merge 1 here: `r`+`e` → `re`.
- [ ] **Byte-level start**: begin from the 256 byte values, so any
  UTF-8 text encodes (π = bytes 207, 128). No unknown-token failure.
- [ ] **Pretokenization**: regex-split first (words carry their leading
  space); merges never cross those boundaries.
- [ ] **Merge rank**: merges are an ordered list; encoding replays
  them in that order. The list *is* the tokenizer.
- [ ] **Vocabulary size**: byte alphabet + number of merges. Toy:
  23 + 10 = 33. Production: 32k–256k.

## Part B: checks before you trust a shipped tokenizer

- [ ] **Encode your worst text**: URLs, code, logs, emoji, your users'
  languages. Measure tokens per character/word on *your* traffic,
  toy result: 54 chars → 33 tokens with only 10 merges; production
  tokenizers beat that on English and lose ground on code/other
  languages. Billing per character without measuring this is fiction.
- [ ] **No [UNK] surprises**: byte-level BPE has none; older WordPiece
  tokenizers do. Check what your model's tokenizer does with an unseen
  string before launch.
- [ ] **Round-trip test**: decode(encode(x)) == x for a nasty corpus,
  whitespace runs, leading/trailing spaces, unicode. Lossy tokenizers
  corrupt silently.
- [ ] **Vocabulary vs steps**: bigger vocab = fewer decode steps and
  less KV cache, but a bigger embedding table (vocab × d_model) and
  thinner training for rare tokens. Ask which end of the dial your
  model sits on (32k vs 256k changes the memory bill by gigabytes).
- [ ] **Version pinning**: tokenizer files ship beside weights (Lesson
  08) and must match the model's training tokenizer exactly. A mismatched
  tokenizer degrades output without any error, pin hashes together.
- [ ] **Special tokens are contract**: chat template markers, stop
  tokens, and system-role tokens are tokens with reserved IDs. Treat
  them as API surface; user text must never be able to forge them
  (strip/escape at your gateway, Lesson 06).

---

**Sources:** merge counts, compression figures, and byte expansions
from `code/bpe_tokenizer.py`; pretokenization convention per GPT-style
byte-level BPE as implemented in production tokenizer libraries.
