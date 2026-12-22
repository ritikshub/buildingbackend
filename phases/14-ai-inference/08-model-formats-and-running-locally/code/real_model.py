"""
A real language model, run with nothing but the Python standard library.

Downloads SmolLM2-135M once (269 MB, Apache-2.0, from Hugging Face), checks
its SHA-256, and runs the full forward pass by hand: byte-level BPE,
safetensors parsing, rotary positions, grouped-query attention with a KV
cache, SwiGLU, softmax. No PyTorch, no numpy. Expect 1-2 seconds per token
and about 700 MB of RAM. The other Phase 14 lessons quote this script.

Docs: docs/en.md (Phase 14, Lesson 08). Standard library only.
Run (from the repo root; S=phases/14-ai-inference/08-model-formats-and-running-locally/code/real_model.py):
    python3 $S peek                                  # header only, 30 KB
    python3 $S next "The capital of France is"       # one step, top 5
    python3 $S generate "Once upon a time" -n 12     # greedy loop
    python3 $S tokens "strawberry"                   # tokenizer only
    python3 $S --help                                # attend, near, weights
"""

from __future__ import annotations

import argparse
import array
import hashlib
import json
import math
import mmap
import operator
import os
import random
import re
import struct
import time
import urllib.request
from pathlib import Path

REPO = "HuggingFaceTB/SmolLM2-135M"
REVISION = "93efa2f097d58c2a74874c7e644dbc9b0cee75a2"      # pinned commit
BASE = f"https://huggingface.co/{REPO}/resolve/{REVISION}/"
SHA256 = {
    "model.safetensors":
        "80521b40281d6ce74e35c9282c22539e75aa0ac8578892b2a59955ef78d55da1",
    "tokenizer.json":
        "9ca9acddb6525a194ec8ac7a87f24fbba7232a9a15ffa1af0c1224fcd888e47c",
    "config.json":
        "1d556eab73b69c7f11f64c557a2f9c6f440bd4c6b89bb2584a6b498c92603843",
}
CACHE = Path(os.environ.get("SMOL_DIR",
                            Path.home() / ".cache" / "smollm2-135m"))

# One dot product, 134 million times per token. Python 3.12+ has a C
# version (math.sumprod); older versions get the next fastest spelling.
if hasattr(math, "sumprod"):
    dot = math.sumprod
else:
    def dot(a, b, _mul=operator.mul):
        return sum(map(_mul, a, b))


# ---- files ---------------------------------------------------------------

def fetch(name):
    """Return the local path, downloading and hash-checking it once."""
    path = CACHE / name
    if path.exists():
        return path
    CACHE.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    digest = hashlib.sha256()
    print(f"downloading {name} to {CACHE} ...")
    with urllib.request.urlopen(BASE + name) as r, open(part, "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            digest.update(chunk)
            f.write(chunk)
    if digest.hexdigest() != SHA256[name]:
        part.unlink()
        raise SystemExit(f"{name}: SHA-256 mismatch, refusing to use it")
    part.rename(path)
    return path


def http_range(name, first, last):
    """Ask the server for bytes first..last only (RFC 9110, section 14)."""
    req = urllib.request.Request(BASE + name,
                                 headers={"Range": f"bytes={first}-{last}"})
    with urllib.request.urlopen(req) as r:
        return r.read(), r.status, r.headers.get("Content-Range")


def bf16_to_floats(raw):
    """bf16 is the TOP two bytes of an fp32, so widening is just padding:
    put each pair of bytes above two zero bytes and reread as fp32."""
    wide = bytearray(2 * len(raw))
    wide[2::4] = raw[0::2]
    wide[3::4] = raw[1::2]
    out = array.array("f")
    out.frombytes(bytes(wide))
    return out


# ---- tokenizer (Lesson 07's algorithm, 48,900 real merges) ---------------

class Tokenizer:
    PIECES = re.compile(r"'(?:s|t|re|ve|m|ll|d)| ?[^\W\d_]+|\d"
                        r"| ?(?:[^\s\w]|_)+|\s+(?!\S)|\s+")

    def __init__(self, path):
        model = json.loads(Path(path).read_text(encoding="utf-8"))["model"]
        self.vocab = model["vocab"]
        self.by_id = {i: t for t, i in self.vocab.items()}
        self.rank = {tuple(m.split(" ")): n
                     for n, m in enumerate(model["merges"])}
        # The file spells every byte as one printable character.
        printable = [*range(33, 127), *range(161, 173), *range(174, 256)]
        spare = (b for b in range(256) if b not in set(printable))
        self.char = {b: chr(b) for b in printable}
        self.char.update({b: chr(256 + n) for n, b in enumerate(spare)})
        self.byte = {c: b for b, c in self.char.items()}

    def encode(self, text):
        ids = []
        for word in self.PIECES.findall(text):
            parts = [self.char[b] for b in word.encode("utf-8")]
            while len(parts) > 1:
                pairs = list(zip(parts, parts[1:]))
                best = min(pairs, key=lambda p: self.rank.get(p, math.inf))
                if best not in self.rank:
                    break
                merged, i = [], 0
                while i < len(parts):
                    if tuple(parts[i:i + 2]) == best:
                        merged.append(best[0] + best[1])
                        i += 2
                    else:
                        merged.append(parts[i])
                        i += 1
                parts = merged
            ids.extend(self.vocab[p] for p in parts)
        return ids

    def raw(self, token_id):
        return bytes(self.byte[c] for c in self.by_id[token_id])

    def show(self, token_id):
        """Text if the bytes are whole characters, else the bytes."""
        raw = self.raw(token_id)
        try:
            return repr(raw.decode("utf-8"))
        except UnicodeDecodeError:
            return str(raw)

    def decode(self, ids):
        return b"".join(self.raw(i) for i in ids).decode("utf-8", "replace")


# ---- the model -----------------------------------------------------------

def softmax(scores):
    top = max(scores)
    exps = [math.exp(s - top) for s in scores]
    total = sum(exps)
    return [e / total for e in exps]


class Model:
    def __init__(self, weights_path, config_path, transform=None):
        self.cfg = json.loads(Path(config_path).read_text())
        self.head_dim = (self.cfg["hidden_size"]
                         // self.cfg["num_attention_heads"])
        half = self.head_dim // 2
        self.freqs = [self.cfg["rope_theta"] ** (-i / half)
                      for i in range(half)]
        self.w = {}
        with open(weights_path, "rb") as f, \
                mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            n = struct.unpack("<Q", mm[:8])[0]
            header = json.loads(mm[8:8 + n])
            header.pop("__metadata__", None)
            for name, info in header.items():
                lo, hi = info["data_offsets"]
                flat = bf16_to_floats(mm[8 + n + lo:8 + n + hi])
                if len(info["shape"]) == 1:
                    self.w[name] = flat
                    continue
                cols = info["shape"][1]
                rows = [flat[i:i + cols] for i in range(0, len(flat), cols)]
                self.w[name] = transform(rows) if transform else rows

    def new_cache(self):
        kv = self.cfg["num_key_value_heads"]
        return [([[] for _ in range(kv)], [[] for _ in range(kv)])
                for _ in range(self.cfg["num_hidden_layers"])]

    def norm(self, x, gain):
        """RMSNorm: divide by the root mean square, then a learned gain."""
        k = 1 / math.sqrt(dot(x, x) / len(x) + self.cfg["rms_norm_eps"])
        return [a * g * k for a, g in zip(x, gain)]

    def rotate(self, v, angles):
        """RoPE: turn each pair of numbers by an angle set by position."""
        half = len(v) // 2
        triples = list(zip(v[:half], v[half:], angles))
        return ([a * c - b * s for a, b, (c, s) in triples]
                + [b * c + a * s for a, b, (c, s) in triples])

    def step(self, token, cache, want_logits=True, watch=None):
        """Push ONE token through all layers, extending the KV cache."""
        cfg, w, hd = self.cfg, self.w, self.head_dim
        heads, kv_heads = cfg["num_attention_heads"], cfg["num_key_value_heads"]
        pos = len(cache[0][0][0])
        angles = [(math.cos(pos * f), math.sin(pos * f)) for f in self.freqs]
        x = list(w["model.embed_tokens.weight"][token])
        for layer in range(cfg["num_hidden_layers"]):
            p = f"model.layers.{layer}."
            # 1. attention: mix information in from earlier tokens
            h = self.norm(x, w[p + "input_layernorm.weight"])
            q = [dot(row, h) for row in w[p + "self_attn.q_proj.weight"]]
            k = [dot(row, h) for row in w[p + "self_attn.k_proj.weight"]]
            v = [dot(row, h) for row in w[p + "self_attn.v_proj.weight"]]
            keys, values = cache[layer]
            for g in range(kv_heads):
                keys[g].append(self.rotate(k[g * hd:(g + 1) * hd], angles))
                values[g].append(v[g * hd:(g + 1) * hd])
            mixed = []
            for i in range(heads):
                g = i * kv_heads // heads         # 3 query heads share 1 K/V
                qi = self.rotate(q[i * hd:(i + 1) * hd], angles)
                att = softmax([dot(qi, key) / math.sqrt(hd)
                               for key in keys[g]])
                if watch is not None:
                    watch[(layer, i)] = att
                mixed.extend(dot(att, col) for col in zip(*values[g]))
            x = [a + dot(row, mixed)
                 for a, row in zip(x, w[p + "self_attn.o_proj.weight"])]
            # 2. MLP: transform this token on its own (SwiGLU)
            h = self.norm(x, w[p + "post_attention_layernorm.weight"])
            gate = [dot(row, h) for row in w[p + "mlp.gate_proj.weight"]]
            up = [dot(row, h) for row in w[p + "mlp.up_proj.weight"]]
            hidden = [u * g / (1 + math.exp(-g)) for u, g in zip(up, gate)]
            x = [a + dot(row, hidden)
                 for a, row in zip(x, w[p + "mlp.down_proj.weight"])]
        if not want_logits:
            return None
        x = self.norm(x, w["model.norm.weight"])
        return [dot(row, x) for row in w["model.embed_tokens.weight"]]

    def prefill(self, ids, cache, watch=None):
        for t in ids[:-1]:
            self.step(t, cache, want_logits=False)
        return self.step(ids[-1], cache, watch=watch)


# ---- quantizers for Lesson 05 --------------------------------------------

def quantizer(bits, group):
    """Round to 2^(bits-1)-1 levels each side, one scale per `group`
    weights (0 = one per tensor, -1 = one per row), and widen back."""
    levels = 2 ** (bits - 1) - 1

    def squash(chunk, peak):
        if not peak:
            return chunk
        s = peak / levels
        return [round(v / s) * s for v in chunk]

    def transform(rows):
        whole = max(max(max(r), -min(r)) for r in rows)
        out = []
        for r in rows:
            size = len(r) if group <= 0 else group
            new = array.array("f")
            for i in range(0, len(r), size):
                chunk = r[i:i + size]
                peak = whole if group == 0 else max(max(chunk), -min(chunk))
                new.extend(squash(chunk, peak))
            out.append(new)
        return out
    return transform


# ---- commands ------------------------------------------------------------

def load(transform=None):
    paths = [fetch(n) for n in ("tokenizer.json", "model.safetensors",
                                "config.json")]
    start = time.perf_counter()
    tok, model = Tokenizer(paths[0]), Model(paths[1], paths[2], transform)
    print(f"loaded 134,515,008 weights in {time.perf_counter() - start:.1f} s")
    return tok, model


def print_top(tok, probs, k=5):
    order = sorted(range(len(probs)), key=probs.__getitem__, reverse=True)
    for i in order[:k]:
        print(f"  {tok.show(i):<14} {probs[i]:6.1%}  "
              + "#" * round(probs[i] * 40))


def cmd_peek(args):
    raw, status, where = http_range("model.safetensors", 0, 7)
    n = struct.unpack("<Q", raw)[0]
    total = int(where.split("/")[1])
    print(f"bytes 0-7 -> HTTP {status}, header is {n:,} bytes of a"
          f" {total:,}-byte file")
    raw, status, _ = http_range("model.safetensors", 8, 7 + n)
    header = json.loads(raw)
    header.pop("__metadata__", None)
    params = sum(math.prod(t["shape"]) for t in header.values())
    for name in list(header)[:5]:
        t = header[name]
        print(f"  {name:<42} {t['dtype']} {t['shape']}")
    print(f"  ... {len(header)} tensors, {params:,} parameters")
    print(f"check: 8 + {n:,} + {params:,} x 2 bytes = {8 + n + params * 2:,}")
    print(f"downloaded {8 + n:,} bytes, {(8 + n) / total:.3%} of the file")


def cmd_tokens(args):
    tok = Tokenizer(fetch("tokenizer.json"))
    for text in args.text:
        ids = tok.encode(text)
        assert tok.decode(ids) == text
        print(f"{text!r}\n  {len(text)} characters,"
              f" {len(text.encode())} bytes, {len(ids)} tokens")
        print("  " + " ".join(f"{tok.show(i)}:{i}" for i in ids))


def cmd_next(args):
    transform = None
    if args.bits:
        transform = quantizer(args.bits, args.group)
        print(f"weights rounded to int{args.bits}, one scale per "
              + {0: "tensor", -1: "row"}.get(args.group,
                                             f"{args.group} weights"))
    tok, model = load(transform)
    print(f"{args.text!r}")
    print_top(tok, softmax(model.prefill(tok.encode(args.text),
                                         model.new_cache())))


def cmd_attend(args):
    tok, model = load()
    ids = tok.encode(args.text)
    watch = {}
    probs = softmax(model.prefill(ids, model.new_cache(), watch))
    print_top(tok, probs, 3)
    target = max(i for i, t in enumerate(ids[:-1])
                 if tok.decode([t]).strip() == args.word)
    ranked = sorted(watch, key=lambda h: watch[h][target], reverse=True)
    print(f"heads looking hardest at {args.word!r} (token {target}):")
    for layer, head in ranked[:3]:
        row = watch[(layer, head)]
        print(f"  layer {layer}, head {head}: "
              + " ".join(f"{tok.decode([t]).strip()}={a:.2f}"
                         for t, a in zip(ids, row) if a >= 0.05))


def cmd_generate(args):
    tok, model = load()
    ids = tok.encode(args.text)
    rng = random.Random(args.seed)
    cache = model.new_cache()
    start = time.perf_counter()
    logits = model.prefill(ids, cache)
    first = time.perf_counter() - start
    out, passes, clock = [], len(ids), time.perf_counter()
    while True:
        if args.temperature == 0:
            nxt = max(range(len(logits)), key=logits.__getitem__)
        else:
            probs = softmax([z / args.temperature for z in logits])
            nxt = rng.choices(range(len(probs)), probs)[0]
        out.append(nxt)
        if len(out) == args.n or nxt == 0:        # 0 = <|endoftext|>
            break
        if args.no_cache:                         # Lesson 02's way: redo it
            logits = model.prefill(ids + out, model.new_cache())
            passes += len(ids) + len(out)
        else:
            logits = model.step(nxt, cache)
            passes += 1
    took = time.perf_counter() - clock
    print(args.text + tok.decode(out))
    print(f"prompt {len(ids)} tokens, first token after {first:.1f} s; "
          f"{len(out) - 1} more in {took:.1f} s; "
          f"{passes} token-passes through the model")


def read_matrix(name):
    """Read ONE matrix out of the file, leaving the rest on disk."""
    with open(fetch("model.safetensors"), "rb") as f:
        n = struct.unpack("<Q", f.read(8))[0]
        info = json.loads(f.read(n))[name]
        lo, hi = info["data_offsets"]
        f.seek(8 + n + lo)
        flat = bf16_to_floats(f.read(hi - lo))
    cols = info["shape"][1]
    return [flat[i:i + cols] for i in range(0, len(flat), cols)]


def cmd_weights(args):
    """How spiky is a real matrix, and what does int4 do to it?"""
    rows = read_matrix(args.name)
    flat = [v for r in rows for v in r]
    size = sorted(map(abs, flat))
    print(f"{args.name}: {len(rows)} x {len(rows[0])}")
    print(f"  median |w| = {size[len(size) // 2]:.3f}, largest = "
          f"{size[-1]:.3f}, {size[-1] / size[len(size) // 2]:.0f}x the median")
    power = math.sqrt(dot(flat, flat))
    for label, group in (("tensor", 0), ("row", -1), ("32 weights", 32)):
        new = [v for r in quantizer(4, group)(rows) for v in r]
        err = math.sqrt(sum((a - b) ** 2 for a, b in zip(flat, new)))
        print(f"  int4, one scale per {label:<11} relative error"
              f" {err / power:.3f}")


def cmd_near(args):
    """Nearest rows of the real embedding table by cosine similarity."""
    tok = Tokenizer(fetch("tokenizer.json"))
    rows = read_matrix("model.embed_tokens.weight")
    lens = [math.sqrt(dot(r, r)) or 1.0 for r in rows]
    for word in args.text:
        ids = tok.encode(word)
        if len(ids) != 1:
            print(f"{word!r} is {len(ids)} tokens, need exactly 1")
            continue
        me = ids[0]
        start = time.perf_counter()
        sims = [dot(r, rows[me]) / (n_ * lens[me])
                for r, n_ in zip(rows, lens)]
        ms = (time.perf_counter() - start) * 1000
        best = sorted(range(len(sims)), key=sims.__getitem__, reverse=True)
        print(f"{word!r} -> " + ", ".join(
            f"{tok.show(i)} {sims[i]:.2f}" for i in best[1:7])
            + f"   ({len(rows):,} vectors scanned in {ms:.0f} ms)")


def main():
    ap = argparse.ArgumentParser(description="SmolLM2-135M in stdlib Python")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("peek").set_defaults(run=cmd_peek)
    p = sub.add_parser("tokens")
    p.add_argument("text", nargs="+")
    p.set_defaults(run=cmd_tokens)
    p = sub.add_parser("next")
    p.add_argument("text")
    p.add_argument("--bits", type=int, default=0, choices=(0, 3, 4, 8))
    p.add_argument("--group", type=int, default=32,
                   help="weights per scale; 0 = per tensor, -1 = per row")
    p.set_defaults(run=cmd_next)
    p = sub.add_parser("attend")
    p.add_argument("text")
    p.add_argument("word")
    p.set_defaults(run=cmd_attend)
    p = sub.add_parser("generate")
    p.add_argument("text")
    p.add_argument("-n", type=int, default=12)
    p.add_argument("--temperature", type=float, default=0.0)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--no-cache", action="store_true")
    p.set_defaults(run=cmd_generate)
    p = sub.add_parser("near")
    p.add_argument("text", nargs="+")
    p.set_defaults(run=cmd_near)
    p = sub.add_parser("weights")
    p.add_argument("name", nargs="?",
                   default="model.layers.0.self_attn.q_proj.weight")
    p.set_defaults(run=cmd_weights)
    args = ap.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
