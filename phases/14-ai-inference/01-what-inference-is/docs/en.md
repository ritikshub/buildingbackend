# What Inference Is: From a Prompt to the Next Token

> Training builds the weights; inference spends them, one token at a time, reading its own output as it goes.

## The Problem

You send a chatbot one sentence. Seconds later, words appear on screen one
after another, as if someone were typing them. It feels like a conversation.

Mechanically, none of that is happening. There is no person, no canned
answer, and no database being looked up. Somewhere in a datacenter, a server
received your text, turned it into numbers, ran an enormous amount of
arithmetic, and produced **one** token, a word-piece. Then it fed that
token back into the same arithmetic. Then again. Then again, until a stop
token appeared or a budget ran out. Every word you watched arrive was a
separate trip through the same machinery.

That machinery run is called **inference**, and it is the subject of this
phase. This lesson defines every new term before using it, builds the
smallest honest version of the whole loop in pure Python, and prices it,
because inference is not really an AI problem. It is a backend problem
wearing an AI costume: known input size, unknown output length, a huge
lookup table that must be read from memory on every step, and a bill that
arrives per token.

## The Concept

### The one-sentence version

**Inference** is running an already-trained model to produce output.
One run of the model takes in some text and answers exactly one question:
*"given everything so far, what token comes next, and with what
probability?"* Generation is that question asked repeatedly, each answer
appended to the question for the next round. Everything in this phase,
transformers, KV caches, batching, quantization, serving, is machinery
for making that one repeated question fast, cheap, and safe to run for
thousands of strangers at once.

**The whole loop in 20 seconds:** chop the text into token IDs → multiply
by the weight matrix → get a probability for every possible next token →
pick one (greedy or by lottery) → append it to the text → repeat. That
is all of inference; the next sections define each arrow and price it.

**You already own the ingredients.** If you can write a `for` loop
(generation), work with arrays/lists (weights and embeddings), and read a
probability distribution (the model's output), you have every tool this
phase uses. No calculus is required anywhere in Phase 14; matrices are
just arrays of arrays with multiply-and-add applied in bulk. The level
ramps deliberately: Lessons 01–02 are foundations, 03–06 are serving
systems, 07–09 are the professional techniques (tokenizers, files,
speculation) that production engines are built from.

### Training builds the weights; inference spends them

A **model** is a function made of numbers. Those numbers are its
**weights** (also called **parameters**): lists of decimal values, stored
in a file, that fully determine what the function computes. Training is
the expensive process that finds good values for those numbers by showing
the model vast amounts of text and adjusting the weights a tiny amount at
a time so its predictions improve. Training happens once (well, per model
version), on huge hardware, over days.

Picture each weight as one **dial** on a giant mixing desk: it multiplies
one input number, so a bigger dial setting means that input influences
the answer more, a setting near zero means it is ignored. A model's
"knowledge" is nothing but the final positions of all its dials.
(`Parameters` is the same thing, "7B parameters" just counts the dials.)

Three different things get called "the model" in conversation, so separate
them now:

- **The weights file**: billions of numbers on disk. This is the asset
  training produces, and usually what people mean by "the model".
- **The architecture + code**: the transformer wiring (Lesson 02) and the
  program that knows the matrix shapes and the loop order. Fixed, small,
  and shared by many models.
- **The product**: weights + tokenizer + server + safety filters + chat
  interface, packaged for users. ChatGPT-the-product wraps a model; it is
  not itself the weights.

Every model name you meet follows file logic: `Llama-3-8B` is a weights
file from the Llama 3 family with 8 billion dials. The number section
below unpacks that.

Inference never changes a single weight. It only *reads* them:

| | Training | Inference |
|---|---|---|
| Input | Huge piles of example text | One user's prompt, then its own output |
| Weights | Adjusted, billions of times | Read-only |
| Output | One updated set of weights | One token per step, appended to the text |
| Happens | Once per model version | Once per token per request |
| Cost shape | Enormous, one-off | Small per step, but billed forever |

The analogy that survives contact: training is studying for an exam,
including writing your own notes. Inference is sitting the exam, where
every answer you write (one word at a time) is also handed to you as part
of the next question. The notes never change during the exam. You just
read them an enormous number of times.

### How training fills in the numbers: practice, check, adjust

Training is a practice loop run billions of times, automated:

1. **Show** the model a piece of real text, a book paragraph, a web
   page, code, cut off mid-stream.
2. **Guess**: the model produces its probability distribution for the
   next token, exactly as in inference.
3. **Check**: compare the guess with the token that actually came next
   in the text. The mismatch is scored as a single number called the
   **loss**: high loss, bad guess; low loss, good guess.
4. **Adjust**: nudge every dial a tiny amount in the direction that
   would have lowered the loss. The rule for choosing the nudge is
   called **gradient descent**: "walk downhill on the loss", and the
   size of each step is a learning-rate knob set by the trainers.

Repeat over trillions of tokens and the dials settle into positions that
encode language statistics: grammar, facts, styles, reasoning patterns,
all of it compressed into the numbers, the way the toy bigram's counts
compressed five sentences into a 13×13 matrix (section 2 of the code).
Nothing is *programmed* in; everything is *fitted* by the loop.

**Programmed vs trained, in one breath.** In ordinary software, *you*
write the rules: if the input is X, do Y. In machine learning the
direction flips: you show examples, and the loop above *searches* for
dial settings that predict well. Nobody wrote grammar rules into the
model; the settings that survived training approximate them. That is the
source of both the magic and the failure mode you will hear about:
because the model is fitted statistics rather than exact rules, it can
answer confidently and wrongly. A made-up but confident answer is called
a **hallucination**: remember the word, and remember it is expected
behaviour of a fitted system, not a program bug you can patch.

Two vocabulary words ride along. **Pretraining** is this main loop over
raw text. **Fine-tuning** is a second, smaller practice loop afterwards,
usually on question-and-answer examples, that teaches the already-trained
model to follow instructions conversationally instead of just continuing
text. Same adjust-the-dials loop, new practice material, far fewer steps.

### Numbers first: million, billion, and the letter B

Model sizes are quoted in parameters, and parameters are counted in
billions, so fix the ladder now. **B means billion**: a 1 followed by
nine zeros:

| Unit | Number | Written out | In crores |
|---|---|---|---|
| thousand | 10^3 | 1,000 | n/a |
| million | 10^6 | 1,000,000 (1,000 thousands) | 10 lakh |
| **billion** | 10^9 | 1,000,000,000 (1,000 millions) | **100 crore** |
| trillion | 10^12 | 1,000,000,000,000 (1,000 billions) | 1 lakh crore |

So "7B" is 7 billion dials: 7,000,000,000 numbers. "2B" (a common small
model size) is 2,000,000,000 numbers. Counting one dial per second would
take 63 years for a 2B model, which is why training is done by GPUs in
parallel, and why nobody inspects these numbers by eye.

**How much space does a 2B model need?** Size = dials × bytes per dial,
and the bytes depend on the storage format (your first sight of them;
Lesson 05 is the full treatment):

| Format | Bytes per parameter | 2B model's file size |
|---|---|---|
| fp32 (full precision) | 4 | 2B × 4 = 8 GB |
| fp16 (half precision) | 2 | 2B × 2 = 4 GB |
| int8 (quantized) | 1 | 2 GB |
| int4 (quantized, packed) | 0.5 | 1 GB |

Here GB is used decimally (1 GB = 1,000,000,000 bytes, the storage
industry's convention, close enough to binary GiB for capacity
planning). That file size is the *disk* space. To run the model, the
same weights must also fit in memory while serving. RAM or GPU memory,
plus the growing KV cache from Lesson 03 on top. A laptop with 8 GB of
memory can hold a 2B model in fp16 (4 GB) with room to spare; a 70B
model in fp16 (140 GB) needs a server, which is why quantization
(Lesson 05) and smaller models exist. When someone says a model is
"2B", always ask two follow-ups: *stored in how many bytes per
parameter*, and *does it fit the memory of the machine that must run it*.

### Text becomes numbers before anything else happens

Models do not read characters or words. They read integers. The
translation layer is a **tokenizer**: a fixed rule that chops a string
into **tokens**, pieces of text each with an integer **ID**, plus a
**vocabulary**, the ordered list mapping every token to its ID.

In this lesson's toy model the rule is a regular expression: runs of
letters, runs of digits, or single punctuation characters are tokens.
Real tokenizers use a learned sub-word scheme (byte-pair encoding and
relatives) where frequent chunks like ` th` or `ing` are single tokens
and rare words split into smaller pieces, which is why "token" is not
"word", why a 50,000-token vocabulary is ordinary, and why API bills are
quoted per token rather than per word. The toy rule differs in detail,
not in kind: text → tokens → integer IDs, always, before any arithmetic.

Your typed message, plus everything the model has said so far, is the
**context**. The **prompt** is the part you supplied (in a chat product,
the system instructions and history are in the context too). The context
window of a model is the maximum number of tokens it can look at in one
run, a hardware-shaped constraint you will meet again as a rate limit,
a pricing tier, and a source of 400 errors.

### A model is a matrix you multiply by

Strip away everything fancy and a model's weights are still just a matrix
of numbers between the input and the answer. Our toy model's entire
knowledge is a 13×13 matrix: for each token (rows), a score for every
possible next token (columns), learned by counting what followed what in
five sentences. 169 parameters.

One inference step, mechanically:

1. Encode the current token as a **one-hot** vector: length 13, a single 1
   at the token's ID, 0s elsewhere.
2. Multiply that vector by the weight matrix, 13 dot products of length
   13, 169 multiplications for 169 weights.
3. Read off a score per candidate next token, turn the scores into
   probabilities, pick one (next section).

Because the input is one-hot, 12 of every 13 products in that multiply are
`0 × p`, the dense loop does the work anyway, and wastes it. A real
model avoids the one-hot: each token ID is first expanded into a dense
vector of real numbers called an **embedding**, and the multiplication is
against vectors where nothing is zero. Embeddings and everything built on
them are Lesson 02's subject. For now, hold onto the shape: **input
numbers × weight matrix = scores**. That shape, scaled up by ten orders
of magnitude, is the whole subject.

### One step predicts a distribution, not a word

The raw scores a model emits are called **logits**. Logits can be any
real numbers, positive or negative, so they are converted into a
**probability distribution**: one probability per vocabulary token,
summing to 1, by a function called **softmax**. One example the code
prints:

```text
softmax([2.0, 1.0, 0.0]) = [0.665, 0.245, 0.090]
```

Note what the model actually produced: not a word, but a *distribution
over words*. Something still has to pick the next token from that
distribution, and the picking rule is itself a product decision:

- **Greedy decoding** always picks the highest-probability token.
  Deterministic: same inputs, same output, every time. (Production
  caveat: batched GPU kernels can reduce in different orders, so even
  greedy is *usually* deterministic rather than provably. Lesson 04
  returns to this.)
- **Sampling** draws a token at random according to the probabilities.
  Same prompt can give different text on every call, which is why a
  chatbot can surprise you, and why "the AI said something different
  yesterday" is expected behaviour, not a bug report.
- **Temperature** (Lesson 04) is a knob that flattens or sharpens the
  distribution before sampling: low temperature ≈ greedy, high
  temperature ≈ wilder guesses.

Our toy model stores counted proportions instead of logits, and
normalizes a row to sum to 1 where a real model applies softmax. Same
destination, probabilities over the vocabulary, reached by the shorter
road, because counted proportions are already non-negative.

### Generation is a loop that feeds itself

Putting the pieces together: generation is **autoregressive**: the
model's output becomes part of its next input. Append the picked token,
run the whole step again, append again. Stop when the model picks a
designated end token, or when a configured maximum is reached.

Three backend consequences fall straight out of this loop, and this phase
keeps returning to them:

- **Latency is per-token, not per-request.** A 500-token answer is 500
  sequential steps; step *N* cannot start until step *N−1* finishes. You
  cannot parallelize a sentence.
- **Output length is unknown upfront.** Unlike a database query, nobody
  knows the row count in advance, hence streaming responses (Phase 2's
  SSE, now carrying tokens), token budgets, and timeouts that must be
  long *and* cancellable.
- **Cost is per-token too.** Every step re-reads the weights below, so
  the bill scales with tokens generated, not requests served.

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 300" width="100%" style="max-width:720px" role="img" aria-label="The autoregressive loop. Prompt tokens enter the model, the model multiplies them by its weight matrix and emits a probability for every token in its vocabulary. One token is picked, shown to the user, and appended to the context, which is fed back into the model for the next step.">
  <defs>
    <marker id="p14a-ar1" markerWidth="9" markerHeight="9" refX="6" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="currentColor"/></marker>
    <marker id="p14a-ar2" markerWidth="9" markerHeight="9" refX="6" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="currentColor"/></marker>
  </defs>
  <text x="380" y="26" text-anchor="middle" font-family="'JetBrains Mono', ui-monospace, monospace" font-size="14" font-weight="700" fill="currentColor">One step predicts a distribution; the loop turns it into text</text>
  <g font-family="'JetBrains Mono', ui-monospace, monospace" font-size="13" fill="currentColor">
    <rect x="20" y="70" width="170" height="56" rx="8" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/>
    <text x="105" y="94" text-anchor="middle">context tokens</text>
    <text x="105" y="114" text-anchor="middle" fill-opacity="0.7">"the" "model" ...</text>
    <rect x="250" y="70" width="170" height="56" rx="8" fill="#c94a12" fill-opacity="0.12" stroke="#c94a12" stroke-width="1.7"/>
    <text x="335" y="94" text-anchor="middle">model</text>
    <text x="335" y="114" text-anchor="middle" fill-opacity="0.7">numbers x weights</text>
    <rect x="470" y="70" width="270" height="56" rx="8" fill="#0fa07f" fill-opacity="0.12" stroke="#0fa07f" stroke-width="1.7"/>
    <text x="605" y="94" text-anchor="middle">probabilities</text>
    <text x="605" y="114" text-anchor="middle" fill-opacity="0.7">"reads" .67 · "predicts" .33</text>
    <line x1="200" y1="98" x2="240" y2="98" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14a-ar1)"/>
    <line x1="424" y1="98" x2="466" y2="98" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14a-ar2)"/>
    <rect x="205" y="180" width="260" height="44" rx="8" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/>
    <text x="335" y="207" text-anchor="middle">pick one token, append it</text>
    <path d="M600,126 L600,240 L260,240 L260,227" fill="none" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14a-ar2)"/>
    <text x="95" y="94" text-anchor="middle" fill-opacity="0">.</text>
    <text x="430" y="262" text-anchor="middle" fill-opacity="0.7">repeat until stop token or budget</text>
  </g>
</svg>
```

### What a transformer is (and is not, yet)

You will hear "transformer" used as if it were a product. It is an
**architecture**: a specific way of wiring the arithmetic, introduced in
"Attention Is All You Need" (Vaswani et al., 2017), whose signature piece
is an operation called **attention**: each token in the context scoring
how much to weigh every other token before deciding what it means. A
modern LLM (large language model) is a transformer with a very large
weight matrix, trained very long. ChatGPT, Claude, and every open-weight
model are transformers in this sense; the products differ in training
data, size, and serving stack, not in the basic loop you just built.

This lesson deliberately does *not* build attention. Our toy model sees
exactly one previous token, which is why its grammar wobbles ("inference
predicts the model reads tokens ."), a bigram can only remember the last
word. Lesson 02 replaces the lookup with embeddings and attention so the
model can weigh the whole context, still in stdlib Python, still with
weights small enough to print.

### Open, closed, and the words in between

"Open model" is used loosely in marketing, so pin down the spectrum,
it decides whether you can run a model yourself at all:

- **Closed (proprietary) models**: the weights are private; you can only
  call the company's API over the network, per token. GPT- and
  Claude-class products live here. You rent the exam answers; you never
  see the notes.
- **Open-weight models**: the weights file is downloadable and you can
  run it on your own hardware with your own server (Lessons 03–06 assume
  exactly this). The *license* still governs use, some forbid certain
  commercial uses or require naming the model family. Llama, Qwen,
  Mistral, and Gemma releases are the usual examples.
- **Fully open models**: weights, training data, and training code all
  published, so anyone could reproduce the training run itself. Rare and
  mostly a research artefact (OLMo is the standard example).

Same weights can sit in different tiers depending on release terms, so
when a headline says "open", ask the three operational questions: *Can I
download the weights? Can I run them on my machine? Does the license
allow my use?* For this phase's backend purposes the distinction that
matters is the first one: everything in Lessons 02–06 runs on weights
you hold.

### Where inference runs, and who gets paid to run it

Every chat answer, search summary, code completion, and voice reply is
an inference run. Small quantized models (Lesson 05) run on phones and
laptops; the models behind public APIs run in datacenters, batched
(Lesson 03) behind gateways (Lesson 06), because one weight read must
serve as many users as possible. Somebody has to build and operate all
of that, and those somebodies have job titles worth recognizing:

- **Inference / ML platform engineers**: serving engines, kernels,
  quantization, batching, GPU fleets. This phase is their home turf, and
  Lessons 03–09 map almost one-to-one onto their daily vocabulary
  (KV cache, TTFT, speculative decoding).
- **Backend/platform engineers working with models**: gateways, rate
  limits, streaming APIs, cost metering (Lesson 06 is literally this
  job), plus the Phase 1–13 backend skills underneath.
- **Applied AI engineers**: build products *on top of* models (prompts,
  retrieval, evals) rather than serving the models themselves.
- **Research scientists**: a different track: training and inventing
  new architectures, with deep mathematics. Valuable, but not this
  phase, and not required to work in inference.

A credible way in, using only this phase: run an open-weight model
locally (Lesson 08), put your own gateway with limits and metrics in
front of it (Lesson 06), measure its speed and cost honestly (Lessons
01 and 05), then optimize one thing (batching, quantization, or
speculation). That portfolio piece demonstrates the exact skills
inference teams hire for, and every step of it is built by hand in the
lessons ahead.

### Why a backend engineer should care: the bill

The last constraint is the one the rest of the phase attacks. Weights are
stored as numbers, and numbers take bytes: a parameter in fp32 is 4
bytes, in fp16 2 bytes, quantized to int8 1 byte. Generating one token
means running the current input through (nearly) every weight once, so
**every generated token requires reading the entire weights file from
memory**. The code prices that:

```text
    params    fp32 (4 B)    fp16 (2 B)    int8 (1 B)
    1,000,000,000    4 GB    2 GB    1 GB
    7,000,000,000   28 GB   14 GB    7 GB
   70,000,000,000  280 GB  140 GB   70 GB
```

A 7-billion-parameter model in fp16 is 14 GB of weights. **Memory
bandwidth** is memory's reading speed: how many gigabytes it can hand
over per second. At an assumed 100 GB/s (an order-of-magnitude figure
for serious GPU memory; Lesson 02 examines why bandwidth, not
arithmetic, is the ceiling), reading 14 GB takes 0.14 s, so **one user, generating alone,
cannot exceed roughly 7 tokens per second**, however fast the arithmetic
units are. The arithmetic is not the bottleneck. Moving the weights is.

That single fact explains most of inference engineering: batching users
together so one read of the weights serves many tokens, caching the
per-token intermediate results (the KV cache, Lesson 03), shrinking the
weights (quantization, Lesson 05), and pricing requests per token
(Lesson 06). You already know the shapes, this is Phase 9's queueing
theory and Phase 4's buffer-pool problem, with a matrix where the table
used to be.

## Build It

[`code/toy_inference.py`](code/toy_inference.py) is the whole loop in one
file, standard library only (`re`, `math`, `random`): a tokenizer, a
counted 13×13 weight matrix, one fully-traced inference step, greedy and
sampled generation, and the parameter bill. "Training" here is counting
transitions in five sentences, honest at this scale, because counting
*is* how a bigram model learns; a transformer's training rule is
different (Lesson 02 shows what its weights look like), but both end as
one matrix that inference only reads.

The tokenizer is three character classes:

```python
TOKEN_RE = re.compile(r"[A-Za-z]+|[0-9]+|[^\sA-Za-z0-9]")

def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(text)
```

The generation loop is the lesson in miniature, normalize the row for
the last token, pick, append, repeat:

```python
def generate(prompt: list[str], mode: str, seed: int = SEED,
             max_new: int = 20, verbose: bool = False) -> list[str]:
    rng = random.Random(seed)
    out = list(prompt)
    for step in range(1, max_new + 1):
        row = probs[index[out[-1]]]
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
        out.append(vocab[nxt])
        if vocab[nxt] == ".":
            break
    return out
```

Run it:

```bash
python3 phases/14-ai-inference/01-what-inference-is/code/toy_inference.py
```

```console
Phase 14 · Lesson 01 · What Inference Is: From a Prompt to the Next Token
standard library only; the 'model' below is a 13x13 matrix of counted transitions

== 1 · TOKENIZE: TEXT BECOMES INTEGERS BECOMES A VOCABULARY ==
  text:    'Inference predicts the next token.'
  tokens:  ['Inference', 'predicts', 'the', 'next', 'token', '.']
  vocabulary (13 tokens, in order of first appearance):
    ['the', 'model', 'reads', 'tokens', '.', 'predicts', 'next', 'token', 'inference', 'and', 'is', 'predicting', 'again']
  demo as IDs: [-1, 5, 0, 6, 7, 4]   (-1 = not in this toy vocabulary; a real tokenizer never produces -1 -- it falls back to smaller pieces)

== 3 · ONE INFERENCE STEP: ONE-HOT x MATRIX -> SCORES -> PROBABILITIES ==
  current token: 'the'  one-hot ID: 0
  dense multiply did 169 multiplications (13 outputs x 13 inputs) -- and because the input is one-hot,
  12 of every 13 products were 0 x p. A real transformer feeds a
  dense embedding vector instead, so nothing is skipped: that
  waste is exactly why the bill in section 5 exists.
  top-3 next-token probabilities:
    'model'      0.500
    'next'       0.500
    'the'        0.000

== 4 · GENERATION: APPEND THE PICK, REPEAT (AUTOREGRESSION) ==
  greedy (always pick the most probable next token):
    step  1: after 'the'        top candidate 'model' p=0.50 -> chose 'model'
    step  2: after 'model'      top candidate 'reads' p=0.67 -> chose 'reads'
    step  3: after 'reads'      top candidate 'tokens' p=0.50 -> chose 'tokens'
    step  4: after 'tokens'     top candidate '.' p=1.00 -> chose '.'
  prompt 'the'       -> the model reads tokens .
  prompt 'inference' -> inference predicts the model reads tokens .
  sampled (draw from the probabilities, seeded):
  prompt 'the', seed 42 -> the next token .
  prompt 'the', seed 1  -> the model predicts tokens .

== 5 · THE BILL: WEIGHTS ARE BYTES, AND EVERY TOKEN READS THEM ==
  toy model: 169 parameters
  ...
  a 7B model in fp16 holds 14 GB of weights;
  generating 1 token reads (nearly) all of them once, so at an
  assumed 100 GB/s of memory bandwidth one token
  takes at best 0.14 s -> at most 7 tokens/second,
```

Read the output the way the loop runs: section 1 is text becoming
integers (note `Inference` with a capital I is ID −1, our 13-word world
is case-sensitive, and a real tokenizer's sub-word fallback exists
precisely so no text is ever unencodable). Section 3 is one step done
slowly, including the wasted multiplications. Section 4 is the only part
a user ever sees, four times fast, and the two seeded samples from the
same prompt are the whole greedy-vs-sampling story in two lines.

## Use It

Nothing in production counts bigrams, but every piece maps one-to-one
onto a real component, that mapping is the point of building the toy:

| Toy (this lesson) | Production equivalent |
|---|---|
| Regex `tokenize()` + 13-word vocabulary | A trained tokenizer (BPE family) + vocabulary of tens of thousands of sub-word tokens, shipped with the model |
| Counted 13×13 matrix, 169 parameters | A transformer weight file, billions of parameters in a binary format such as safetensors, loaded into GPU memory once at startup |
| One-hot input vector | Token ID → dense embedding vector, then attention over the whole context (Lesson 02) |
| Row-normalized counts | Logits → softmax probabilities |
| Our `generate()` loop | The engine loop inside a serving stack (llama.cpp, vLLM, TensorRT-LLM and peers), split into *prefill*, processing the prompt tokens, and *decode*, generating one token at a time (Lesson 03) |
| Greedy / seeded sampling | Decoding settings on the API: greedy, temperature, top-p (Lesson 04) |

The same loop, pointed at a real open-weight model, is a few lines with a
serving library, shown here only to fix the shape, with details left to
Lesson 05:

```python
# Illustrative shape only: load a model once, then run the same
# autoregressive loop you just built. In production the loop is
# batched, cached, and streamed by a serving engine (Lesson 03/06);
# calling generate() per request is the toy's arrangement, kept
# here so the mapping from toy to real stays visible.
from transformers import AutoModelForCausalLM, AutoTokenizer

tokenizer = AutoTokenizer.from_pretrained("MODEL_ID")
model = AutoModelForCausalLM.from_pretrained("MODEL_ID")  # weights -> params in memory

prompt_ids = tokenizer("Inference predicts", return_tensors="pt").input_ids
out = model.generate(prompt_ids, max_new_tokens=32, do_sample=True, temperature=0.8)
print(tokenizer.decode(out[0]))
```

What does *not* map: scale. Your toy's weights fit in 169 floats and its
"GPU" is a Python list. A 7B model's weights are 14 GB in fp16, the
matrix multiply is a kernel launched across thousands of GPU cores, and
the loop above is reimplemented to batch many users' steps into single
kernel launches, because, per the bill, one read of the weights must
serve as many tokens as possible. That engineering is Lessons 03–06.

## Ship It

The artifact for this lesson is an inference-vocabulary checklist:
[`outputs/checklist-inference-vocabulary.md`](../outputs/checklist-inference-vocabulary.md), every term from this lesson defined in one place, each tied to the
line of the toy program that shows it, plus the questions to ask of any
inference bill you are handed. You can trust it because you just ran the
loop it describes.

## Key takeaways

- **Inference is a trained model run once per token.** Training adjusts the weights once, offline; inference reads them read-only, forever, and each generation step appends its own output to the next input (**autoregression**).
- **Text enters as integer token IDs**, via a tokenizer with a fixed vocabulary. Tokens are sub-word pieces, not words, which is why context limits and prices are quoted in tokens.
- **A model is a weight matrix; a step is a multiply.** One-hot × matrix in the toy, embeddings × matrices in a transformer. The output of a step is a **probability distribution** (logits → softmax), and a separate picking rule, greedy or sampled, chooses the token.
- **A transformer is an architecture, not a product**: stacked attention layers (Vaswani et al., 2017) that let each token weigh the whole context. Our bigram sees one token back; Lesson 02 fixes that.
- **B is billion dials; size = parameters × bytes each.** A 2B model in fp16 is 4 GB of weights (8 GB fp32, 1 GB int4), on disk and in running memory, before KV cache. Ask bytes-per-parameter before asking anything else.
- **The bill is memory bandwidth.** 7B parameters in fp16 = 14 GB read per token; at an assumed 100 GB/s that caps a lone user near 7 tokens/second. Batching, KV caching, quantization, and per-token pricing all follow from that one number.
