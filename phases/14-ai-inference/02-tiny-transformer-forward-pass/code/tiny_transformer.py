"""
A tiny transformer forward pass, built from lists and loops.

Section 1 does attention by hand: two-number vectors chosen so that you
can check every step with a pencil. Sections 2-5 run a whole layer. One layer, d_model=8, vocabulary of 12 tokens. Every matrix is seeded
random numbers -- real weights are TRAINED, ours are not, so the output
words are gibberish. The mechanics are identical to production: embed,
project to Q/K/V, scaled dot-product attention, residual + layernorm,
MLP, logits from the last position, softmax. Nothing is cached, so
generation re-runs the whole forward pass every step (that waste is
Lesson 03's subject).

Docs: docs/en.md (Phase 14, Lesson 02). Standard library only, seeded.
Run:
    python3 phases/14-ai-inference/02-tiny-transformer-forward-pass/code/tiny_transformer.py
"""

from __future__ import annotations

import math
import random

SEED = 11
VOCAB = ["the", "model", "reads", "tokens", "and", "predicts",
         "next", "token", "inference", "is", "always", "."]
D = 8          # d_model: width of every token's vector
HIDDEN = 16    # MLP expansion width
MAXLEN = 16    # positions we have embedding rows for


def matmul(a, b):
    """(n x k) @ (k x m) -> (n x m), three nested loops, no shortcuts."""
    n, k, m = len(a), len(b), len(b[0])
    out = [[0.0] * m for _ in range(n)]
    for i in range(n):
        for t in range(k):
            ait = a[i][t]
            if ait == 0.0:
                continue
            for j in range(m):
                out[i][j] += ait * b[t][j]
    return out


def softmax(row):
    peak = max(row)
    exps = [math.exp(x - peak) for x in row]
    total = sum(exps)
    return [e / total for e in exps]


def layernorm(vec, eps=1e-5):
    """Center to mean 0, scale to variance 1 (no learned gain/shift)."""
    mean = sum(vec) / len(vec)
    var = sum((x - mean) ** 2 for x in vec) / len(vec)
    scale = 1.0 / math.sqrt(var + eps)
    return [(x - mean) * scale for x in vec]


def banner(n, title):
    print(f"\n== {n} · {title} ==")


class TinyTransformer:
    def __init__(self, seed=SEED):
        rng = random.Random(seed)
        g = lambda: rng.gauss(0, 0.6)
        self.embed = [[g() for _ in range(D)] for _ in VOCAB]
        self.pos = [[g() for _ in range(D)] for _ in range(MAXLEN)]
        self.Wq = [[g() for _ in range(D)] for _ in range(D)]
        self.Wk = [[g() for _ in range(D)] for _ in range(D)]
        self.Wv = [[g() for _ in range(D)] for _ in range(D)]
        self.Wo = [[g() for _ in range(D)] for _ in range(D)]
        self.W1 = [[g() for _ in range(HIDDEN)] for _ in range(D)]
        self.W2 = [[g() for _ in range(D)] for _ in range(HIDDEN)]

    def n_params(self):
        mats = [self.embed, self.pos, self.Wq, self.Wk, self.Wv, self.Wo,
                self.W1, self.W2]
        return sum(len(m) * len(m[0]) for m in mats)

    def forward(self, ids):
        """(ids) -> dict of every intermediate, last-position probs last."""
        # 1. Token embedding + position embedding, elementwise.
        x = [[self.embed[tok][j] + self.pos[i][j] for j in range(D)]
             for i, tok in enumerate(ids)]
        # 2. Project every position to a query, key, value vector.
        q, k, v = matmul(x, self.Wq), matmul(x, self.Wk), matmul(x, self.Wv)
        # 3. Attention: scores = QK^T / sqrt(d), softmax per row.
        #    Causal mask: position i may only attend to positions j <= i.
        #    Without it, prefill would peek at future tokens that do not
        #    exist yet during generation. -1e9 soft-maxes to ~0.
        n = len(ids)
        scores = [[(sum(q[i][t] * k[j][t] for t in range(D)) / math.sqrt(D)
                    if j <= i else -1e9)
                   for j in range(n)] for i in range(n)]
        weights = [softmax(row) for row in scores]
        attended = matmul(weights, v)
        # 4. Output projection, residual add, layernorm.
        projected = matmul(attended, self.Wo)
        h1 = [layernorm([x[i][j] + projected[i][j] for j in range(D)])
              for i in range(n)]
        # 5. MLP per position: expand to HIDDEN, ReLU, back to D.
        def mlp(row):
            hidden = [max(0.0, sum(row[t] * self.W1[t][j] for t in range(D)))
                      for j in range(HIDDEN)]
            return [sum(hidden[t] * self.W2[t][j] for t in range(HIDDEN))
                    for j in range(D)]
        h2 = [layernorm([h1[i][j] + mlp(h1[i])[j] for j in range(D)])
              for i in range(n)]
        # 6. Logits for the LAST position only, tied to the embedding:
        #    score(token t) = h_last . embed[t]. Softmax -> probabilities.
        last = h2[-1]
        logits = [sum(last[t] * self.embed[v][t] for t in range(D))
                  for v in range(len(VOCAB))]
        return {"x": x, "scores": scores, "weights": weights,
                "h_last": last, "logits": logits, "probs": softmax(logits)}


def fmt_row(vals, width=7):
    return "[" + " ".join(f"{v:>{width}.2f}" for v in vals) + "]"


def attention_by_hand():
    """'Asha ordered tea. Ravi ordered coffee. Asha ordered ...'

    We pick the vectors instead of training them, so the match is
    visible: a drink's KEY says whose it is, the QUERY says whose drink
    we want, and the VALUE says which drink it was.
    """
    owner = {"Asha": [1, 0], "Ravi": [0, 1]}
    memory = [("tea", owner["Asha"], [1, 0]),       # word, key, value
              ("coffee", owner["Ravi"], [0, 1])]
    drinks = ["tea", "coffee"]
    print("  text: Asha ordered tea. Ravi ordered coffee. Asha ordered ...")
    print("  bigram (Lesson 01) after 'ordered': tea 1 time, coffee 1 time"
          " -> 50% / 50%")
    for person in ("Asha", "Ravi"):
        query = [3 * v for v in owner[person]]      # 3 = how sure we are
        scores = [sum(a * b for a, b in zip(query, key))
                  for _, key, _ in memory]
        scaled = [s / math.sqrt(2) for s in scores]
        weights = softmax(scaled)
        mix = [sum(w * val[j] for w, (_, _, val) in zip(weights, memory))
               for j in range(2)]
        print(f"  query for {person}: {query}")
        for (word, key, _), s, sc, w in zip(memory, scores, scaled, weights):
            print(f"    . key of {word:<7}{key} = {s}   / sqrt(2) = {sc:.2f}"
                  f"   softmax = {w:.3f}")
        print(f"    mix of values = {[round(v, 3) for v in mix]}"
              f"  -> {drinks[mix.index(max(mix))]!r}")


def main():
    print("Phase 14 · Lesson 02 · A Tiny Transformer Forward Pass")
    print(f"standard library only; 1 layer, d_model={D}, vocab={len(VOCAB)}, seeded")
    model = TinyTransformer()
    print(f"parameters: {model.n_params()} numbers (embeddings, Q/K/V/O, MLP)")

    prompt = ["the", "model", "reads"]
    ids = [VOCAB.index(w) for w in prompt]
    out = model.forward(ids)

    banner(1, "ATTENTION BY HAND: WHO ORDERED WHAT?")
    attention_by_hand()

    banner(2, "EMBED: TOKEN VECTOR + POSITION VECTOR")
    print(f"  prompt tokens: {prompt}  ids: {ids}")
    print(f"  x[0] (token 'the' at position 0) = {fmt_row(out['x'][0])}")
    print("  every position starts as a length-8 vector; position is added,")
    print("  not concatenated, so the vector still has length 8.")

    banner(3, "ATTENTION: EACH POSITION WEIGHS EVERY OTHER POSITION")
    print("  attention weights (rows sum to 1):")
    for tok, row in zip(prompt, out["weights"]):
        print(f"    {tok:<8} {fmt_row(row)}   <- reading {tok!r}, weights on {prompt}")
    print("  row i = how much position i listens to each position j, from")
    print("  softmax(QK^T / sqrt(d)). The matrix is n x n: at n=3 it is 3x3;")
    print("  the cost of this matrix grows with the SQUARE of context length.")

    banner(4, "LAST POSITION -> LOGITS -> PROBABILITIES")
    order = sorted(range(len(VOCAB)), key=lambda i: out["probs"][i],
                   reverse=True)
    for i in order[:5]:
        print(f"    {VOCAB[i]!r:<12} logit {out['logits'][i]:>6.2f}"
              f"   p={out['probs'][i]:.3f}")
    print("  top-5 of 12. The weights are random, so the words are noise --")
    print("  training is what would make 'predicts'/'reads' win here.")

    banner(5, "GENERATION, NAIVE: RE-RUN EVERYTHING PER TOKEN (NO CACHE)")
    seq = list(ids)
    for step in range(1, 7):
        probs = model.forward(seq)["probs"]
        nxt = max(range(len(VOCAB)), key=lambda i: probs[i])
        seq.append(nxt)
        words = " ".join(VOCAB[i] for i in seq)
        print(f"  step {step}: forward over {len(seq) - 1} tokens -> "
              f"{VOCAB[nxt]!r:<10} (p={probs[nxt]:.2f})   text so far: {words}")
        if VOCAB[nxt] == ".":
            break
    print("  each step re-embedded and re-attended ALL previous tokens.")
    print("  Lesson 03 caches the K/V vectors so a step only computes the")
    print("  new token -- same probabilities, a fraction of the work.")

    banner(6, "THE CAUSAL MASK, PROVED: ADDING WORDS CANNOT CHANGE THE PAST")
    short = model.forward(ids)["weights"]
    longer = model.forward(ids + [VOCAB.index("tokens")])["weights"]
    same = all(abs(a - b) < 1e-12 for ra, rb in zip(short, longer)
               for a, b in zip(ra, rb))
    print("  attention rows for 'the model reads', alone and with one more")
    print(f"  word appended: identical = {same}. This is what makes the")
    print("  cache in Lesson 03 exact rather than an approximation.")


if __name__ == "__main__":
    main()
