# Tokenizers from Scratch: Byte-Pair Encoding

> Start from bytes, merge the most frequent neighbors, repeat, a vocabulary learned from the text itself.

## The Problem

Lesson 01's tokenizer was a regex that split on word boundaries, and it
immediately produced an embarrassment: the word `Inference` with a
capital I was *not in the vocabulary* (ID −1). A word-level tokenizer has
to know every word in advance, impossible for open-ended text, typos,
new names, URLs, and code.

Real tokenizers solve this with **byte-pair encoding (BPE)**: start
from the smallest possible pieces (bytes), then repeatedly merge the
most frequent adjacent pair into a new token, learning a vocabulary
from data. Common chunks like ` the` become single tokens; rare words
decompose into sub-word pieces; and because bytes are the floor, *any*
text encodes to something. This lesson trains a BPE tokenizer by hand
on five sentences and watches `token` and `tokens` emerge as learned
units, then prices the trade-off a bigger vocabulary makes.

## The Concept

### Start at bytes: nothing is unencodable

UTF-8 text is bytes; there are 256 possible byte values, all of them
valid tokens. Starting there guarantees a floor: the Greek letter π is
two bytes (207, 128) and an emoji is four, exotic to a
word tokenizer, ordinary here. Every other token in the vocabulary is
built by merging neighbors, so the full vocabulary is: 256 byte tokens
+ every learned merge.

### Pretokenization: merges respect word boundaries

Before merging, text is split by a simple regex into chunks (words with
their leading space attached, punctuation, whitespace runs). Merges
never cross chunk boundaries. GPT-style tokenizers attach the space to
the *following* word (`" the"`, not `"the "`), which is why tokens in
APIs visibly begin with spaces. Pretokenization is a cheap guardrail:
it stops the learner wasting merges on cross-word accidents and keeps
word starts recognizable.

### Training: merge the most frequent pair, in rank order

Training counts adjacent pairs across the corpus (weighted by word
frequency), merges the winner into a new token, and recounts. The
sequence of merges, their *rank order*, is the tokenizer: encoding
replays the merges in learned order. This lesson's run on five
sentences learns, in order:

```text
  merge  1: 'r' + 'e' -> 're'        (count 9)
  merge  2: 't' + 'o' -> 'to'        (count 8)
  merge  3: 'to' + 'k' -> 'tok'      (count 8)
  merge  4: 'tok' + 'e' -> 'toke'    (count 8)
  merge  5: 'toke' + 'n' -> 'token'  (count 8)
  merge  8: 'token' + 's' -> 'tokens' (count 5)
```

Watch merges 2–5 chain: `t+o`, then `to+k`, then `+e`, then `+n`, the
word `token` assembles itself piece by piece because each intermediate
pair is frequent. With more merges and a bigger corpus the same process
learns ` the`, `ing`, `tion`, whole common words, and sub-word pieces
for the rest. Merges behave like abbreviations a group chat invents
(`ttyl`, `omg`): pairings used often enough earn a shortcut token.
Encoding an unseen word (` inference`) falls back through
the same merges to whatever pieces exist, never an error, just more
tokens.

### The trade-off: vocabulary size is a serving decision

Every token saved is one inference step not run (Lesson 01) and one
KV-cache slot not filled (Lesson 03):

```text
  as characters: 54 symbols
  as BPE tokens (10 toy merges): 33 tokens
```

With only 10 merges the toy already compresses 54 symbols to 33 tokens;
production vocabularies (32k–256k merges) compress far harder. The
costs land elsewhere: a bigger vocabulary means a bigger embedding
table (vocab × d_model parameters. Lesson 05's bill), rarer tokens
that each get less training data, and worse behavior on text whose
statistics differ from the training corpus (code and non-English text
typically tokenize longer per character, a fairness and billing fact
worth knowing before quoting per-character prices). There is no free
lunch, only a dial: vocabulary size trades step count against table
size and tail quality.

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 320" width="100%" style="max-width:720px" role="img" aria-label="BPE training and encoding. Training starts from byte tokens, repeatedly counts adjacent pairs in the corpus, and merges the most frequent pair into a new token, building tokens like to, tok, toke, token. Encoding pretokenizes text, starts from bytes, and replays the learned merges in rank order. Unseen words fall back to smaller pieces.">
  <defs>
    <marker id="p14g-ar" markerWidth="9" markerHeight="9" refX="6" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="currentColor"/></marker>
  </defs>
  <text x="380" y="26" text-anchor="middle" font-family="'JetBrains Mono', ui-monospace, monospace" font-size="14" font-weight="700" fill="currentColor">Merge the most frequent pair; encode by replaying merges in order</text>
  <g font-family="'JetBrains Mono', ui-monospace, monospace" font-size="13" fill="currentColor">
    <rect x="20" y="60" width="190" height="56" rx="8" fill="#c94a12" fill-opacity="0.12" stroke="#c94a12" stroke-width="1.7"/>
    <text x="115" y="84" text-anchor="middle">train: count pairs</text>
    <text x="115" y="103" text-anchor="middle" fill-opacity="0.7">t+o is most frequent</text>
    <rect x="250" y="60" width="220" height="56" rx="8" fill="#0fa07f" fill-opacity="0.12" stroke="#0fa07f" stroke-width="1.7"/>
    <text x="360" y="84" text-anchor="middle">merge -&gt; new token 'to'</text>
    <text x="360" y="103" text-anchor="middle" fill-opacity="0.7">repeat: tok, toke…</text>
    <rect x="510" y="60" width="230" height="56" rx="8" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/>
    <text x="625" y="84" text-anchor="middle">vocab = bytes + merges</text>
    <text x="625" y="103" text-anchor="middle" fill-opacity="0.7">merges in rank order</text>
    <line x1="214" y1="88" x2="240" y2="88" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14g-ar)"/>
    <line x1="474" y1="88" x2="506" y2="88" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14g-ar)"/>
    <rect x="120" y="160" width="260" height="56" rx="8" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/>
    <text x="250" y="184" text-anchor="middle">encode: bytes, replay merges</text>
    <text x="250" y="203" text-anchor="middle" fill-opacity="0.7">unseen word -&gt; smaller pieces</text>
    <rect x="420" y="160" width="240" height="56" rx="8" fill="#0fa07f" fill-opacity="0.12" stroke="#0fa07f" stroke-width="1.7"/>
    <text x="540" y="184" text-anchor="middle">token IDs to the model</text>
    <text x="540" y="203" text-anchor="middle" fill-opacity="0.7">fewer tokens = fewer steps</text>
    <path d="M625,116 L625,140 L540,140 L540,156" fill="none" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14g-ar)"/>
    <line x1="384" y1="188" x2="410" y2="188" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14g-ar)"/>
    <text x="380" y="272" text-anchor="middle" fill-opacity="0.7">bytes at the bottom: nothing is unencodable</text>
  </g>
</svg>
```

## Build It

[`code/bpe_tokenizer.py`](code/bpe_tokenizer.py) pretokenizes with a
regex, counts pairs weighted by word frequency, merges 10 times, then
encodes by replaying the merge list in order. The training loop's core:

```python
pair_counts = Counter()
for word, count in words.items():
    pieces = splits[word]
    for pair in zip(pieces, pieces[1:]):
        pair_counts[pair] += count
best = max(pair_counts, key=lambda p: (pair_counts[p], p))
merges.append((best, pair_counts[best]))   # rank = position in this list
```

Two details to notice. Tie-breaking is explicit (`(count, pair)`),
production trainers break ties deterministically too, because merge
order *is* the encoding. And encoding is a pure replay: no corpus, no
counts, just the ordered merge list, which is why a tokenizer ships as
a small merges/vocabulary file next to the weights (Lesson 08).

Run it:

```bash
python3 phases/14-ai-inference/07-tokenizers-from-scratch/code/bpe_tokenizer.py
```

```console
  merge  5: 'toke' + 'n' -> 'token'  (count 8)
  merge  8: 'token' + 's' -> 'tokens' (count 5)

  ' tokens'    -> [' ', 'tokens']
  unseen-ish ' inference' -> [' ', 'i', 'n', 'f', 'e', 're', 'n', 'c', 'e']

  20 characters -> 23 bytes. ... every byte value 0-255 is a guaranteed token

  as characters: 54 symbols
  as BPE tokens (10 toy merges): 33 tokens
```

## Use It

| Toy (this lesson) | Production equivalent |
|---|---|
| Regex pretokenization, space attached to next word | GPT-style pretoken regex; merges never cross its boundaries |
| Byte/character start alphabet | Byte-level BPE: 256 guaranteed byte tokens, then merges |
| 10 merges, 33-token vocabulary | 32k–256k merges trained on web-scale corpora; ships as merges.txt + vocab (or one JSON) |
| `encode()` replaying merges in order | Tokenizer libraries (tiktoken, Hugging Face tokenizers), same replay, in Rust/C++ for speed over megabytes of text |
| Unseen word → smaller pieces | Universal: no `[UNK]` failure mode for byte-level BPE (older WordPiece models had one) |
| 54 chars → 33 tokens | Why APIs bill and limit in tokens: token count is the work, char count is not |

Senior notes the toy surfaces honestly: training BPE over billions of
tokens makes naive recounting untenable (real trainers use incremental
pair counts); merge rank interacts with pretokenization choices in
token-quality bugs (the famous "tokenizer artifacts" are usually
pretokenizer or byte-fallback edge cases); and multilingual text
tokenizes unevenly because merges were learned mostly from English,
measure tokens-per-character on *your* traffic before pricing by the
character.

## Ship It

The artifact is a tokenizer checklist:
[`outputs/checklist-tokenizer-basics.md`](../outputs/checklist-tokenizer-basics.md), BPE terms in plain words, the compression/billing consequences, and
the checks to run on any tokenizer that arrives with a model. Its
counts are this lesson's run.

## Key takeaways

- **BPE learns the vocabulary from data**: start from bytes, repeatedly merge the most frequent adjacent pair; the ordered merge list *is* the tokenizer.
- **Pretokenization fences merges inside chunks** (words with leading spaces), which is why tokens visibly start with spaces.
- **Byte-level start means nothing is unencodable**: rare and unseen text decomposes into smaller pieces, more tokens, never an error.
- **Vocabulary size trades step count against table size**: bigger vocabularies shorten generation (fewer decode steps, less KV cache) but grow the embedding matrix and thin out rare-token training.
- **Tokens are the unit of work and billing**: measure tokens-per-character on your own traffic (language, code, logs differ) before quoting character-based prices.
