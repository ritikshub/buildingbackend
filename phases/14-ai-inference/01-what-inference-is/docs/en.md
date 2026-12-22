# What Inference Is: From a Prompt to the Next Token

> A language model answers one question, "which token comes next?", and a chatbot is that question asked in a loop.

## The Problem

Ask a chatbot for the capital of France and it says Paris. It feels like it looked the
fact up. Here is what a real model actually produced when we ran one on a laptop, in
plain Python, for this course (Lesson 08 has the script):

```console
'The capital of France is'
  ' the'          26.2%  ##########
  ' Paris'         9.4%  ####
  ' located'       7.3%  ###
  ' called'        4.4%  ##
  ' a'             3.9%  ##
```

There is no answer in there. There is a **list of 49,152 candidates with a probability
on each**, and the top one is not "Paris", it is "the". The model is not looking
anything up. It is predicting how this sentence would continue if somebody had written
it on a web page, and plenty of pages say "The capital of France is *the* ...".

Pick one token from that list, add it to the sentence, and ask again. Do that until you
have a paragraph. That loop is **inference**, and it explains most of what is strange
about AI systems from the backend side: why text arrives word by word, why the same
prompt can give two answers, why a confident answer can be wrong, and why the bill is
counted in tokens.

## The Concept

### The whole loop on one page

1. Cut the text into **tokens** (pieces of words) and turn each into an integer.
2. Multiply by the model's numbers.
3. Get a probability for every token in the vocabulary.
4. Pick one.
5. Add it to the text and go back to step 2.

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 270" width="100%" style="max-width:720px" role="img" aria-label="The generation loop. Context tokens 'the model' go into the model, which returns probabilities: reads 0.67, predicts 0.33. One token, reads, is picked. An arrow carries it back to the start, where it is appended to the context for the next step.">
  <defs>
    <marker id="p14a-a" markerWidth="9" markerHeight="9" refX="6" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="currentColor"/></marker>
    <marker id="p14a-b" markerWidth="9" markerHeight="9" refX="6" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="#c94a12"/></marker>
  </defs>
  <g font-family="'JetBrains Mono', ui-monospace, monospace" font-size="13" fill="currentColor">
    <text x="380" y="26" text-anchor="middle" font-size="14" font-weight="700">The output becomes part of the next input</text>
    <rect x="20" y="70" width="170" height="60" rx="8" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/>
    <text x="105" y="95" text-anchor="middle">context</text>
    <text x="105" y="115" text-anchor="middle" fill-opacity="0.75">the model</text>
    <rect x="240" y="70" width="130" height="60" rx="8" fill="#c94a12" fill-opacity="0.12" stroke="#c94a12" stroke-width="1.7"/>
    <text x="305" y="95" text-anchor="middle">model</text>
    <text x="305" y="115" text-anchor="middle" fill-opacity="0.75">read-only</text>
    <rect x="420" y="70" width="150" height="60" rx="8" fill="#0fa07f" fill-opacity="0.12" stroke="#0fa07f" stroke-width="1.7"/>
    <text x="495" y="95" text-anchor="middle">reads    .67</text>
    <text x="495" y="115" text-anchor="middle">predicts .33</text>
    <rect x="620" y="70" width="120" height="60" rx="8" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/>
    <text x="680" y="95" text-anchor="middle">pick one</text>
    <text x="680" y="115" text-anchor="middle" font-weight="700" fill="#c94a12">reads</text>
    <path d="M190 100 L232 100" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14a-a)"/>
    <path d="M370 100 L412 100" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14a-a)"/>
    <path d="M570 100 L612 100" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14a-a)"/>
    <path d="M680 130 L680 190 L105 190 L105 138" fill="none" stroke="#c94a12" stroke-width="1.8" marker-end="url(#p14a-b)"/>
    <text x="392" y="182" text-anchor="middle">append "reads", run everything again</text>
    <text x="392" y="236" text-anchor="middle" fill-opacity="0.75">one lap = one token. A 500-token answer is 500 laps, in order.</text>
  </g>
</svg>
```

Generating text by feeding each output back in is called **autoregression**. Three
things a backend engineer cares about follow directly:

- **You cannot parallelise one answer.** Lap 7 needs the token picked in lap 6.
- **Nobody knows the length up front.** "Stop" is just another token the model may pick,
  so you need a maximum, a timeout, and a way to cancel.
- **Cost follows tokens, not requests.** One request can cost 5 laps or 5,000.

### A model you can hold in your hand

Our toy model reads five sentences and counts which word follows which. That is all. The
counts are its **weights**, the numbers a model is made of:

```console
== 2 · TRAINING (TOY SCALE): COUNT WHAT FOLLOWS WHAT ==
  corpus: 5 sentences, 35 tokens
  weights matrix: 13 x 13 = 169 numbers, of which 20 are non-zero
  row 'the' (what followed 'the', counted):
    {'model': 3, 'next': 3}
```

After "the" it has seen "model" three times and "next" three times. So asked what
follows "the", it says 50% and 50%. Look at the generation run:

```console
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
  same weights, same prompt: greedy is deterministic, sampling
  is a lottery over the same probabilities. The model never
  changed -- only the picking rule did.
```

Two things to notice. The first two lines use the same model as the last two. Only the
**picking rule** differs. *Greedy* always takes the top candidate, so it says the same
thing every time. *Sampling* rolls a weighted die, so seed 42 and seed 1 disagree. "The
AI said something different yesterday" is the die, not a bug.

And "inference predicts the model reads tokens" is nonsense, because this model only
ever sees **one word back**. By the time it reaches "the", it has forgotten that the
sentence was about inference. Lesson 02 fixes that, and the fix is called a transformer.

### From scores to probabilities: softmax by hand

A real model does not store tidy percentages. It outputs a raw score for each token,
called a **logit**, which can be any number, even negative. **Softmax** turns scores
into probabilities. Take three scores, 2, 1 and 0:

| Token | Score | e^score | Divide by the total (11.107) |
|---|---|---|---|
| A | 2 | 7.389 | 0.665 |
| B | 1 | 2.718 | 0.245 |
| C | 0 | 1.000 | 0.090 |
| | | **11.107** | **1.000** |

Raising *e* to the score makes everything positive; dividing by the total makes it add
up to 1. A gap of one point always means "e times more likely", about 2.7 times. You
will use that in Lesson 04, where temperature stretches and squeezes the gaps.

### Training writes the numbers, inference only reads them

For our toy, training was counting. For a real model it is a practice loop:

1. Show the model real text with the end hidden.
2. Let it predict the next token.
3. Compare with the token that really came next. The size of the miss is the **loss**.
4. Nudge every weight a tiny amount in the direction that shrinks the loss (**gradient
  descent**), and repeat over trillions of tokens.

**Pretraining** does this on raw text. **Fine-tuning** is a second, much smaller round
on examples of good answers, which is what turns a text-continuer into an assistant. The
model that preferred "the" over "Paris" above has only had the first round.

| | Training | Inference |
|---|---|---|
| Weights | changed constantly | never change |
| Happens | once per model version | every token of every request |
| Looks like | a batch job for weeks | a service with an on-call rota |

So a model does not learn from your chat while you use it. It also has no table of facts
to check against. It produces likely text, and likely text is sometimes false. That is a
**hallucination**, and it comes from how the thing works, so you design around it rather
than wait for a patch.

### What "7B" tells you, and what it leaves out

**B is billion**, so 7B means 7,000,000,000 weights (700 crore). Multiply by the bytes
each one takes and you have the file size:

| Format | Bytes per weight | 2B model | 7B model | 70B model |
|---|---|---|---|---|
| fp32 | 4 | 8 GB | 28 GB | 280 GB |
| fp16 / bf16 | 2 | 4 GB | 14 GB | 140 GB |
| int8 | 1 | 2 GB | 7 GB | 70 GB |
| int4 | 0.5 | 1 GB | 3.5 GB | 35 GB |

This is not an estimate. The real model from the top of this page has 134,515,008
weights at 2 bytes each. That is 269,030,016 bytes, plus a 30,536-byte header, and the
file on the server is exactly 269,060,552 bytes.

What "7B" leaves out is the precision, so always ask for it. And if the model card says
**mixture of experts**, only part of the weights are used for any one token: all of them
must fit in memory, but fewer are read per lap.

### The bill: every token reads the whole file

Here is the fact the rest of this phase is built on. To produce one token, the model
multiplies by (nearly) every weight it has. So **every weight has to travel from memory
to the processor, for every token**. A 7B model in fp16 moves 14 GB per token:

```console
== 5 · THE BILL: WEIGHTS ARE BYTES, AND EVERY TOKEN READS THEM ==
  toy model: 169 parameters
  real models, parameters -> bytes held in memory:
        params    fp32 (4 B)    fp16 (2 B)    int8 (1 B)
    1,000,000,000           4 GB           2 GB           1 GB
    7,000,000,000          28 GB          14 GB           7 GB
    70,000,000,000         280 GB         140 GB          70 GB
  a 7B model in fp16 is 14 GB, and one token reads all of it once:
    machine                         reads   per token         at most
    round number for a laptop    100 GB/s    140.0 ms        7 tok/s
    MacBook, base M5 chip        153 GB/s     91.5 ms       11 tok/s
    NVIDIA H100 (SXM)           3350 GB/s      4.2 ms      239 tok/s
  That is one user, before any arithmetic. The rest of the phase
  is about reading fewer bytes per token or sharing each read.
```

Think about the laptop row. The chip can do trillions of multiplications a second and it
does not help, because it spends its time waiting for numbers to arrive. This limit is
**memory bandwidth**, and it is why GPUs with expensive, fast memory run the AI
industry. Every technique ahead attacks this one line: serve many users per read (Lesson
03), make the weights smaller (Lesson 05), or get several tokens out of one read (Lesson
09).

### Can you run it yourself? Open and closed models

- **Closed**: the weights are private and you call an API, paying per token.
- **Open-weight**: you can download the file and run it. The licence still decides what
  you may do with it. Llama, Qwen, Mistral and Gemma are the usual names.
- **Fully open**: weights, training data and code are all published. OLMo and the SmolLM
  family used in this course are examples.

"Open" in a headline can mean any of the last two. Ask: can I download it, does it fit
in my memory, and does the licence allow my use?

### Who does this for a living

- **Inference engineers** work on the engine itself: batching, quantization, GPU fleets.
  Lessons 03, 05 and 09 are their vocabulary.
- **Backend engineers around models** build gateways, limits, streaming and billing.
  That is Lesson 06, plus everything in Phases 1 to 13.
- **Applied AI engineers** build products on top: search, tools, evaluation. Lessons 10
  and 11.

A project worth showing: run an open model locally (Lesson 08), put your own gateway in
front of it (Lesson 06), measure tokens per second, change one thing, and measure again.

## Build It

[`code/toy_inference.py`](code/toy_inference.py) is the full loop in one file. The part
to read is the generator, because every serving engine in the world is an optimised
version of it:

```python
for step in range(1, max_new + 1):
    row = probs[index[out[-1]]]            # what followed the last word?
    if mode == "greedy":
        nxt = max(range(size), key=lambda i: row[i])
    else:
        ...                                # weighted die roll
    out.append(vocab[nxt])                 # the output becomes the input
    if vocab[nxt] == ".":
        break
```

```bash
python3 phases/14-ai-inference/01-what-inference-is/code/toy_inference.py
```

**Change one thing.** Add the sentence `"the model reads the model ."` to `CORPUS` three
times and run it again. Greedy decoding now gets stuck repeating itself. Real models do
this too, and Lesson 04 shows one doing it.

## Use It

| In the toy | In production |
|---|---|
| Split on words and punctuation | A learned tokenizer that handles any text (Lesson 07) |
| 13 x 13 table of counts | Billions of weights in a safetensors or GGUF file (Lesson 08) |
| Looks at one previous word | Attention over the whole context (Lesson 02) |
| `generate()` for one user | An engine such as vLLM or llama.cpp running many users per step (Lesson 03) |
| greedy or seeded die | `temperature`, `top_p` and friends (Lesson 04) |

With a library, the same loop is four lines:

```python
from transformers import AutoModelForCausalLM, AutoTokenizer

name = "HuggingFaceTB/SmolLM2-135M"
tokenizer = AutoTokenizer.from_pretrained(name)
model = AutoModelForCausalLM.from_pretrained(name)

ids = tokenizer("The capital of France is", return_tensors="pt").input_ids
print(tokenizer.decode(model.generate(ids, max_new_tokens=12)[0]))
```

## Ship It

[`outputs/checklist-inference-vocabulary.md`](../outputs/checklist-inference-vocabulary.md)
has every term from this lesson in one line each, and the questions to ask when someone
hands you a model and a bill.

## Key takeaways

- **A model outputs probabilities, not answers.** Asked for the capital of France, a
  real one put "the" at 26% and "Paris" at 9%.
- **Generation is a loop that feeds itself.** One lap per token, in order, with no known
  end.
- **Greedy repeats itself, sampling rolls a die.** The model is the same; only the
  picking rule differs.
- **Inference never changes the weights.** It does not learn from your chat, and it has
  no fact table to check.
- **File size = weights x bytes per weight.** Always ask what "7B" is stored in.
- **Every token reads every weight.** 14 GB per token at 100 GB/s is 7 tokens a second,
  however fast the chip is.
