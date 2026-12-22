# Quantization and the Memory Bill

> Store each weight in 4 bits and a model keeps working, or answers "cientious" with 100% confidence. The difference is one small design choice.

## The Problem

We asked a real model to continue "Monday, Tuesday, Wednesday,". With its original
16-bit weights:

```console
'Monday, Tuesday, Wednesday,'
  ' Thursday'     80.1%  ################################
  ' and'           8.9%  ####
  ' Friday'        5.6%  ##
  ' Saturday'      1.2%  
  ' Wednesday'     0.9%  
```

Then we rounded every weight to one of 15 levels, so it fits in 4 bits, and asked again:

```console
weights rounded to int4, one scale per tensor
'Monday, Tuesday, Wednesday,'
  'cientious'    100.0%  ########################################
  'ultane'         0.0%  
  'ζω'             0.0%  
  ' methods'       0.0%  
  ' so'            0.0%  
```

Not a slightly worse answer. A piece of the word "conscientious", with total confidence.
Then we rounded to the same 15 levels again, changing only *how the levels are spaced*:

```console
weights rounded to int4, one scale per 32 weights
'Monday, Tuesday, Wednesday,'
  ' Thursday'     44.2%  ##################
  ' Friday'       29.5%  ############
  ' and'           9.9%  ####
  ' Saturday'      3.4%  #
  ' May'           2.3%  #
```

Thursday is back on top. The size on disk is nearly the same as the broken version. This
lesson is about what changed between the second run and the third.

The reason to bother is the bill from Lesson 01. Every token reads every weight, so a 7B
model in fp16 moves 14 GB per token. Store the weights in a quarter of the space and you
move a quarter of the bytes: up to four times the speed, and the model fits on a much
cheaper machine. This is called **quantization**.

## The Concept

### Four weights by hand

A 4-bit number has 16 possible values. We use the whole numbers from -7 to 7. To store a
list of weights, find the largest one, and choose a **scale** so that it lands exactly
on 7. Divide everything by the scale and round:

```console
== 1 · FOUR WEIGHTS BY HAND ==
  calm row: [0.7, -0.3, 0.5, 0.1]
    scale = 0.7 / 7 = 0.100   stored = [7, -3, 5, 1]   rebuilt = [0.7, -0.3, 0.5, 0.1]
  same row, one outlier: [0.7, -0.3, 0.5, 30.0]
    scale = 30.0 / 7 = 4.286   stored = [0, 0, 0, 7]   rebuilt = [0.0, 0.0, 0.0, 30.0]
  the outlier stretched the ruler until 0.7 rounds to zero.
```

The first row survives perfectly. In the second, one weight changed from 0.1 to 30, and
now the other three are all **zero**. They did not get less accurate. They vanished.

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 250" width="100%" style="max-width:720px" role="img" aria-label="Two number lines with fifteen marks. On the first the marks are 0.1 apart, and the weights 0.7, 0.5, 0.1 and minus 0.3 each land on a mark. On the second an outlier of 30 stretches the marks to 4.3 apart, so 0.7, 0.5 and minus 0.3 all fall next to zero and round to it.">
  <g font-family="'JetBrains Mono', ui-monospace, monospace" font-size="13" fill="currentColor" text-anchor="middle">
    <text x="380" y="24" font-size="14" font-weight="700">One outlier stretches the ruler for everybody</text>
    <text x="40" y="62" text-anchor="start">largest is 0.7: marks 0.1 apart</text>
    <path d="M40 100 L720 100" stroke="currentColor" stroke-width="1.6"/>
    <g stroke="currentColor" stroke-width="1.6"><path d="M40.0 93 L40.0 107"/><path d="M88.6 93 L88.6 107"/><path d="M137.1 93 L137.1 107"/><path d="M185.7 93 L185.7 107"/><path d="M234.3 93 L234.3 107"/><path d="M282.9 93 L282.9 107"/><path d="M331.4 93 L331.4 107"/><path d="M380.0 93 L380.0 107"/><path d="M428.6 93 L428.6 107"/><path d="M477.1 93 L477.1 107"/><path d="M525.7 93 L525.7 107"/><path d="M574.3 93 L574.3 107"/><path d="M622.9 93 L622.9 107"/><path d="M671.4 93 L671.4 107"/><path d="M720.0 93 L720.0 107"/></g>
    <g fill="#0fa07f"><circle cx="234.3" cy="100" r="6"/><circle cx="428.6" cy="100" r="6"/><circle cx="622.9" cy="100" r="6"/><circle cx="720" cy="100" r="6"/></g>
    <text x="234.3" y="128">-0.3</text><text x="428.6" y="128">0.1</text><text x="622.9" y="128">0.5</text><text x="716" y="128">0.7</text>
    <text x="40" y="170" text-anchor="start">largest is 30: marks 4.3 apart</text>
    <path d="M40 206 L720 206" stroke="currentColor" stroke-width="1.6"/>
    <g stroke="currentColor" stroke-width="1.6"><path d="M40.0 199 L40.0 213"/><path d="M88.6 199 L88.6 213"/><path d="M137.1 199 L137.1 213"/><path d="M185.7 199 L185.7 213"/><path d="M234.3 199 L234.3 213"/><path d="M282.9 199 L282.9 213"/><path d="M331.4 199 L331.4 213"/><path d="M380.0 199 L380.0 213"/><path d="M428.6 199 L428.6 213"/><path d="M477.1 199 L477.1 213"/><path d="M525.7 199 L525.7 213"/><path d="M574.3 199 L574.3 213"/><path d="M622.9 199 L622.9 213"/><path d="M671.4 199 L671.4 213"/><path d="M720.0 199 L720.0 213"/></g>
    <g fill="#c94a12"><circle cx="376.6" cy="206" r="5"/><circle cx="385.7" cy="206" r="5"/><circle cx="388" cy="206" r="5"/><circle cx="720" cy="206" r="6"/></g>
    <text x="381" y="234">-0.3, 0.5 and 0.7 all round to 0</text><text x="712" y="234">30</text>
  </g>
</svg>
```

### Real weights have outliers

That example looks rigged, so we opened the model's first attention matrix:

```console
model.layers.0.self_attn.q_proj.weight: 576 x 576
  median |w| = 0.122, largest = 5.219, 43x the median
  int4, one scale per tensor      relative error 0.616
  int4, one scale per row         relative error 0.177
  int4, one scale per 32 weights  relative error 0.113
```

The biggest weight is 43 times the typical one. With one scale for the whole matrix,
most weights round to zero, and the rounding error is 62% as large as the signal itself.
That is the model that said "cientious".

Nothing says you must use a single scale. Give **each row** its own, and an outlier only
damages its own row. Give **every 32 weights** their own, and it only damages 31
neighbours. The last line of that output is the setting that brought "Thursday" back.

This is the most important choice in quantization, and it is not the number of bits.
Here are all the versions on one small matrix:

```console
== 2 · SIX QUANTIZERS: SIZE AND ERROR ON THE SAME MATRIX ==
                     weights  scales  bits/weight  mean_err  rel_err
  fp32 (original)    16384 B     0 B        32.00    0.0000    0.000
  int8 per-tensor     4096 B     2 B         8.00    0.0591    0.055
  int8 per-row        4096 B   128 B         8.25    0.0073    0.012
  int8 per-32         4096 B   256 B         8.50    0.0056    0.009
  int4 per-tensor     2048 B     2 B         4.00    0.7754    0.762
  int4 per-row        2048 B   128 B         4.25    0.1187    0.180
  int4 per-32         2048 B   256 B         4.50    0.0950    0.138
  the scales are not free: per-32 int4 is 4.5 bits, not 4.
  A real matrix row is 576 to 4,096 wide, so per-row scales cost
  almost nothing there. Rows here are 64 wide.
```

Compare "int8 per-tensor" with "int4 per-row" and "int4 per-32": finer scales win back
much of what fewer bits lose.

### The scales take space too

The `bits/weight` column shows the cost. Each scale is a 2-byte number shared by 32
weights, and 16 bits shared by 32 is half a bit each. So "4-bit" with this layout is
really **4.5 bits**. That is exactly the `Q4_0` format used by llama.cpp: 32 weights in
18 bytes, 2 for the scale and 16 for the weights.

For a 7B model that means 3.9 GB, not 3.5. When you check whether a model fits, use the
size of the file rather than the number in its name.

### int8 is nearly free, int4 is a decision

The same question to four versions of the real model:

| Weights | Thursday | Friday | Top answer |
|---|---|---|---|
| Original, 16-bit | 80.1% | 5.6% | Thursday |
| int8, one scale per row | 80.7% | 5.1% | Thursday |
| int4, one scale per 32 | 44.2% | 29.5% | Thursday |
| int4, one scale per row | 28.9% | 2.7% | " and" |
| int4, one scale per tensor | not in the top 5 | not in the top 5 | "cientious" |

At 8 bits you can hardly tell. At 4 bits the best version still answers correctly, but
look at the odds: Friday went from 6% to 30%. If you *sample* from that model (Lesson
04), it is wrong several times more often. **The top answer can stay right while the
model gets clearly worse**, and a quick look at a few outputs will not show it.

Two notes on being fair to int4. This is a tiny model, and small models have less slack;
larger ones tolerate 4 bits much better. And we used plain rounding. Tools like **GPTQ**
and **AWQ** run sample text through the model and choose the rounding that hurts its
*outputs* least, which does noticeably better at the same size.

### Why any of this works at all

Each output of a layer adds up hundreds of products, and nearly every one is now
slightly wrong. You would expect the errors to pile up. Measure it:

```console
== 3 · DOES THE ANSWER CHANGE? MATVEC FIDELITY ==
  average over 200 random inputs
                    weight error  output error   cosine
  int8 per-tensor           5.5%          5.6%   0.9984
  int8 per-row              1.2%          1.2%   0.9999
  int8 per-32               0.9%          0.8%   1.0000
  int4 per-tensor          76.2%         78.6%   0.6409
  int4 per-row             18.0%         17.4%   0.9842
  int4 per-32              13.8%         13.6%   0.9904
  each output adds up 64 products, yet its error is about the
  same size as the error in the weights: scattered errors do not pile up.
```

Compare the first two columns. The weights are off by 14%, and so is the answer. Not 14%
times hundreds. Some roundings go up and others down, so the errors partly cancel and
never build up in one direction. (**Cosine** measures whether two lists point the same
way: 1.0 is identical, 0 is unrelated.)

So the error does not disappear, but it does not grow either. A 14% error is one the
network can usually live with. When one scale wipes out a whole matrix, the error is
76%, and there is no answer left to save.

### What it buys

```console
== 5 · REPRICING LESSON 01: BYTES, AND THE BANDWIDTH CEILING ==
     model      fp32      fp16      int8      int4   (GB of weights)
       7B      28.0      14.0       7.0       3.5
      70B     280.0     140.0      70.0      35.0
  7B model, one token reads (nearly) all weights once; ceiling
  at the assumed 100 GB/s:
    fp16  14.0 GB/token -> at most  7.1 tokens/second (one user)
    int8   7.0 GB/token -> at most 14.3 tokens/second (one user)
    int4   3.5 GB/token -> at most 28.6 tokens/second (one user)
  with one fp16 scale per 32 weights, int4 is 4.5 bits: 3.9 GB
  and 25.4 tokens/second. Quote the file size, not the bit count.
```

A 70B model at fp16 needs 140 GB, which is two 80 GB cards before any cache. At int4 it
is about 39 GB and fits on one with room for users. That is usually the real reason to
quantize: not disk space, but the number of GPUs.

The KV cache from Lesson 03 can be quantized too, and many engines offer it at 8 bits,
which doubles the conversations that fit. Test long chats before trusting it, because
the cache is read again at every step.

## Build It

[`code/quantization.py`](code/quantization.py) contains the whole idea in one short
function. One scale per row, and calling it on slices of 32 gives you the other version:

```python
def quantize_rows(w, levels):              # levels = 7 for int4, 127 for int8
    dq = []
    for row in w:
        scale = max(abs(v) for v in row) / levels
        dq.append([clamp_round(v / scale, -levels, levels) * scale
                   for v in row])
    return dq
```

Two 4-bit numbers share a byte. Add 8 so they are never negative, and put one in the
high half and one in the low half:

```python
packed = bytes(((a + 8) << 4) | (b + 8) for a, b in zip(q[0::2], q[1::2]))
```

```bash
python3 phases/14-ai-inference/05-quantization-and-the-memory-bill/code/quantization.py
```

Always test packing with a round trip, as section 4 does. If you swap the two halves
nothing crashes. You get a model that is quietly worse, and no error message.

**Change one thing.** Delete the line that plants the three outliers. Per-tensor int4
improves from 0.762 to 0.142. Outliers were most of the problem.

To repeat the experiment on the real model (under a minute each):

```bash
S=phases/14-ai-inference/08-model-formats-and-running-locally/code/real_model.py
python3 $S next "Monday, Tuesday, Wednesday," --bits 4 --group 0    # one scale per tensor
python3 $S next "Monday, Tuesday, Wednesday," --bits 4 --group 32   # one per 32 weights
python3 $S weights                                                  # look at the outliers
```

## Use It

| You see | It means |
|---|---|
| `Q8_0` (GGUF) | 8 bits plus a scale per 32 weights. Safe default if it fits |
| `Q4_K_M` (GGUF) | About 4 to 5 bits, with sensitive matrices kept at higher precision. The usual choice for a laptop |
| `GPTQ`, `AWQ` | 4-bit formats for GPU servers, rounded using sample text |
| `bf16` | Not quantized. Two bytes, the same range as fp32 with fewer digits |

How to choose: start with the largest version that fits your memory with room for the KV
cache. If you need to go to 4 bits, run **your own** test questions on both versions and
compare scores. Look hardest at the rare cases, because those go first.

## Ship It

[`outputs/checklist-precision-choice.md`](../outputs/checklist-precision-choice.md) has
the size table, the questions to ask about any quantized file, and the comparison to run
before switching.

## Key takeaways

- **Quantization stores weights as small whole numbers plus a scale.** Fewer bytes per
  token means faster and cheaper.
- **How many weights share a scale matters more than you would guess.** At 4 bits it was
  the difference between "Thursday" and "cientious".
- **Real weights have outliers.** The largest in one real matrix was 43 times the
  median.
- **Scales are not free.** "4-bit" with a scale per 32 weights is 4.5 bits. Go by file
  size.
- **int8 is nearly invisible. int4 needs testing**, because the top answer can stay
  right while the odds behind it get worse.
