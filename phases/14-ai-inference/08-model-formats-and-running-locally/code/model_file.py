"""
A model file, from bytes up: safetensors-style header + raw tensors.

Writes two tiny fp16 tensors ("embed" 6x4, "head" 4x6) to a real file
in the safetensors layout -- 8-byte little-endian header length, a JSON
header mapping tensor names to dtype/shape/data_offsets, then the raw
tensor bytes -- and reads them back through mmap, touching only the
bytes of the tensor it actually uses. Then runs a toy next-token step
with the loaded weights, and shows why pickle checkpoints were dropped.
real_model.py, next to this file, does the same with a real model.

Docs: docs/en.md (Phase 14, Lesson 08). Standard library only.
Run:
    python3 phases/14-ai-inference/08-model-formats-and-running-locally/code/model_file.py
"""

from __future__ import annotations

import json
import math
import mmap
import pickle
import random
import struct
import tempfile
from pathlib import Path

VOCAB = ["the", "model", "reads", "tokens", "next", "."]
D = 4


def banner(n, title):
    print(f"\n== {n} · {title} ==")


def pack_f16(values):
    return struct.pack(f"<{len(values)}e", *values)


def unpack_f16(raw):
    return list(struct.unpack(f"<{len(raw) // 2}e", raw))


def write_model_file(path, tensors):
    """tensors: {name: (shape, flat_values)} -> safetensors layout."""
    header = {"__metadata__": {"format": "toy-1.0 (safetensors layout)"}}
    offset = 0
    blobs = []
    for name, (shape, values) in tensors.items():
        raw = pack_f16(values)
        header[name] = {"dtype": "F16", "shape": shape,
                        "data_offsets": [offset, offset + len(raw)]}
        offset += len(raw)
        blobs.append(raw)
    header_bytes = json.dumps(header).encode("utf-8")
    with open(path, "wb") as f:
        f.write(struct.pack("<Q", len(header_bytes)))
        f.write(header_bytes)
        for blob in blobs:
            f.write(blob)
    return header_bytes


def check(info, data_bytes):
    """Validate one F16 header entry before trusting its offsets."""
    lo, hi = info["data_offsets"]
    if not 0 <= lo <= hi <= data_bytes:
        return "REJECTED: offsets outside the data section"
    if math.prod(info["shape"]) * 2 != hi - lo:
        return "REJECTED: shape x 2 bytes is not the slice length"
    return "ok"


class Booby:
    """A 'checkpoint' whose bytes tell pickle to CALL something on load.
    Here it is print(); an attacker would pick os.system."""

    def __reduce__(self):
        return (print, ("  >>> this line was printed by the FILE,"
                        " while it was being loaded",))


def main():
    print("Phase 14 · Lesson 08 · Model Formats and Running Locally")
    print("standard library only; a real file, written then mmap-read")
    rng = random.Random(5)
    embed = [rng.gauss(0, 0.8) for _ in range(6 * D)]
    head = [rng.gauss(0, 0.8) for _ in range(D * 6)]
    tensors = {
        "embed": ([6, D], embed),
        "head": ([D, 6], head),
    }

    banner(1, "WRITE: 8-BYTE LENGTH + JSON HEADER + RAW FP16 BYTES")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "toy-model.safetensors"
        header_bytes = write_model_file(path, tensors)
        total = path.stat().st_size
        data_bytes = total - 8 - len(header_bytes)
        print(f"  file size: {total} bytes = 8 (length prefix) +"
              f" {len(header_bytes)} (JSON header) + {data_bytes} (tensor data)")
        print(f"  header is {len(header_bytes) / total:.0%} of this toy file;"
              " in a 4 GB real model the same JSON is tens of KB -- the")
        print("  data section IS the file, which is why mmap (next) matters.")

        banner(2, "READ WITH MMAP: TOUCH ONLY THE BYTES YOU USE")
        accessed = []
        with open(path, "rb") as f:
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                hlen = struct.unpack("<Q", mm[:8])[0]
                header = json.loads(mm[8:8 + hlen])
                base = 8 + hlen
                print(f"  header parsed from mmap: {list(header)}")
                def load(name):
                    info = header[name]
                    lo, hi = info["data_offsets"]
                    accessed.append((name, hi - lo))
                    return unpack_f16(mm[base + lo:base + hi])
                embed_back = load("embed")
                err = max(abs(a - b) for a, b in zip(embed_back, embed))
                print(f"  loaded 'embed' only; slice touched:"
                      f" {accessed[-1][1]} bytes; max fp16 round-trip"
                      f" err vs Python floats: {err:.4f}")
                print("  'head' has not been read: mapped is not loaded. The OS")
                print("  fetches a page from disk the first time it is touched.")
                head_back = load("head")

        banner(3, "RUN ONE STEP WITH THE LOADED WEIGHTS")
        token = 1  # "model"
        h = embed_back[token * D:(token + 1) * D]
        logits = []
        for v in range(6):            # score every vocab token
            acc = 0.0
            for t in range(D):
                acc += h[t] * head_back[t * 6 + v]
            logits.append(acc)
        best = max(range(6), key=lambda i: logits[i])
        print(f"  input token {VOCAB[token]!r} (random weights -> noise):")
        print(f"    logits = {[round(x, 2) for x in logits]}")
        print(f"    argmax = {VOCAB[best]!r}  -- from bytes in a file you")
        print("    wrote yourself, through the same multiply as Lessons 01-02.")

        banner(4, "THE OLD FORMAT: A FILE THAT RUNS CODE WHEN OPENED")
        evil = pickle.dumps(Booby())
        print(f"  a pickle 'checkpoint' of {len(evil)} bytes; loading it now")
        pickle.loads(evil)
        print("  we never called anything in it. pickle.loads did.")

        banner(5, "A HOSTILE HEADER, REFUSED")
        # Offsets in a header are input from a stranger: check them.
        for label, info in (
                ("honest", {"shape": [6, 4], "data_offsets": [0, 48]}),
                ("runs past the file", {"shape": [6, 4],
                                        "data_offsets": [80, 128]}),
                ("size does not match", {"shape": [6, 400],
                                         "data_offsets": [0, 48]})):
            print(f"  {label:<20} -> {check(info, data_bytes)}")


if __name__ == "__main__":
    main()
