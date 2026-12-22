---
name: checklist-model-files
description: What to check before running a model from a stranger: format, hash, size, speed and licence.
phase: 14
lesson: 08
---

# Checklist: Before You Run a Downloaded Model

## Is it safe?

- [ ] Format is **safetensors** or **GGUF**. Not `.pt`, `.bin` or `.pkl` from someone I do not know.
- [ ] `trust_remote_code` is off, or I have read the code.
- [ ] SHA-256 matches the publisher's.
- [ ] The software that loads it is up to date. GGUF files carry chat templates, and an old bug let them run code (CVE-2024-34359).
- [ ] I pinned an exact revision, not "main".

## Does it fit?

```text
file size + KV cache + about 1 GB  <  memory
```

- [ ] Looked at the contents before downloading everything (`real_model.py peek` shows how).
- [ ] Size adds up: weights x bytes per weight + header.
- [ ] KV cache counted for my real chat length (Lesson 03).

## Will it behave?

- [ ] Tokenizer comes from the same place and version.
- [ ] Warm-up request before real traffic. With mmap, the first one reads the disk.
- [ ] Measured tokens per second on **my** machine.

## May I use it?

- [ ] Licence allows my use, including commercial use if that applies.
