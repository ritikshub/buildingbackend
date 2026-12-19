---
name: checklist-model-files
description: Inspect a model file before running it: safetensors anatomy with measured toy byte counts, the pickle safety rule, mmap loading consequences, and the fit-check arithmetic for local hardware.
phase: 14
lesson: 08
---

# Checklist: Before You Run Someone Else's Weights

Run `code/model_file.py` first; its 302-byte file is the anatomy lesson.

## Part A: anatomy (measured on the toy)

- [ ] **8-byte little-endian header length**, then JSON, then raw data.
  Toy split: 8 + 198 header + 96 data = 302 bytes. Real models: header
  is kilobytes, data is everything (2B × 2 bytes fp16 ≈ 4 GB).
- [ ] **Header per tensor**: `dtype`, `shape`, `data_offsets` [start,end).
  Offsets are relative to the data section start, slicing is arithmetic.
- [ ] **fp16 round-trip already rounds**: max error 0.0004 in the toy.
  Precision budget starts at write time (Lesson 05).

## Part B: safety and loading checks

- [ ] **Format first**: safetensors or GGUF = numbers only, safe to load
  from strangers. Pickle-based `.pt`/`.bin` = arbitrary code execution
  on load, **never load untrusted pickle weights**, full stop.
- [ ] **Verify SHA-256** against the publisher's published hash before
  use; pin weights + tokenizer files together (a mismatched tokenizer
  degrades output silently. Lesson 07).
- [ ] **mmap expectations**: header parsed instantly, tensors paged in
  on touch (toy: loading `embed` touched 48 of 96 data bytes). Fast
  startup on a laptop does not mean the model fit in RAM, check RSS
  during generation, when KV cache (Lesson 03) also grows.
- [ ] **Fit check before download**: parameters × bytes-per-parameter
  (Chapter 1 table: 2B fp16 ≈ 4 GB; 7B int4 ≈ 3.5 GB) must fit disk
  *and* running memory with room for KV cache at your context length.
- [ ] **GGUF vs safetensors**: GGUF = one self-describing serving file
  (metadata + tokenizer + quantized blocks) for llama.cpp/Ollama-class
  local runs; safetensors = interchange format for frameworks. Convert
  deliberately; record which quantization (Lesson 05) you converted to.
- [ ] **License check** (Chapter 1's open-weight questions): download
  allowed? commercial use allowed? attribution required? The file
  format won't tell you, the model card does.

---

**Sources:** byte counts, offsets, and round-trip error from
`code/model_file.py`; safetensors layout (8-byte header length + JSON +
raw data) and GGUF's self-describing quantized layout as implemented by
their respective ecosystems.
