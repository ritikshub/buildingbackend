# Embeddings and Vector Search

> Give every piece of text a position in space, so that "find similar" becomes "find nearby".

## The Problem

A customer types "I want my money back". Your help page is titled "Refund policy". A
keyword search finds nothing, because the two share no words.

You need search that works on meaning. The trick is to turn text into a list of numbers
such that similar meanings get similar numbers. That list is an **embedding**. It sounds
far-fetched, so look at a real one. A language model keeps one vector of 576 numbers for
each token it knows (Lesson 02). We picked a few tokens and asked which others are
closest:

```console
' Tuesday' -> ' Wednesday' 0.94, ' Thursday' 0.92, ' Monday' 0.92, ' Friday' 0.85, ' Saturday' 0.84, ' Sunday' 0.80   (49,152 vectors scanned in 620 ms)
' seven' -> ' eight' 0.89, ' six' 0.89, ' nine' 0.88, ' five' 0.84, ' four' 0.79, ' twelve' 0.75   (49,152 vectors scanned in 629 ms)
' king' -> ' King' 0.84, 'King' 0.73, ' kings' 0.72, ' queen' 0.62, ' Queen' 0.62, ' emperor' 0.60   (49,152 vectors scanned in 1459 ms)
' python' -> ' Python' 0.84, 'python' 0.81, 'Python' 0.79, ' Django' 0.67, ' dataframe' 0.65, ' java' 0.65   (49,152 vectors scanned in 856 ms)
' car' -> ' Car' 0.67, ' cars' 0.65, 'Car' 0.59, ' vehicle' 0.55, 'car' 0.55, ' automobile' 0.49   (49,152 vectors scanned in 542 ms)
```

Nobody typed in the days of the week. The model was trained to predict the next token,
and words that appear in the same places ended up near each other. "Python" the language
is near Django and Java, and there is not a snake in sight, which tells you what kind of
text it read.

This lesson uses that idea to build search, then deals with the two problems you meet in
production: it is slow at scale, and filters can quietly break it.

## The Concept

### Cosine: compare directions, ignore length

How close are two lists of numbers? Multiply them position by position and add (the dot
product from Lesson 02), then divide by both lengths. That is **cosine similarity**. 1
means the same direction, 0 means unrelated, and below 0 means they point away from each
other:

```console
== 1 · COSINE BY HAND: DIRECTION, NOT LENGTH ==
  [3, 4] . [6, 8] =  50   lengths 5 and 10   cosine = 50 / 50 = 1.0
  [3, 4] . [4, -3] =   0   lengths 5 and 5   cosine = 0 / 25 = 0.0
  [6, 8] is twice as long as [3, 4] and still scores 1.0.
```

Ignoring length is useful because a long document should not win just for being long. In
practice every vector is scaled to length 1 when it is stored. Then the division is
already done, and comparing two vectors is a single dot product.

### Spelling is not meaning

Our toy embedder needs no training. It breaks words into three-letter pieces and gives
each piece a fixed random direction, so words that share letters end up close. That
handles endings well:

```console
== 3 · WHERE SPELLING RUNS OUT ==
  cos('cache', 'caching') = 0.50
  cos('car', 'cart') = 0.52
  cos('car', 'automobile') = -0.23
  cos('refund', 'money back') = 0.22
  'cart' beats 'automobile' because these vectors only know
  letters. A trained model puts 'car' next to 'automobile'.
```

"cache" finds "caching". But "car" is close to "cart" and far from "automobile", which
is wrong in the way that matters. The real model's table does put ` automobile` among
the nearest neighbours of ` car`. **Learned vectors know what words are used for. Ours
only know how they are spelled.**

The toy search shows both sides:

```console
== 2 · BRUTE FORCE SEARCH: EVERY DOCUMENT, EVERY QUERY ==
  query: 'caches and caching'
     0.383  caching   caching tokens in a language model avoids recomputing keys and values
     0.230  queue     a message queue buffers jobs between producers and workers
     0.119  tokens    tokenizers split text into tokens and models predict the next token
  query: 'indexed rows'
     0.325  gateway   an inference gateway rate limits requests per user and meters every token
     0.298  cache     a cache stores repeated query results so the database is asked less often
     0.257  index     a database index is a b-tree that finds rows without scanning the table
```

"caches and caching" finds the right page. "indexed rows" ranks the page about indexes
*third*, behind a gateway and a cache. No setting repairs that; it needs better vectors.

A second problem comes with every embedder. Vector search always returns something, even
for a question your documents do not cover. So collect some questions that should find
nothing, look at their scores, and pick a minimum below which you answer "no results".

### Searching everything is fine, until it is not

The simplest search compares the query with every document. It is exact and needs no
index. How far does it go?

```text
100,000 documents x 768 numbers = 77 million multiplications     a few milliseconds
1,000,000 documents             = 768 million, 3 GB to read      tens of milliseconds
100,000,000 documents           = 77 billion, 307 GB to read     you need an index
```

Many projects have under 100,000 documents and need no vector database at all. Even in
plain Python, comparing one query with all 49,152 tokens above took about half a second.
Start here, and keep it around, because it is how you find out whether an index is any
good.

### An index: look only where the answer probably is

**IVF** works like a library. Sort the vectors into groups ahead of time (we use
k-means: pick centres, assign each vector to the nearest, move the centres, repeat). For
a query, find the nearest groups and search only inside them.

The risk is that the right answer sits just over the border in a group you skipped. So
you measure **recall**: of the true top 10, how many did you find? Here is the trade on
4,000 vectors:

```console
== 4 · IVF: LOOK IN THE RIGHT CLUSTERS, MEASURE WHAT YOU MISS ==
  4,000 vectors, 40 clusters, 60 queries, top 10 wanted
   clusters probed  vectors compared  share  recall@10
                 1               145     4%      69.8%
                 2               246     6%      85.8%
                 4               447    11%      91.8%
                 8               824    21%      97.5%
                40             4,040   101%     100.0%
```

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 290" width="100%" style="max-width:720px" role="img" aria-label="Recall against share of vectors compared. 4 percent of the work finds 69.8 percent, 6 percent of the work finds 85.8 percent, 11 percent of the work finds 91.8 percent, 21 percent of the work finds 97.5 percent, 101 percent of the work finds 100.0 percent.">
  <g font-family="'JetBrains Mono', ui-monospace, monospace" font-size="13" fill="currentColor">
    <text x="380" y="22" text-anchor="middle" font-size="14" font-weight="700">The first few groups do most of the work</text>
    <path d="M90 230 L710 230" stroke="currentColor" stroke-opacity="0.2"/><text x="80" y="234" text-anchor="end">60%</text>
    <path d="M90 140 L710 140" stroke="currentColor" stroke-opacity="0.2"/><text x="80" y="144" text-anchor="end">80%</text>
    <path d="M90 50 L710 50" stroke="currentColor" stroke-opacity="0.2"/><text x="80" y="54" text-anchor="end">100%</text>
    <path d="M114 186 L126 114 L156 87 L216 61 L696 50" fill="none" stroke="#c94a12" stroke-width="2.4"/>
    <circle cx="114" cy="186" r="5" fill="#c94a12"/><text x="124" y="206" text-anchor="start">1 group</text>
    <circle cx="126" cy="114" r="5" fill="#c94a12"/><text x="136" y="134" text-anchor="start">2</text>
    <circle cx="156" cy="87" r="5" fill="#c94a12"/><text x="166" y="107" text-anchor="start">4</text>
    <circle cx="216" cy="61" r="5" fill="#c94a12"/><text x="226" y="81" text-anchor="start">8 groups: 97.5%</text>
    <circle cx="696" cy="50" r="5" fill="#c94a12"/><text x="692" y="70" text-anchor="end">all 40</text>
    <text x="400" y="270" text-anchor="middle">share of all vectors compared (0 to 101%)</text>
  </g>
</svg>
```

One group gives 70% of the right answers for 4% of the work. Eight groups give 97.5% for
a fifth. The last 2.5% cost about four times as much as all the rest, and searching
every group costs *more* than having no index.

**This is approximate search, and it does not tell you when it misses.** There is no
error, just a slightly worse answer. The other popular index, **HNSW**, links each
vector to its neighbours and walks from one to the next. It usually finds more for the
same work and uses more memory. It makes the same kind of trade, and needs the same
test.

### The filter trap

Now one customer may only see their own documents. The easy way is to search first and
then drop what they may not see:

```console
== 5 · THE FILTER TRAP: 10 WANTED, HOW MANY SURVIVE? ==
  this tenant owns 80 of 4,000 vectors
  search top  10, then filter ->  0.1 results on average, 51/60 queries got nothing
  search top 100, then filter ->  2.1 results on average, 6/60 queries got nothing
  search top 500, then filter ->  9.0 results on average, 0/60 queries got nothing
  filter first, then search     -> 10.0 results, every query
```

This customer owns 80 documents and 51 of 60 searches came back **empty**. The search
did its job: it found the ten best matches in the whole database. They belonged to other
people.

It passes every test you write with a single customer, and it gets worse as you grow,
because each customer becomes a smaller share of the total. Fetching more and hoping is
not a fix either; even the top 100 left 6 searches with nothing. Filter **first**,
inside the index. Most vector databases support it, and it is the first thing to check
when you choose one.

It is also the safe order. A filter applied afterwards is one forgotten line away from
showing one customer another's documents.

### RAG: search, then paste

A language model knows nothing about your refund policy. **Retrieval-augmented
generation** is a grand name for a simple step: search your documents, paste the best
matches into the prompt, and ask the model to answer from them.

```console
== 6 · RAG IS SEARCH PLUS STRING FORMATTING ==
  Answer using only the sources below. Cite them by name.
  [caching] caching tokens in a language model avoids recomputing keys and values
  [indexing] indexing documents offline builds inverted lists for fast retrieval later
  Question: why does caching avoid recomputing keys?
  (21 of 30 words of context used, 2 sources)
```

That is the entire mechanism. Most of the quality comes from details around it:

- **Chunking.** Embed whole manuals and each vector is an average of fifty topics, close
  to nothing. Embed single sentences and the context is lost. A few paragraphs at a time,
  split at headings, is a sensible start.
- **Budget.** Every pasted word is paid for and takes room in the context. Three good
  passages beat twenty average ones.
- **Sources.** Name each passage and ask for citations, so a person can check the
  answer.
- **When it is wrong, look at the search first.** If the right passage was never pasted
  in, no model could have answered.

## Build It

[`code/embeddings_search.py`](code/embeddings_search.py) builds everything above in
about two seconds. The index is two small steps. Group the vectors:

```python
for i, v in enumerate(vectors):
    sims = [cosine(v, c) for c in centres]
    groups[sims.index(max(sims))].append(i)
```

Then search only the nearest groups:

```python
order = sorted(range(lists), key=lambda c: -cosine(q, centres[c]))
ids = [i for c in order[:nprobe] for i in groups[c]]
best = sorted(ids, key=lambda i: -cosine(q, vectors[i]))[:10]
```

```bash
python3 phases/14-ai-inference/10-embeddings-and-vector-search/code/embeddings_search.py
```

**Change one thing.** In `ivf_section`, raise the noise from `0.16` to `0.5` so the
topics blur together. Recall with one group falls from 70% to 19%. The same index with
the same settings, on different data. That is why someone else's benchmark cannot tell
you your recall.

To explore a real embedding table:

```bash
python3 phases/14-ai-inference/08-model-formats-and-running-locally/code/real_model.py near " doctor" " July"
```

## Use It

| In the toy | In production |
|---|---|
| Letter pieces | A trained embedding model, giving 384 to 3,072 numbers per text |
| A Python list | `pgvector`, if you already run Postgres. Start there |
| 40 groups, `nprobe` | `ivfflat` with `lists` and `probes`, or `hnsw` with `ef_search` |
| Sort by cosine | Often combined with keyword search, because names, codes and error numbers need an exact match |

With pgvector, the filter and the search are one query:

```sql
SELECT id, title
FROM documents
WHERE tenant_id = 42
ORDER BY embedding <=> '[0.12, -0.03, ...]'
LIMIT 10;
```

Read the plan before you trust it. An approximate index can apply the `WHERE` *after*
the index scan, which is the same trap in SQL clothing. pgvector 0.8 added iterative
scans for this; partitioning by tenant avoids it.

One rule with no exceptions: **vectors from different models cannot be compared.**
Changing the embedding model means embedding every document again. Store the model's
name next to each vector.

## Ship It

[`outputs/checklist-vector-search.md`](../outputs/checklist-vector-search.md) covers
choosing a size, measuring recall, testing filters, and when you do not need a vector
database.

## Key takeaways

- **An embedding is a position, and nearby means similar.** In a real model, Tuesday's
  nearest neighbours are the other days of the week.
- **Learned vectors capture use, not spelling.** That is what gets from "money back" to
  "refund".
- **Search always returns something.** Set a minimum score, using questions that should
  find nothing.
- **You may not need an index.** Under about 100,000 documents, compare them all.
- **An index trades recall for speed, silently.** Measure it against an exact search on
  your own data.
- **Filter before searching.** The other way round, 51 of 60 searches came back empty.
- **RAG is search plus pasting.** When the answer is wrong, check the search first.
