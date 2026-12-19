# Quantization and the Memory Bill

> Same matrix, quarter the bytes, if you pay for the scales. Precision is a capacity decision disguised as a file format.

## The Problem

Lesson 01 priced a 7B model in fp16 at 14 GB of weights, and derived a
hard ceiling: one user alone cannot exceed roughly 7 generated tokens
per second at an assumed 100 GB/s of memory bandwidth, because every
token re-reads every weight. Lesson 03 added a second memory tenant,
the KV cache, competing for the same gigabytes.

**Quantization** attacks both bills at once: store each weight in fewer
bits, int8 (1 byte) or int4 (half a byte, two weights packed per byte)
instead of fp16 (2 bytes) or fp32 (4), and rebuild the float value on
the fly during the multiply. Half the bits is half the bytes to stream
per token, which is half the time, and half the memory. The catch is
obvious: you have thrown away information. This lesson quantizes by
hand, measures exactly how much damage each scheme does, and finds the
one design decision, per-row scales, that matters most.

## The Concept

### Symmetric quantization: one scale, integer levels

The basic scheme needs no magic, think of rounding prices to the
nearest 5 cents: every price moves a little, the total barely changes,
*if* your rounding ruler is fine enough for the amounts involved. An
int8 ruler has 256 marks, an int4 ruler only 16, and every weight is
read against those marks. Pick
a scale `s`; store each weight as
the nearest integer to `w / s`, clamped to the representable range
(−127..127 for symmetric int8, −7..7 here for int4-style levels).
Dequantization is `q × s`. The scale is chosen so the largest weight
just fits: `s = max|w| / 127`. Everything else is rounding error, at
most `s/2` per weight.

The size arithmetic is unforgiving and wonderful:

```text
  fp32 (original)     16.0 KiB  max_err= 0.000  mean_err=0.0000  rel_err=0.000
  int8 per-tensor      4.0 KiB  max_err= 0.118  mean_err=0.0591  rel_err=0.055
  int8 per-row         4.0 KiB  max_err= 0.117  mean_err=0.0073  rel_err=0.012
  int4 per-tensor      2.0 KiB  max_err= 2.139  mean_err=0.7754  rel_err=0.762
  int4 per-row         2.0 KiB  max_err= 1.989  mean_err=0.1187  rel_err=0.180
```

Same 4,096 weights: 16 KiB → 4 KiB (int8) → 2 KiB (int4). But look at
the error column: int4 with a single scale for the whole matrix is
catastrophic (relative error 0.762, the "quantized" matrix is mostly
noise), while per-row scales cut it to 0.180. Why the difference is the
next section, and it generalizes to every real quantizer you will meet.

### Outliers poison shared scales; per-row scales quarantine them

Real weight matrices are not tidy Gaussians, a few channels carry
values tens of times larger than the typical weight (this lesson plants
three: 30.0, −25.0, 28.0 against a median |w| of 0.67). A single
per-tensor scale must stretch to cover the 30.0 outlier, so the step
size becomes coarse for *every* weight: typical values of ~0.7 get
rounded to a grid with spacing over 4 (int4 per-tensor: scale ≈ 4.3),
which is why its mean error (0.775) exceeds the median weight itself.

A **per-row scale** computes the scale from each row's own maximum. The
row containing the outlier pays with its own precision; every other row
keeps a fine grid. Cost: one float per row, 64 floats to quantize
4,096 weights here, 0.006% overhead, and mean error falls 8× on int8,
6.5× on int4. Production quantizers refine this further (per-group
scales over blocks of channels, scales chosen to protect *activation*
outliers too), but the principle is identical: **granularity of the
scale is the main quality knob**, and it is nearly free in bytes.

### Direction survives: why quantized models still answer

Weight error sounds fatal until you measure outputs instead:

```text
  int8 per-row      cosine(y, yq)=0.9999   output rel_err=0.014
  int4 per-row      cosine(y, yq)=0.9799   output rel_err=0.200
  int4 per-tensor   cosine(y, yq)=0.6634   output rel_err=0.765
```

A matvec through the quantized matrix points almost the same direction
as the original (cosine 0.98 even at int4-per-row). Errors average out
over thousands of weights per output, and downstream softmax mainly
cares about *relative* logits (Lesson 04). That is the empirical reason
4-bit models remain usable.

The honest caveats, which production quantizers (GPTQ, AWQ and kin) are
built around: naive round-to-nearest minimizes *weight* error, but what
matters is *output* error, so good schemes solve for the integer values
that best reproduce outputs on calibration data, protecting the input
channels that activations hit hardest. And quality still degrades,
perplexity rises, rare behaviors drift first. Quantization is a
measured tradeoff, and the measurement (eval suites, perplexity on held
-out text) is part of shipping it, Lesson 06's theme.

### Packing int4: two weights, one byte

Half a byte per weight means packing two 4-bit values per byte. Signed
levels −8..7 bias by +8 into unsigned nibbles 0..15; high nibble is the
first weight, low nibble the second:

```text
  64 values -> 32 bytes; round-trip mismatches: 0
```

The code verifies the round trip exactly, because packing bugs are the
worst kind: no crash, just subtly wrong weights and a model that is
confidently a little dumber. (Real formats go further, group scales
stored alongside, mixed precision where sensitive layers stay fp16.)
Dequantization happens inside the matmul kernel, fused: the GPU reads
packed bytes and scales, and never materializes the fp16 matrix. The
bytes saved are saved on *every token*, which is  the entire point:

### Not every matrix quantizes equally

Sensitivity is unevenly distributed. Embedding and output-head matrices
often stay at higher precision, first and last layers are frequent
exceptions, and the KV cache (Lesson 03) is its own decision,
quantized KV errors accumulate over a long context in a way weight
errors do not. Production formats therefore assign precision **per
layer or per matrix**, chosen by measuring each one's effect on evals
(mixed precision), rather than one bit-width stamped on the file. The
toy uses one uniform scheme so the scale-granularity effect is visible;
treat "int4 model" claims as "mostly int4, parts fp16" until inspected.

### Repricing the model: bytes are tokens per second

```text
     model      fp32      fp16      int8      int4   (GB of weights)
      7B        28.0      14.0       7.0       3.5
      70B       280.0     140.0      70.0      35.0
    fp16  14.0 GB/token -> at most  7.1 tokens/second (one user)
    int8   7.0 GB/token -> at most 14.3 tokens/second (one user)
    int4   3.5 GB/token -> at most 28.6 tokens/second (one user)
```

At the Lesson 01 bandwidth assumption, int4 quadruples the single-user
ceiling (7.1 → 28.6 tok/s) and puts a 70B model in 35 GB, one large
GPU's worth of memory instead of four. Quantizing the KV cache (Lesson
03) applies the same logic to the second tenant: int8 KV halves
0.5 MiB/token to 0.25 MiB, doubling the context that fits beside the
weights. Precision, in other words, is not a file-format detail. It is
your capacity plan, your latency budget, and, multiplied by tokens
served, your unit economics, which Lesson 06 turns into prices.

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 300" width="100%" style="max-width:720px" role="img" aria-label="Quantization. Each row of the weight matrix gets its own scale from its maximum absolute value. Weights are rounded to integer levels by dividing by the scale. Int4 levels are bias-shifted and two packed into one byte. During the matmul the kernel multiplies packed integers by the row scale on the fly, reading a quarter of the bytes of fp32.">
  <defs>
    <marker id="p14e-ar" markerWidth="9" markerHeight="9" refX="6" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="currentColor"/></marker>
  </defs>
  <text x="380" y="26" text-anchor="middle" font-family="'JetBrains Mono', ui-monospace, monospace" font-size="14" font-weight="700" fill="currentColor">One scale per row, integers in bytes, floats rebuilt in the kernel</text>
  <g font-family="'JetBrains Mono', ui-monospace, monospace" font-size="13" fill="currentColor">
    <rect x="20" y="60" width="170" height="56" rx="8" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/>
    <text x="105" y="84" text-anchor="middle">fp16 weights</text>
    <text x="105" y="103" text-anchor="middle" fill-opacity="0.7">14 GB for 7B</text>
    <rect x="250" y="60" width="230" height="56" rx="8" fill="#c94a12" fill-opacity="0.12" stroke="#c94a12" stroke-width="1.7"/>
    <text x="365" y="84" text-anchor="middle">divide by row scale, round</text>
    <text x="365" y="103" text-anchor="middle" fill-opacity="0.7">scale = rowmax / 7 (int4)</text>
    <rect x="510" y="60" width="210" height="56" rx="8" fill="#0fa07f" fill-opacity="0.12" stroke="#0fa07f" stroke-width="1.7"/>
    <text x="615" y="84" text-anchor="middle">2 nibbles per byte</text>
    <text x="615" y="103" text-anchor="middle" fill-opacity="0.7">3.5 GB for 7B</text>
    <line x1="190" y1="88" x2="240" y2="88" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14e-ar)"/>
    <line x1="484" y1="88" x2="504" y2="88" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14e-ar)"/>
    <rect x="190" y="160" width="380" height="56" rx="8" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/>
    <text x="380" y="184" text-anchor="middle">kernel: unpack, multiply by scale, accumulate</text>
    <text x="380" y="203" text-anchor="middle" fill-opacity="0.7">bytes read per token fall 4x vs fp16</text>
    <path d="M615,116 L615,188 L580,188" fill="none" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14e-ar)"/>
    <text x="380" y="262" text-anchor="middle" fill-opacity="0.7">one scale float per row, the cheapest quality insurance there is</text>
  </g>
</svg>
```

## Build It

[`code/quantization.py`](code/quantization.py) plants three 25–30×
outliers in a seeded 64×64 Gaussian matrix, because real matrices have
them, and because without them per-tensor quantization looks deceptively
fine. The quantizers are the whole lesson in fifteen lines:

```python
def quantize_rows(w, levels):
    """One scale PER ROW: an outlier only wrecks its own row's precision."""
    dq = []
    for row in w:
        scale = max(abs(v) for v in row) / levels
        dq.append([clamp_round(v / scale, -levels, levels) * scale
                   for v in row])
    return dq
```

Run it:

```bash
python3 phases/14-ai-inference/05-quantization-and-the-memory-bill/code/quantization.py
```

```console
  elements=4096  max|w|=30.0  typical |w| ~ 0.67 (median)

  int8 per-tensor      4.0 KiB  max_err= 0.118  mean_err=0.0591  rel_err=0.055
  int8 per-row         4.0 KiB  max_err= 0.117  mean_err=0.0073  rel_err=0.012
  int4 per-tensor      2.0 KiB  max_err= 2.139  mean_err=0.7754  rel_err=0.762
  int4 per-row         2.0 KiB  max_err= 1.989  mean_err=0.1187  rel_err=0.180

  int4 per-row      cosine(y, yq)=0.9799   output rel_err=0.200
  int4 per-tensor   cosine(y, yq)=0.6634   output rel_err=0.765

    fp16  14.0 GB/token -> at most  7.1 tokens/second (one user)
    int4   3.5 GB/token -> at most 28.6 tokens/second (one user)
```

The number to sit with: int4-per-tensor's mean error (0.775) is *larger
than the median weight* (0.67). One shared scale, set by an outlier,
rounded most of the matrix to zero-ish. Granularity is not a refinement;
at 4 bits it is the difference between a model and noise.

## Use It

| Toy (this lesson) | Production equivalent |
|---|---|
| `quantize_tensor` / `quantize_rows` | GGUF / GPTQ / AWQ formats with per-group scales (group = block of channels), scales stored in the file |
| Round-to-nearest by max | The baseline everyone improves on: GPTQ/AWQ choose levels to minimize output error on calibration data, protecting sensitive channels |
| Bias +8, pack nibbles | Packed int4 kernels in llama.cpp/vLLM that dequantize inside the matmul |
| Cosine 0.98 at int4-per-row | Why 4-bit models are shippable, and why teams still gate them on eval suites/perplexity, since averages hide regressions |
| 3.5 GB for 7B int4 | Fits a 7B model on a consumer GPU; 70B int4 (35 GB) on one datacenter GPU instead of four |
| (named only) KV int8 | KV-cache quantization in serving engines, same scale trick, applied per token/channel |

Choosing a format in practice: fp16 when quality is paramount and
memory is free; int8 as the conservative halving; int4 (per-group, from
a reputable quantizer, not round-to-nearest on max) when capacity or
cost demands it, gated on your own evals. The toy's lesson is that
*how* matters more than *how many bits*.

## Ship It

The artifact is a precision decision checklist:
[`outputs/checklist-precision-choice.md`](../outputs/checklist-precision-choice.md), the size/ceiling table, the scale-granularity rule, and the eval gate
to run before trusting any quantized artifact. Its numbers are this
lesson code's numbers.

## Key takeaways

- **Quantization stores weights as small integers plus a scale** (`s = max|w| / levels`, dequantize `q × s`), cutting bytes per weight from 4 (fp32) to 2, 1, or 0.5 (packed int4), and every token reads those bytes.
- **Scale granularity is the quality knob.** A few outlier weights wreck a shared per-tensor scale (int4 rel. error 0.762 here); per-row/per-group scales quarantine them for ~0.006% overhead (0.180).
- **Outputs survive better than weights**: cosine 0.98 for a matvec through int4-per-row, because errors average out and softmax cares about relative logits. Good quantizers optimize output error directly.
- **Packing is silent-bug territory**: bias-shift, nibble order, scale placement, verify round-trips exactly, as the code does.
- **Precision is capacity**: 7B goes 28 GB → 14 → 7 → 3.5 GB across fp32/fp16/int8/int4, and the single-user bandwidth ceiling at 100 GB/s goes 7.1 → 28.6 tok/s. The same logic halves KV-cache bytes at int8.
