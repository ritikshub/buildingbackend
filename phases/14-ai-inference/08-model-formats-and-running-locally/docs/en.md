# Model Formats and Running a Real Model Locally

> A 269 MB language model, run with nothing but the Python standard library, from a file format you can read with your own eyes.

## The Problem

A "model" you can download is a file. This lesson opens one, understands every byte of
it, and then runs it: a real language model with 134,515,008 weights, on your laptop,
with no PyTorch, no numpy and no GPU.

Start by looking inside the file **without downloading it**. HTTP lets you ask for a
slice of a file with a `Range` header (RFC 9110, section 14). We asked for the first 8
bytes, which say how long the table of contents is, and then for the table of contents:

```console
bytes 0-7 -> HTTP 206, header is 30,528 bytes of a 269,060,552-byte file
  model.embed_tokens.weight                  BF16 [49152, 576]
  model.layers.0.input_layernorm.weight      BF16 [576]
  model.layers.0.mlp.down_proj.weight        BF16 [576, 1536]
  model.layers.0.mlp.gate_proj.weight        BF16 [1536, 576]
  model.layers.0.mlp.up_proj.weight          BF16 [1536, 576]
  ... 272 tensors, 134,515,008 parameters
check: 8 + 30,528 + 134,515,008 x 2 bytes = 269,060,552
downloaded 30,536 bytes, 0.011% of the file
```

We now know the name, type and shape of all 272 matrices in a 269 MB model, and we
downloaded 30 KB. The `check` line adds up the parts and gets the published file size
exactly. There is nothing in the file that we cannot account for.

## The Concept

### Three parts: a length, a table of contents, numbers

This format is called **safetensors**, and that is all there is to it:

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 230" width="100%" style="max-width:720px" role="img" aria-label="Layout of the SmolLM2 file. First 8 bytes hold the number 30,528. Then 30,528 bytes of JSON list each matrix with its type, shape and offsets. Then 269,030,016 bytes of raw numbers. An arrow shows a JSON entry's offsets pointing at a slice of the raw numbers.">
  <defs><marker id="p14h-a" markerWidth="9" markerHeight="9" refX="6" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="currentColor"/></marker></defs>
  <g font-family="'JetBrains Mono', ui-monospace, monospace" font-size="13" fill="currentColor" text-anchor="middle">
    <text x="380" y="24" font-size="14" font-weight="700">The whole format</text>
    <rect x="20" y="50" width="100" height="60" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/><text x="70" y="75">8 bytes</text><text x="70" y="95" fill-opacity="0.75">30528</text>
    <rect x="120" y="50" width="230" height="60" fill="#c94a12" fill-opacity="0.12" stroke="#c94a12" stroke-width="1.7"/><text x="235" y="75">JSON, 30,528 bytes</text><text x="235" y="95" fill-opacity="0.75">name, type, shape, offsets</text>
    <rect x="350" y="50" width="390" height="60" fill="#0fa07f" fill-opacity="0.10" stroke="#0fa07f" stroke-width="1.7"/><text x="570" y="75">raw numbers, 269,030,016 bytes</text><text x="570" y="95" fill-opacity="0.75">no names, no gaps</text>
    <rect x="372" y="50" width="34" height="60" fill="#0fa07f" fill-opacity="0.40" stroke="none"/>
    <path d="M235 110 L235 160 L389 160 L389 118" fill="none" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14h-a)"/>
    <text x="350" y="184">"data_offsets": [56624256, 58393728]</text>
    <text x="350" y="208" fill-opacity="0.75">start and end, counted from where the numbers begin</text>
  </g>
</svg>
```

Our first program writes a tiny file in this format and reads it back:

```console
== 1 · WRITE: 8-BYTE LENGTH + JSON HEADER + RAW FP16 BYTES ==
  file size: 302 bytes = 8 (length prefix) + 198 (JSON header) + 96 (tensor data)
  header is 66% of this toy file; in a 4 GB real model the same JSON is tens of KB -- the
  data section IS the file, which is why mmap (next) matters.
```

The table of contents takes 66% of the toy file and 0.01% of the real one. It grows with
the number of *matrices*, not the number of weights.

### mmap: opening is not loading

Llama.cpp can open a file of several gigabytes and seem ready in a moment. It has not
read the file. **mmap** asks the operating system to make the file *look like* memory.
Nothing is copied until your program touches an address, and then the OS fetches just
that page from disk.

That is useful in two ways. You can use one matrix without reading the rest. And ten
processes serving the same model share one copy in memory.

The catch is that the reading still happens, just later. The first answer after a
restart is slow because it is pulling the model off the disk. Send a warm-up request
before you send users. And if the model is larger than your memory, it still "opens"
fine, then reads from disk on every token and runs at a crawl.

### The old format could run code

Before safetensors, most models were shared as **pickle** files (`.pt`, `.bin`). Pickle
rebuilds Python objects, and to do that, a pickle can tell Python to *call functions*.
So opening a file could do anything. We made a harmless one:

```console
== 4 · THE OLD FORMAT: A FILE THAT RUNS CODE WHEN OPENED ==
  a pickle 'checkpoint' of 106 bytes; loading it now
  >>> this line was printed by the FILE, while it was being loaded
  we never called anything in it. pickle.loads did.
```

We only loaded it. The file ran its own code, with our permissions, and it could just as
well have read your SSH keys. A safetensors file contains numbers and a list of names,
so there is nothing to call.

That does not make every other file safe. In 2024 a serious hole (CVE-2024-34359) was
found in a popular Python package for running GGUF models. The numbers were harmless.
The file also carried a **chat template**, a bit of text that the package ran as an
unrestricted template, and a malicious one could run code. Treat everything in a
downloaded model as input from a stranger, offsets included:

```console
== 5 · A HOSTILE HEADER, REFUSED ==
  honest               -> ok
  runs past the file   -> REJECTED: offsets outside the data section
  size does not match  -> REJECTED: shape x 2 bytes is not the slice length
```

### GGUF: one file with everything in it

A safetensors model arrives as several files: weights, config, tokenizer. **GGUF**, the
format of llama.cpp, packs all of that into one, usually with quantized weights (Lesson
05).

| | safetensors | GGUF |
|---|---|---|
| Made for | sharing and training | running, often on a laptop |
| Contains | matrices only | matrices, tokenizer, settings, chat template |
| Weights usually | bf16 | 4 to 8 bits with a scale per block |
| Used by | PyTorch, vLLM, most servers | llama.cpp, Ollama, LM Studio |

### bf16: half a number is good enough

The table of contents says `BF16`. That is an ordinary 32-bit float with the last 16
bits cut off. It keeps the full range and about 3 significant digits. To read it, put
two zero bytes back. Here is 1.5, by hand:

```text
fp32:  3F C0 00 00
bf16:  3F C0            the same number; the missing half was zeros anyway
```

That is why the loader below needs no arithmetic to convert 134 million weights. It
moves bytes, and takes about a second.

## Build It

There are two programs. [`code/model_file.py`](code/model_file.py) is the toy file from
above. The other is the main event.

[`code/real_model.py`](code/real_model.py) runs SmolLM2-135M, an open model from Hugging
Face with the Apache-2.0 licence. The first run downloads 269 MB and checks its SHA-256.
It needs about 700 MB of memory.

```bash
S=phases/14-ai-inference/08-model-formats-and-running-locally/code/real_model.py
python3 $S next "The capital of France is"
```

```console
'The capital of France is'
  ' the'          26.2%  ##########
  ' Paris'         9.4%  ####
  ' located'       7.3%  ###
  ' called'        4.4%  ##
  ' a'             3.9%  ##
```

Everything in it is something you have built: the tokenizer from Lesson 07, the file
format from this one, attention from Lesson 02, the cache from Lesson 03. This is the
heart of it, one token going through one layer:

```python
h = self.norm(x, w[p + "input_layernorm.weight"])
q = [dot(row, h) for row in w[p + "self_attn.q_proj.weight"]]
k = [dot(row, h) for row in w[p + "self_attn.k_proj.weight"]]
v = [dot(row, h) for row in w[p + "self_attn.v_proj.weight"]]
...                                              # attention over the cache
x = [a + dot(row, mixed) for a, row in zip(x, w[p + "self_attn.o_proj.weight"])]

h = self.norm(x, w[p + "post_attention_layernorm.weight"])
gate = [dot(row, h) for row in w[p + "mlp.gate_proj.weight"]]
up = [dot(row, h) for row in w[p + "mlp.up_proj.weight"]]
hidden = [u * g / (1 + math.exp(-g)) for u, g in zip(up, gate)]
x = [a + dot(row, hidden) for a, row in zip(x, w[p + "mlp.down_proj.weight"])]
```

Thirty of those, one after another, and you have a language model. A commercial model
has the same shape with far more numbers.

Things to try:

```bash
python3 $S generate "Once upon a time" -n 12     # about 2 seconds per token
python3 $S tokens "strawberry"                   # Lesson 07
python3 $S near " Monday" " king"                # neighbours in the embedding table
python3 $S peek                                  # the 30 KB trick
```

**Why is it slow, and is that the memory limit from Lesson 01?** No. Our script stores
each weight as 4 bytes, so a token reads 0.54 GB. At 2 seconds per token that is 0.27 GB
a second, and this laptop's memory can deliver over a hundred. Here the slow part is
Python itself, doing 134 million multiplications one at a time. A real engine uses
hundreds of arithmetic units at once, gets past that, and *then* runs into memory. Both
limits exist. Measure to find out which one you are hitting.

## Use It

For real work, use an engine written for speed. With Ollama:

```bash
ollama run smollm2:135m "What is the capital of France?"

curl http://127.0.0.1:11434/api/generate \
  -d '{"model": "smollm2:135m", "prompt": "What is the capital of France?"}'
```

This is a sibling of our model, not the same file. Ollama's `smollm2:135m` is the
version trained further to hold a conversation, and Ollama wraps your text in a chat
template first. So ask it a question, and do not expect the answers above.

Or llama.cpp, with a GGUF file you have downloaded. `-no-cnv` turns the chat mode off,
so it simply continues your text:

```bash
llama-completion -m model-Q4_K_M.gguf -no-cnv -p "The capital of France is" -n 32
```

**Will it fit?** Do this before downloading:

```text
memory needed = file size + KV cache + about 1 GB

7B at Q4 with an 8,000-token chat, Mistral shape (Lesson 03):
4.1 GB + 1.0 GB + 1 GB = about 6 GB     fits a 16 GB laptop, not an 8 GB one
```

Then look at the licence. "Downloadable" and "free for commercial use" are different
things.

## Ship It

[`outputs/checklist-model-files.md`](../outputs/checklist-model-files.md) covers what to
check before running a model from a stranger: format, hash, size and licence.

## Key takeaways

- **A model file is a length, a JSON list and raw numbers.** You can read the list of a
  269 MB model by downloading 30 KB.
- **You can run a real language model in plain Python.** It is slow, and there is no
  magic in it.
- **mmap opens a file without reading it.** The reading happens on first use, so warm up
  before taking traffic.
- **Loading a pickle can run code.** Prefer safetensors, check hashes, and treat
  templates and offsets as untrusted input too.
- **GGUF is one file with everything**, made for running. safetensors is weights only,
  made for sharing.
- **Find out what limits you before you fix it.** In plain Python it is arithmetic. On a
  GPU it is usually memory.
