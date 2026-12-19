"""
What inference is: text in, token IDs, one matrix of weights, and a loop.

Builds the smallest honest language model there is -- a counted bigram
model over a 13-word vocabulary -- then runs inference with it four
times: greedy from two prompts, and sampled twice with different seeds.
Every number printed in docs/en.md comes out of this run.

Docs: docs/en.md (Phase 14, Lesson 01). Standard library only, seeded,
self-terminating. Run:
    python3 phases/14-ai-inference/01-what-inference-is/code/toy_inference.py
"""

from __future__ import annotations

import math
import random
import re

SEED = 42

# The entire "training set": five sentences, 35 tokens. Training this toy
# model means counting which token follows which. A real model trains on
# trillions of tokens with gradient descent (not this lesson's subject);
# the point is that BOTH end up as one thing -- a matrix of numbers,
# the weights -- and inference only ever reads that matrix.
CORPUS = [
    "the model reads tokens .",
    "the model predicts the next token .",
    "inference predicts the next token .",
    "the model reads and predicts tokens .",
    "inference is predicting the next token again and again .",
]

TOKEN_RE = re.compile(r"[A-Za-z]+|[0-9]+|[^\sA-Za-z0-9]")


def tokenize(text: str) -> list[str]:
    """Split text into tokens: runs of letters, runs of digits, or one
    punctuation character. Real tokenizers (BPE and friends) split into
    sub-word pieces instead and can encode ANY text; this rule is the
    same idea at toy scale -- chop the string into pieces the model
    has an ID for."""
    return TOKEN_RE.findall(text)


def softmax(logits: list[float]) -> list[float]:
    """Turn scores ('logits') into probabilities that sum to 1.

    Subtract the max first so exp() never overflows; dividing by the
    sum afterwards cancels the shift exactly."""
    peak = max(logits)
    exps = [math.exp(x - peak) for x in logits]
    total = sum(exps)
    return [e / total for e in exps]


def banner(n: int, title: str) -> None:
    print(f"\n== {n} · {title} ==")


def main() -> None:
    print("Phase 14 · Lesson 01 · What Inference Is: From a Prompt to the Next Token")
    print("standard library only; the 'model' below is a 13x13 matrix of counted transitions")

    # ---- 1 · tokenize: text -> tokens -> integer IDs -------------------
    banner(1, "TOKENIZE: TEXT BECOMES INTEGERS BECOMES A VOCABULARY")
    demo = "Inference predicts the next token."
    demo_tokens = tokenize(demo)
    print(f"  text:    {demo!r}")
    print(f"  tokens:  {demo_tokens}")

    vocab: list[str] = []
    for sentence in CORPUS:
        for tok in tokenize(sentence):
            if tok not in vocab:
                vocab.append(tok)
    index = {tok: i for i, tok in enumerate(vocab)}
    size = len(vocab)
    print(f"  vocabulary ({size} tokens, in order of first appearance):")
    print(f"    {vocab}")
    print(f"  demo as IDs: {[index.get(t, -1) for t in demo_tokens]}"
          "   (-1 = not in this toy vocabulary; a real tokenizer never"
          " produces -1 -- it falls back to smaller pieces)")

    # ---- 2 · 'training': count transitions into a weight matrix -------
    banner(2, "TRAINING (TOY SCALE): COUNT WHAT FOLLOWS WHAT")
    counts = [[0] * size for _ in range(size)]
    total_tokens = 0
    for sentence in CORPUS:
        toks = tokenize(sentence)
        total_tokens += len(toks)
        for prev, nxt in zip(toks, toks[1:]):
            counts[index[prev]][index[nxt]] += 1
    nonzero = sum(1 for row in counts for c in row if c)
    print(f"  corpus: {len(CORPUS)} sentences, {total_tokens} tokens")
    print(f"  weights matrix: B x B = {size} x {size} = {size * size} numbers,"
          f" of which {nonzero} are non-zero")
    print("  row 'the' (what followed 'the', counted):")
    row_the = counts[index["the"]]
    print("   ", {vocab[i]: c for i, c in enumerate(row_the) if c})

    # Row-normalize: counts -> probabilities. The toy model's weights ARE
    # these probabilities. A real model's last layer instead emits raw
    # scores called logits, and softmax (section 3) converts them.
    probs: list[list[float]] = []
    for row in counts:
        total = sum(row)
        probs.append([c / total if total else 1.0 / size for c in row])

    # ---- 3 · one inference step, in full -------------------------------
    banner(3, "ONE INFERENCE STEP: ONE-HOT x MATRIX -> SCORES -> PROBABILITIES")
    current = "the"
    one_hot = [0.0] * size
    one_hot[index[current]] = 1.0
    multiplies = 0
    scores = []
    for j in range(size):            # every output score...
        acc = 0.0
        for i in range(size):        # ...is a dot product over the input
            acc += one_hot[i] * probs[i][j]
            multiplies += 1
        scores.append(acc)
    top = sorted(range(size), key=lambda i: scores[i], reverse=True)[:3]
    print(f"  current token: {current!r}  one-hot ID: {index[current]}")
    print(f"  dense multiply did {multiplies} multiplications"
          f" ({size} outputs x {size} inputs) -- and because the input is"
          " one-hot,")
    print("  12 of every 13 products were 0 x p. A real transformer feeds a")
    print("  dense embedding vector instead, so nothing is skipped: that")
    print("  waste is exactly why the bill in section 5 exists.")
    print("  top-3 next-token probabilities:")
    for i in top:
        print(f"    {vocab[i]!r:<12} {scores[i]:.3f}")

    ex = softmax([2.0, 1.0, 0.0])
    print(f"  softmax([2.0, 1.0, 0.0]) = {[round(x, 3) for x in ex]}"
          "  -- how a real model turns logits into these same probabilities")

    # ---- 4 · autoregressive generation ---------------------------------
    banner(4, "GENERATION: APPEND THE PICK, REPEAT (AUTOREGRESSION)")
    def generate(prompt: list[str], mode: str, seed: int = SEED,
                 max_new: int = 20, verbose: bool = False) -> list[str]:
        rng = random.Random(seed)
        out = list(prompt)
        for step in range(1, max_new + 1):
            last = out[-1]
            if last not in index:
                raise ValueError(
                    f"{last!r} is not in the toy vocabulary; real tokenizers"
                    " avoid this by splitting unknown words into pieces")
            row = probs[index[last]]
            if mode == "greedy":
                nxt = max(range(size), key=lambda i: row[i])
            else:
                draw = rng.random()
                acc = 0.0
                nxt = size - 1
                for i, p in enumerate(row):
                    acc += p
                    if draw < acc:
                        nxt = i
                        break
            if verbose:
                best = max(range(size), key=lambda i: row[i])
                print(f"    step {step:>2}: after {last!r:<12}"
                      f" top candidate {vocab[best]!r} p={row[best]:.2f}"
                      f" -> chose {vocab[nxt]!r}")
            out.append(vocab[nxt])
            if vocab[nxt] == ".":
                break
        return out

    print("  greedy (always pick the most probable next token):")
    greedy_the = generate(["the"], "greedy", verbose=True)
    print(f"  prompt 'the'       -> {' '.join(greedy_the)}")
    greedy_inf = generate(["inference"], "greedy")
    print(f"  prompt 'inference' -> {' '.join(greedy_inf)}")
    print("  sampled (draw from the probabilities, seeded):")
    sampled42 = generate(["the"], "sample", seed=42)
    print(f"  prompt 'the', seed 42 -> {' '.join(sampled42)}")
    sampled1 = generate(["the"], "sample", seed=1)
    print(f"  prompt 'the', seed 1  -> {' '.join(sampled1)}")
    print("  same weights, same prompt: greedy is deterministic, sampling")
    print("  is a lottery over the same probabilities. The model never")
    print("  changed -- only the picking rule did.")

    # ---- 5 · the bill: parameters, bytes, bandwidth --------------------
    banner(5, "THE BILL: WEIGHTS ARE BYTES, AND EVERY TOKEN READS THEM")
    print(f"  toy model: {size * size} parameters")
    print("  real models, parameters -> bytes held in memory:")
    print(f"    {'params':>10}  {'fp32 (4 B)':>12}  {'fp16 (2 B)':>12}  {'int8 (1 B)':>12}")
    for params in (10**9, 7 * 10**9, 70 * 10**9):
        cells = [params * b / 10**9 for b in (4, 2, 1)]
        print(f"    {params:>10,}  {cells[0]:>10.0f} GB  {cells[1]:>10.0f} GB"
              f"  {cells[2]:>10.0f} GB")
    # Generating one token means running the input through every weight
    # once, so every weight must be read from memory once per token.
    # Assumption stated, so you can swap in your own hardware: a memory
    # system that streams 100 GB/s (order of magnitude for a serious
    # GPU's memory bandwidth -- see Lesson 02 for why bandwidth, not
    # arithmetic, is the ceiling).
    bandwidth = 100e9  # bytes per second, stated assumption
    weights_7b_fp16 = 7e9 * 2
    seconds_per_token = weights_7b_fp16 / bandwidth
    print(f"  a 7B model in fp16 holds {weights_7b_fp16 / 1e9:.0f} GB of weights;")
    print(f"  generating 1 token reads (nearly) all of them once, so at an")
    print(f"  assumed {bandwidth / 1e9:.0f} GB/s of memory bandwidth one token")
    print(f"  takes at best {seconds_per_token:.2f} s -> at most"
          f" {1 / seconds_per_token:.0f} tokens/second,")
    print("  before any arithmetic, networking, or Python gets a say.")
    print("  That ceiling -- not model quality -- is what the rest of this")
    print("  phase attacks: batching, KV cache, quantization, serving.")


if __name__ == "__main__":
    main()
