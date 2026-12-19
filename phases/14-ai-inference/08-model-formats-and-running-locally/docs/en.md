# Model Formats and Running a Real Model Locally

> A model file is a JSON table of contents plus raw numbers, and that design choice decides how safely and quickly strangers can run your weights.

## The Problem

Lessons 01–07 built a model from lists in memory. But a real model
arrives as a **file**: often gigabytes, produced on someone else's
training cluster, possibly quantized (Lesson 05), accompanied by a
tokenizer file (Lesson 07) and a config. To serve it (Lesson 06) you
must load those bytes into memory, know each tensor's shape and
precision, and start generating. How that file is laid out decides
three practical things: startup time, memory waste, and whether loading
an untrusted download can execute arbitrary code on your machine.

This lesson builds the dominant layout, **safetensors**, by hand with
`struct`, `json`, and `mmap`, runs one inference step from the bytes it
wrote, and contrasts it with **GGUF**, the format built for running
quantized models on consumer hardware. By the end, "download the model
and run it locally" stops being magic: it is header parsing, offset
arithmetic, and sliced reads.

## The Concept

### Anatomy of a safetensors file: length, JSON, raw bytes

The format is deliberately boring, three sections, like a book with a
table of contents up front (the header, whose page numbers are really
byte offsets) followed by the pages themselves (raw numbers):

1. **8 bytes**: little-endian unsigned length of the header.
2. **JSON header**: for each tensor, its `dtype` (F32, F16, I8…),
   `shape`, and `data_offsets` (start/end byte positions in the data
   section). A `__metadata__` block can carry provenance.
3. **Data section**: tensor bytes back-to-back, in header order, raw
   little-endian numbers with no per-tensor framing.

```text
  file size: 302 bytes = 8 (length prefix) + 198 (JSON header) + 96 (tensor data)
```

In the toy the JSON is 66% of the file; in a real 4 GB model it is a few
kilobytes, the layout scales because the header grows with tensor
*count* (hundreds), not parameter count (billions). File size is always
the same equation you met in Chapter 1, now at file scale:
Σ (elements × dtype bytes) + header. A 2B-parameter fp16 file is ~4 GB
because its data section is 2B × 2 bytes; there is no compression
hiding anywhere, quantization (Lesson 05) is the compression.

### mmap: load lazily, touch only what you read

The naive load reads the whole file into RAM. With `mmap`, the file is
mapped into the process's address space and the operating system pages
in only the regions actually touched: parse the header, slice out one
tensor's byte range, and untouched tensors cost nothing in RAM and
near-zero in read time:

```text
  loaded 'embed' only; slice touched: 48 bytes
  'head' bytes were never touched -- mmap pages them in on demand
```

Serving engines exploit this twice: fast startup (map now, page weights
in during warmup), and memory economy on unified-memory machines where
the same bytes can be read by CPU and GPU without copying. When you
"load a 4 GB model" on a laptop and it starts in a second, mmap is why.

### Why not pickle? Safety is a format property

Older PyTorch checkpoints (`.pt`, `.bin`) are **pickle** streams:
serialized Python objects whose reconstruction can execute arbitrary
code embedded in the file. Loading an untrusted pickle is running the
author's program. Safetensors' answer is structural: the data section
contains *only numbers* described by a JSON header, there is nowhere
for code to hide, so loading is always safe, in any language, forever.
Treat this as a hard rule: **never load pickle-based weights from a
source you do not fully trust**; prefer safetensors/GGUF artifacts and
verify hashes against the publisher's.

### GGUF, the other philosophy: one self-describing file for local runs

Safetensors was designed for training-framework interchange. **GGUF**
(llama.cpp's format) optimizes the opposite end: a single file carrying
metadata (architecture, tokenizer merges/vocab. Lesson 07's files
folded in), tensor infos, and **quantized weight blocks** (Lesson 05's
scales + packed values interleaved per block), tuned to run well on
CPUs and consumer GPUs without a framework install. The trade-off:
GGUF is a serving format (convert *to* it from a safetensors release),
safetensors is the interchange format. Most local-running guides today
reduce to: download a `.gguf` at a quantization you can fit (Lesson 01's
arithmetic), point llama.cpp or Ollama at it, done, the loading
machinery is machinery from this lesson, productized.

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 320" width="100%" style="max-width:720px" role="img" aria-label="Model file layout. Eight bytes give the header length, then a JSON header lists each tensor with dtype, shape and data offsets, then the raw tensor bytes follow. An mmap reader parses the header and slices only the requested tensor bytes, leaving the rest paged on disk. The tokenizer merge list ships beside the weights.">
  <defs>
    <marker id="p14h-ar" markerWidth="9" markerHeight="9" refX="6" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="currentColor"/></marker>
  </defs>
  <text x="380" y="26" text-anchor="middle" font-family="'JetBrains Mono', ui-monospace, monospace" font-size="14" font-weight="700" fill="currentColor">Length, JSON header, raw bytes, then read by offset</text>
  <g font-family="'JetBrains Mono', ui-monospace, monospace" font-size="13" fill="currentColor">
    <rect x="20" y="60" width="170" height="56" rx="8" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/>
    <text x="105" y="84" text-anchor="middle">8 bytes: header len</text>
    <text x="105" y="103" text-anchor="middle" fill-opacity="0.7">little-endian</text>
    <rect x="220" y="60" width="240" height="56" rx="8" fill="#c94a12" fill-opacity="0.12" stroke="#c94a12" stroke-width="1.7"/>
    <text x="340" y="84" text-anchor="middle">JSON header</text>
    <text x="340" y="103" text-anchor="middle" fill-opacity="0.7">dtype · shape · offsets</text>
    <rect x="510" y="60" width="220" height="56" rx="8" fill="#0fa07f" fill-opacity="0.12" stroke="#0fa07f" stroke-width="1.7"/>
    <text x="620" y="84" text-anchor="middle">raw tensor bytes</text>
    <text x="620" y="103" text-anchor="middle" fill-opacity="0.7">numbers only, no code</text>
    <line x1="194" y1="88" x2="210" y2="88" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14h-ar)"/>
    <line x1="460" y1="88" x2="500" y2="88" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14h-ar)"/>
    <rect x="90" y="160" width="310" height="56" rx="8" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/>
    <text x="245" y="184" text-anchor="middle">mmap: parse header, slice one tensor</text>
    <text x="245" y="203" text-anchor="middle" fill-opacity="0.7">rest stays on disk until touched</text>
    <rect x="440" y="160" width="270" height="56" rx="8" fill="#0fa07f" fill-opacity="0.12" stroke="#0fa07f" stroke-width="1.7"/>
    <text x="575" y="184" text-anchor="middle">run: the Lessons 01-02 loop</text>
    <text x="575" y="203" text-anchor="middle" fill-opacity="0.7">weights from file, same math</text>
    <path d="M620,116 L620,140 L245,140 L245,156" fill="none" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14h-ar)"/>
    <path d="M404,188 L436,188" fill="none" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14h-ar)"/>
    <text x="380" y="272" text-anchor="middle" fill-opacity="0.7">+ tokenizer merges file beside it (Lesson 07) · hashes pinned together</text>
  </g>
</svg>
```

## Build It

[`code/model_file.py`](code/model_file.py) writes the file with `struct`
(fp16 packing via the `e` format code), then reads it back with `mmap`,
slicing exactly one tensor's `[start, end)` range, and instruments
which byte ranges were touched, so laziness is measured, not asserted.
The writer's core is the whole format in four lines:

```python
header_bytes = json.dumps(header).encode("utf-8")
f.write(struct.pack("<Q", len(header_bytes)))   # 8-byte header length
f.write(header_bytes)
for blob in blobs:
    f.write(blob)                               # raw data, header order
```

Run it:

```bash
python3 phases/14-ai-inference/08-model-formats-and-running-locally/code/model_file.py
```

```console
  file size: 302 bytes = 8 (length prefix) + 198 (JSON header) + 96 (tensor data)
  loaded 'embed' only; slice touched: 48 bytes; max fp16 round-trip err vs Python floats: 0.0004
  input token 'model' (random weights -> noise):
    logits = [-2.46, 2.02, 0.07, -5.25, 2.5, 0.27]
    argmax = 'next'
```

Note the fp16 round-trip error (0.0004): half precision has ~3 decimal
digits, so writing Python floats to F16 and reading back already moves
values slightly. Lesson 05's quantization error budget starts here, at
file-writing time, before int8/int4 enter the picture.

## Use It

| Toy (this lesson) | Production equivalent |
|---|---|
| 8-byte length + JSON header + raw F16 | Real safetensors (F32/F16/BF16/I8 tensors, `__metadata__`, framework loaders in PyTorch/JAX) |
| `mmap` slice per tensor | `safetensors` lazy loading, llama.cpp mmap, vLLM weight loading, fast startup, shared pages |
| Pickle warning | Publisher standard: safetensors/GGUF artifacts with published SHA-256; never `torch.load` untrusted pickles |
| (named) GGUF blocks | llama.cpp/Ollama local runs: quantized blocks + metadata + tokenizer in one file; convert from safetensors, then run |
| Toy step from file bytes | Hugging Face `transformers` load → Lessons 02–06 machinery takes over unchanged |

Running a real model locally, end to end (commands are the shape; pick a
model whose size your memory fits, per Chapter 1's arithmetic):

```bash
# Option A: GGUF + llama.cpp-style runner (paths illustrative)
./llama-cli -m model-Q4_K_M.gguf -p "Inference is" -n 32

# Option B: Ollama-style local server, then the same API habits as Lesson 06
ollama run <model-name>
curl http://127.0.0.1:11434/api/generate \
  -d '{"model":"<model-name>","prompt":"Inference is","stream":true}'
```

The loop you built in Lessons 01–02 is what runs inside both, batched,
cached, quantized, and gatewayed per Lessons 03–06.

## Ship It

The artifact is a model-file checklist:
[`outputs/checklist-model-files.md`](../outputs/checklist-model-files.md), format anatomy, the pickle rule, mmap consequences, and the
fit-check arithmetic to run before downloading anything. Its byte
counts are this lesson's file, measured.

## Key takeaways

- **A safetensors file is length + JSON header + raw tensor bytes.** File size = Σ(elements × dtype bytes) + a kilobyte-scale header. Chapter 1's arithmetic at file scale.
- **`mmap` + offsets = lazy loading**: parse the header, slice only the tensors you touch; the rest stays on disk. Startup speed and memory economy follow.
- **Format is a security property**: safetensors data sections contain only numbers (no executable pickle), which is why they replaced pickle checkpoints for untrusted downloads. Verify hashes.
- **GGUF** trades interchange purity for local-running convenience: metadata, tokenizer, and quantized blocks in one file for llama.cpp-class runners.
- **fp16 round-trips already lose bits** (max err 0.0004 here), precision decisions start at write time and compound through quantization.
