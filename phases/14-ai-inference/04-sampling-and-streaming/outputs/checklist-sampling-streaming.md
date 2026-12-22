---
name: checklist-sampling-streaming
description: Starting values for sampling by task, and the streaming failures to test before launch.
phase: 14
lesson: 04
---

# Checklist: Sampling and Streaming

## Sampling

| Task | Start with |
|---|---|
| Extraction, classification | temperature 0 |
| Chat | temperature 0.7 **or** top-p 0.9 |
| Repeats itself | frequency penalty 0.2 to 0.5 |
| Must be valid JSON | structured output, not low temperature |

- [ ] The model still accepts these settings. Some recent ones reject them with a 400.
- [ ] I change one setting at a time.
- [ ] I do not copy numbers between `frequency_penalty` (subtracts, neutral is 0) and
  `repetition_penalty` (multiplies or divides, neutral is 1).
- [ ] No test compares model text byte for byte, even at temperature 0.
- [ ] Settings are logged with every answer.

## Streaming: test each of these

- [ ] Client fed **1 byte at a time** gives the same text.
- [ ] Client given several events in **one chunk** gives the same text.
- [ ] Hindi, Chinese and emoji arrive without black diamonds (incremental decoder on the server).
- [ ] First word arrives early **through the real proxy**, not just locally. Buffering is off.
- [ ] A 60-second silence does not close the connection (`: ping` comments).
- [ ] The client ignores those comments instead of trying to parse them.
- [ ] The last event carries a finish reason and token counts.
- [ ] A stream without that last event is shown as incomplete.
- [ ] Closing the tab stops the generation.
