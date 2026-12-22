---
name: checklist-vector-search
description: Decide whether you need a vector database, then measure recall and test filters before launch.
phase: 14
lesson: 10
---

# Checklist: Vector Search

## Do you need an index?

- [ ] Under about 100,000 vectors: compare them all. Exact, and nothing to tune.
- [ ] Already on Postgres: try `pgvector` before adding a new database.

## Embeddings

- [ ] Model name and version stored with every vector. Changing the model means embedding everything again.
- [ ] Vectors scaled to length 1.
- [ ] Text split at headings into passages of a few paragraphs.
- [ ] Keyword search as well, for names, codes and error numbers.

## Recall

- [ ] Compared with an exact search on **my** data, at least 50 real queries.
- [ ] Setting chosen from a table like this one (4,000 vectors, 40 groups):

| Groups searched | Work | Recall@10 |
|---|---|---|
| 1 | 4% | 69.8% |
| 2 | 6% | 85.8% |
| 4 | 11% | 91.8% |
| 8 | 21% | 97.5% |

- [ ] Measured again after the data grew or changed.

## Filters

- [ ] Customer and permission filters apply **before or inside** the search.
- [ ] Tested as the **smallest** customer. Filtering afterwards left 51 of 60 searches empty in the lesson.
- [ ] A test proves that one customer never sees another's documents.

## Answers

- [ ] Minimum score, below which the answer is "nothing found".
- [ ] For RAG: the pasted passages are logged, so a wrong answer can be traced to the search or to the model.

Numbers from `code/embeddings_search.py`.
