---
name: checklist-tokenizer-basics
description: Tests to run on a tokenizer before you build prices, limits or prompts on top of it.
phase: 14
lesson: 07
---

# Checklist: Before You Trust a Tokenizer

- [ ] **Round trip.** `decode(encode(text)) == text` for emoji, Hindi, code, tabs and several spaces in a row.
- [ ] **Your users' languages.** Count tokens on real samples. For SmolLM2 the same short sentence was
  5 tokens in English and 26 in Hindi.
- [ ] **Your formats.** JSON, logs, URLs and IDs often take far more tokens than prose.
- [ ] **Count with the model's own tokenizer.** Not another model's, and not "4 characters per token".
- [ ] **Templates do not end in a space.** The next word brings its own.
- [ ] **Special tokens cannot be typed by users.** Send `<|im_start|>` as user text and check that it is encoded as
  ordinary characters.
- [ ] **Versioned together.** Tokenizer and weights are deployed as one unit. The wrong pair often gives nonsense without an error.
- [ ] **Limits in tokens.** Cut long input by tokens, not characters, and never in the middle of a character.

```bash
python3 phases/14-ai-inference/08-model-formats-and-running-locally/code/real_model.py tokens "your text"
```
