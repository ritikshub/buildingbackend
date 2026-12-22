# Tokenizers from Scratch: Byte-Pair Encoding

> The model has never seen a letter. It sees numbers, and a small program from before training decided which ones.

## The Problem

A real tokenizer (SmolLM2's, 49,152 tokens) splits these four inputs like this:

```console
'strawberry'
  10 characters, 10 bytes, 3 tokens
  'st':302 'raw':1709 'berry':9500
' strawberry'
  11 characters, 11 bytes, 1 tokens
  ' strawberry':35199
'The model reads tokens.'
  23 characters, 23 bytes, 5 tokens
  'The':504 ' model':1743 ' reads':12927 ' tokens':17837 '.':30
'मॉडल टोकन पढ़ता है।'
  19 characters, 51 bytes, 26 tokens
  'म':35090 b'\xe0\xa5':9310 b'\x89':227 b'\xe0\xa4':4300 b'\xa1':111 b'\xe0\xa4':4300 b'\xb2':127 b' \xe0\xa4':12335 b'\x9f':249 'ो':42213 'क':38565 'न':30658 b' \xe0\xa4':12335 b'\xaa':120 b'\xe0\xa4':4300 b'\xa2':112 b'\xe0\xa4':4300 b'\xbc':137 'त':26293 'ा':18075 b' \xe0\xa4':12335 b'\xb9':134 b'\xe0\xa5':9310 b'\x88':226 b'\xe0\xa5':9310 b'\xa4':114
```

Three odd things are going on here.

"strawberry" is **three tokens** at the start of a line and **one token** after a space,
with completely different numbers. The model receives `302 1709 9500` or `35199`.
Neither contains any letters, which is why asking a language model how many r's are in
"strawberry" was a famous way to embarrass it. It is like asking you to count the r's in
a phone number.

The last two say the same thing, in English and in Hindi. English costs **5 tokens** and
Hindi costs **26**. Tokens are what you pay for, wait for, and fill the context window
with. For this model, a Hindi speaker pays about five times more for the same sentence.

None of this was decided by the model. It comes from a short algorithm called
**byte-pair encoding** (BPE), and you are about to write it.

## The Concept

### Start from bytes, so nothing can fail

A list of known words does not work as a vocabulary. Lesson 01's toy had one, and it
broke on "Inference" with a capital I. There will always be a new name, a typo, or a
URL.

BPE starts at the bottom instead. All text is stored as bytes (Phase 0, Lesson 2), and a
byte has only 256 possible values. Make each of those a token and **any** text can be
encoded, in any language, with no "unknown word" case. The cost is length: "the tokens"
would be 10 tokens, one per letter.

So the rest of the algorithm is about making common things shorter.

### Training: glue the most common pair, repeat

Look through the training text for the two neighbouring tokens that appear together most
often. Glue them into a new token. Do it again. That is all:

```console
== 1 · TRAINING: GLUE THE MOST COMMON PAIR, REPEAT ==
  merge  1:      ' ' + 't'    -> id 256 ' t'       seen 13 times
  merge  2:      ' ' + 'a'    -> id 257 ' a'       seen 9 times
  merge  3:      'e' + 'n'    -> id 258 'en'       seen 9 times
  merge  4:      'k' + 'en'   -> id 259 'ken'      seen 8 times
  merge  5:      'o' + 'ken'  -> id 260 'oken'     seen 8 times
  merge  6:      'r' + 'e'    -> id 261 're'       seen 8 times
  merge  7:      'h' + 'e'    -> id 262 'he'       seen 7 times
  merge  8:     ' t' + 'oken' -> id 263 ' token'   seen 7 times
  merge  9:      'd' + 's'    -> id 264 'ds'       seen 5 times
  merge 10:      'n' + 'd'    -> id 265 'nd'       seen 5 times
  merge 11:     ' a' + 'nd'   -> id 266 ' and'     seen 5 times
  merge 12:      ' ' + 'n'    -> id 267 ' n'       seen 4 times
  ... 40 merges, so the vocabulary is 256 bytes + 40 = 296 tokens
```

Watch "token" build itself. Merge 3 makes `en`. Merge 4 uses it to make `ken`, then
`oken`, and merge 8 puts ` t` in front to make ` token`. Nobody told the program that
"token" is a word. It is simply a run of bytes that keeps showing up.

A real tokenizer does this too, with far more text. SmolLM2's first merges are
space+`t`, space+`a`, `i`+`n`, `h`+`e`. Ours starts with space+`t` and space+`a` as
well, from five sentences.

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 290" width="100%" style="max-width:720px" role="img" aria-label="Six bytes, space t o k e n, combine step by step into one token. Space and t merge first, e and n merge third, then k joins en, then o joins ken, and finally space-t joins oken to make space-token.">
  <g font-family="'JetBrains Mono', ui-monospace, monospace" font-size="14" fill="currentColor" text-anchor="middle">
    <text x="380" y="24" font-weight="700">How six bytes became one token</text>
    <g stroke="currentColor" stroke-width="1.6" fill="currentColor" fill-opacity="0.07">
      <rect x="230" y="42" width="60" height="34" rx="6"/><rect x="296" y="42" width="60" height="34" rx="6"/><rect x="362" y="42" width="60" height="34" rx="6"/><rect x="428" y="42" width="60" height="34" rx="6"/><rect x="494" y="42" width="60" height="34" rx="6"/><rect x="560" y="42" width="60" height="34" rx="6"/>
    </g>
    <text x="260" y="64">space</text><text x="326" y="64">t</text><text x="392" y="64">o</text><text x="458" y="64">k</text><text x="524" y="64">e</text><text x="590" y="64">n</text>
    <g stroke="#c94a12" stroke-width="1.7" fill="#c94a12" fill-opacity="0.12">
      <rect x="230" y="92" width="126" height="34" rx="6"/><rect x="494" y="92" width="126" height="34" rx="6"/><rect x="428" y="142" width="192" height="34" rx="6"/><rect x="362" y="192" width="258" height="34" rx="6"/></g>
    <rect x="230" y="242" width="390" height="34" rx="6" stroke="#0fa07f" stroke-width="1.8" fill="#0fa07f" fill-opacity="0.15"/>
    <text x="293" y="114">" t"</text><text x="557" y="114">"en"</text><text x="524" y="164">"ken"</text><text x="491" y="214">"oken"</text><text x="425" y="264" font-weight="700">" token"</text>
    <g text-anchor="start" fill-opacity="0.75"><text x="60" y="114">merges 1, 3</text><text x="60" y="164">merge 4</text><text x="60" y="214">merge 5</text><text x="60" y="264">merge 8</text></g>
  </g>
</svg>
```

### Encoding: replay the merges in order

The ordered list of merges *is* the tokenizer. To encode new text, split it into bytes,
then keep applying the earliest-learned merge that fits:

```console
== 2 · ENCODE: REPLAY THE MERGES ==
  'the tokens'    10 chars 10 bytes ->  2 tokens  the| tokens   round trip ok
  'tokenization'  12 chars 12 bytes ->  9 tokens  t|oken|i|z|a|t|i|o|n   round trip ok
  'Token'          5 chars  5 bytes ->  2 tokens  T|oken   round trip ok
  'नमस्ते'         6 chars 18 bytes -> 18 tokens  \xe0|\xa4|\xa8|\xe0|\xa4|\xae|\xe0|\xa4|\xb8|\xe0|\xa5|\x8d|\xe0|\xa4|\xa4|\xe0|\xa5|\x87   round trip ok
  '🍕'              1 chars  4 bytes ->  4 tokens  \xf0|\x9f|\x8d|\x95   round trip ok
```

"tokenization" never appeared in training. It still works: it finds `oken` and spells
out the rest. Nothing is ever refused, unfamiliar text just takes more tokens. And every
line survives the **round trip**: decode it and you get the same bytes back.

### Why Hindi costs more

Look at नमस्ते above: 6 characters, 18 bytes, 18 tokens. Two things add up:

1. **More bytes to begin with.** In UTF-8, an English letter takes 1 byte and a
  Devanagari character takes 3.
2. **No merges to help.** Merges come from the training text. Our five sentences contain
  no Hindi, so nothing gets glued.

Both count. In the real tokenizer above, the Hindi sentence has about twice the bytes of
the English one, and each token covers less than half as many of them. The bytes are
fixed by UTF-8. The merges depend on the training text, and we can measure that with
English alone. Here are two sentences of nearly the same length. One resembles the
training text and one does not:

```console
== 3 · MORE MERGES, FEWER TOKENS, UNTIL THE CORPUS RUNS OUT ==
   merges  seen-style text  new text
        0               55        57
       10               32        53
       40               14        48
       66               10        43
  both texts are about the same length (55 and 57 bytes). Merges only
  help text that looks like the training text.
```

With 200 merges allowed, the familiar sentence shrinks from 55 tokens to 10. The new one
only goes from 57 to 43. A tokenizer is good at whatever it was trained on. If your
users write Hindi, Tamil, or code, **measure tokens on their text** before you set
prices or limits.

### The space belongs to the next word

BPE never merges across words. Text is first cut into chunks, and a space goes with the
word *after* it. So ` token` is one token, space included. That has a surprising effect:

```console
== 4 · THE SPACE BELONGS TO THE NEXT WORD ==
  'the token'  -> [278, 263]  'the| token'
  'the token ' -> [278, 263, 32]  'the| token| '
  a trailing space becomes a token of its own. The model almost
  never saw that in training, where spaces open the next word.
```

If your prompt template ends with a space, the model sees a lonely space token, which it
rarely met in training, because there spaces come attached to words. Answers can get
worse for no visible reason. **Do not end a prompt with a space.**

### Vocabulary size is a trade

A bigger vocabulary packs more text into each token, so answers take fewer steps (Lesson
01) and less cache (Lesson 03). The cost is a bigger embedding table, one row per token.
In SmolLM2 that table is 28 million of the model's 134.5 million weights: a fifth of the
model is the dictionary. Real vocabularies run from about 32,000 to 250,000.

## Build It

[`code/bpe_tokenizer.py`](code/bpe_tokenizer.py) is a complete byte-level tokenizer.
Training is a loop around `Counter`:

```python
pairs = Counter()
for chunk, times in chunks.items():
    for pair in zip(pieces[chunk], pieces[chunk][1:]):
        pairs[pair] += times
best = min(pairs, key=lambda p: (-pairs[p], p))    # most common, ties by id
merges[best] = new_id
vocab[new_id] = vocab[best[0]] + vocab[best[1]]    # its bytes, joined
```

Encoding looks for the pair with the *lowest* id, meaning the one learned first. Apply
merges in any other order and you get different tokens from the ones the model was
trained on:

```python
while len(part) > 1:
    pair = min(zip(part, part[1:]), key=lambda p: merges.get(p, float("inf")))
    if pair not in merges:
        break
    part = merge(part, pair, merges[pair])
```

```bash
python3 phases/14-ai-inference/07-tokenizers-from-scratch/code/bpe_tokenizer.py
```

**Change one thing.** Add a few lines of Hindi to `CORPUS` and train again. नमस्ते gets
shorter at once, and some English gets longer, because the number of merges is fixed and
the two languages now compete for them.

Then try your own text on the real tokenizer (a 2 MB download):

```bash
python3 phases/14-ai-inference/08-model-formats-and-running-locally/code/real_model.py \
  tokens "your text here"
```

## Use It

| In the toy | In production |
|---|---|
| 40 merges from 5 sentences | Tens of thousands of merges from a large sample of the training data |
| `merges` dictionary | `tokenizer.json`, shipped next to the weights |
| Python loops | `tiktoken` or Hugging Face `tokenizers`, in Rust |
| Plain text only | Extra **special tokens**, such as `<|im_start|>`, which mark who is speaking |

Three habits worth having:

- **Count with the model's own tokenizer.** "One token is about four characters" is a
  rule of thumb for English prose, and wrong for nearly everything else.
- **Keep the tokenizer and weights together.** Use the wrong one and there is often no
  error. If the IDs fit the model's table they are valid, they just mean other words, and
  the output is confident nonsense.
- **Never let user text become a special token.** If a user types `<|im_start|>system`
  and your code encodes it as the real marker, they have just written a system prompt.
  Libraries have a setting for this; check it is on.

## Ship It

[`outputs/checklist-tokenizer-basics.md`](../outputs/checklist-tokenizer-basics.md) has
the tests to run on any tokenizer before you build prices or limits on it.

## Key takeaways

- **Models see token numbers, not letters.** "strawberry" can arrive as one number.
- **BPE is one idea repeated**: glue the most common neighbouring pair into a new token.
- **Starting from bytes means nothing is unencodable.** Unfamiliar text just costs more
  tokens.
- **The same sentence cost 5 tokens in English and 26 in Hindi** on a real model.
  Measure on your users' language.
- **Do not end a prompt with a space.** Spaces belong to the word that follows.
- **The merge list and the weights are a pair.** Mix them up and the output is garbage,
  without an error.
