# Structured Output and Tool Calling

> Free text is a suggestion. A grammar makes syntax certain, a schema makes meaning checkable, and your registry decides what the model may ask you to do.

## The Problem

Your backend wants fields: a city, a temperature, a yes or no, a date.
The model returns prose: "Here is the weather: … enjoy!", a JSON block
wrapped in markdown fences, a sentence cut off mid-object, or a confident
paragraph with the number buried inside it. The lesson's code feeds
four realistic raw samples to a strict parser:

```text
  strict json.loads accepts 0/4 samples.
```

Zero of four. Nothing here is exotic: preambles, code fences, truncation
at the token limit (Chapter 4), and plain prose are what raw sampling
produces daily. A backend cannot `json.loads` its way to reliability,
and regex-scraping prose is a maintenance trap that breaks on the next
prompt change.

The fix is not hoping harder. It is enforcing structure at generation
time with a **grammar** (so invalid output cannot be produced), checking
meaning with a **schema** (so valid syntax with wrong types or ranges is
rejected), repairing with bounded retries when both fail, and, when the
model needs to act, letting it *propose* tool calls that your code
validates and executes. This chapter builds all four mechanisms by hand.

## The Concept

### Free text is not a contract

In Phase 3 you learned to treat API responses as contracts: versioned,
typed, and testable. Raw model output is the opposite: an uncontrolled
string whose format is an emergent habit of the model and prompt, not a
promise. The moment downstream code parses it with assumptions, every
regression in prompt or model version becomes a production incident.
Structured output turns the model's reply into a contract with two
guarantees, and it is important to keep them separate:

- **Syntactic validity**: the output parses (here, that it is a JSON
  object with the keys in the right shape). Grammar masking buys this.
- **Semantic validity**: the parsed values are acceptable (city is one
  of three known cities, temperature is a number in range). Schema
  validation buys this. JSON can parse perfectly and still be wrong.

### Guarantee 1, syntax: mask the logits with a grammar

**Constrained decoding** runs a grammar alongside sampling. Our grammar
is a tiny state machine for one JSON object: `start` allows only `{`,
then only `"city"`, and so on, with enumerated values for city and
temperature. At each step, tokens the current state forbids have their
logits set to −∞ (`masked_probs` in the code), so after softmax their
probability is exactly zero. Sampling (Chapter 4) then chooses only
among legal continuations, and the finished string parses by
construction:

```text
  step 4: state allows ['"Delhi"', '"Pune"', '"Oslo"'] -> picked '"Delhi"'
  ...
  parses AND validates: {'city': 'Delhi', 'temp_c': 18} errors=[]
```

Note the model would rather have said `probably` (its highest logit).
The mask does not persuade the model; it removes the option. Senior
friction to price in: the mask is computed every step, grammars are
compiled per request shape, and forcing tokens the model dislikes can
distort its distribution enough to occasionally degrade answer quality.
You are trading a little model freedom for a hard guarantee, which is
exactly right when a parser downstream is non-negotiable, and exactly
wrong for open-ended creative text.

### Guarantee 2, semantics: validate against a schema

A parsed object can still be nonsense. The schema layer checks what
the grammar cannot: required keys present, types correct (`temp_c` is a
number, not the string `"24"`), enum membership (`Atlantis` rejected),
range (`900` degrees rejected), and no unexpected keys smuggled in:

```text
  {'city': 'Pune', 'temp_c': '24'}   INVALID: temp_c must be a number, got str
  {'city': 'Pune', 'temp_c': 900}    INVALID: temp_c out of range [-40, 50]: 900
  {'city': 'Atlantis', 'temp_c': 10} INVALID: city must be Delhi/Pune/Oslo
```

In production this layer is a schema library (Pydantic-style validation
in Python services, JSON Schema generally). Hand-rolled checks in the
lesson make the semantics visible: validation is ordinary backend input
checking (Phase 3's request validation), applied to a rowdy client that
happens to be a model.

### Repair loops: bounded retries with the error as feedback

When output still fails (a provider without constraint guarantees, a
grammar bug, a schema rejection), the standard fallback is a **repair
loop**: parse, validate, and on failure send the error back as the next
prompt fragment ("reply with JSON only", plus the specific complaint)
for a bounded number of attempts. The code runs three scripted attempts
and succeeds on the third. Two disciplines make this safe rather than
infinite-generous: cap the attempts (each retry is metered tokens and
latency, Chapter 6's bill applies to repairs too), and never retry a
request whose side effects already happened. That second rule becomes
load-bearing the moment tools arrive.

### Tool calling: the model proposes, your code executes

**Tool calling** (also called function calling) extends structured
output from fields to actions. The model emits a structured call,
`{"name": "get_weather", "args": {"city": "Pune"}}`; your backend looks
the name up in a **registry** of functions you wrote, validates the
arguments like any API input, executes, and appends the result as a
message. The model reads the result and answers, or proposes another
call, until it produces a final message. The loop always carries a
`max_steps` bound, for the same reason repair loops do.

```text
  step 1: model -> tool call get_weather{'city': 'Pune'}
           backend executes -> {'city': 'Pune', 'temp_c': 24}
  step 2: model -> final answer 'It is 24C in Pune.'
  message trace: ['user', 'tool', 'assistant']
```

Three properties carry the safety story. First, **the model never
executes anything**: it emits data, your registry decides which tools
exist, and an unregistered name is just an error result, not a shell.
Second, **tool results are observations, not exceptions**: returning
`{"error": "unknown city"}` lets the model recover conversationally
instead of crashing your loop. Third, **tools are capabilities**:
least-privilege design (Phase 8) applies verbatim, so each tool gets
the narrowest arguments, timeouts, and credentials it needs, and
side-effecting tools are made idempotent (Chapter 3 of Phase 3) before
any retry logic is allowed near them.

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 320" width="100%" style="max-width:720px" role="img" aria-label="Structured output pipeline. Logits for the whole vocabulary pass through a grammar mask state machine that sets forbidden tokens to negative infinity, leaving one allowed token that is parseable by construction. A parse and schema validation stage checks meaning, a bounded repair loop feeds errors back, and a tool calling loop lets the model propose calls that a backend registry validates and executes, appending results as messages.">
  <defs>
    <marker id="p14k-ar" markerWidth="9" markerHeight="9" refX="6" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="currentColor"/></marker>
  </defs>
  <text x="380" y="26" text-anchor="middle" font-family="'JetBrains Mono', ui-monospace, monospace" font-size="14" font-weight="700" fill="currentColor">Grammar for syntax, schema for meaning, registry for actions</text>
  <g font-family="'JetBrains Mono', ui-monospace, monospace" font-size="13" fill="currentColor">
    <rect x="20" y="60" width="170" height="56" rx="8" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/>
    <text x="105" y="84" text-anchor="middle">logits, all tokens</text>
    <text x="105" y="103" text-anchor="middle" fill-opacity="0.7">junk scores highest</text>
    <rect x="250" y="60" width="210" height="56" rx="8" fill="#c94a12" fill-opacity="0.12" stroke="#c94a12" stroke-width="1.7"/>
    <text x="355" y="84" text-anchor="middle">grammar mask (FSM)</text>
    <text x="355" y="103" text-anchor="middle" fill-opacity="0.7">forbidden = -inf</text>
    <rect x="520" y="60" width="220" height="56" rx="8" fill="#0fa07f" fill-opacity="0.12" stroke="#0fa07f" stroke-width="1.7"/>
    <text x="630" y="84" text-anchor="middle">one allowed token</text>
    <text x="630" y="103" text-anchor="middle" fill-opacity="0.7">parseable by construction</text>
    <line x1="194" y1="88" x2="240" y2="88" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14k-ar)"/>
    <line x1="464" y1="88" x2="510" y2="88" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14k-ar)"/>
    <rect x="20" y="170" width="230" height="56" rx="8" fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.7"/>
    <text x="135" y="194" text-anchor="middle">parse + schema check</text>
    <text x="135" y="213" text-anchor="middle" fill-opacity="0.7">syntax, then meaning</text>
    <rect x="300" y="170" width="210" height="56" rx="8" fill="#c94a12" fill-opacity="0.12" stroke="#c94a12" stroke-width="1.7"/>
    <text x="405" y="194" text-anchor="middle">repair loop</text>
    <text x="405" y="213" text-anchor="middle" fill-opacity="0.7">error back, bounded retries</text>
    <rect x="550" y="170" width="190" height="56" rx="8" fill="#0fa07f" fill-opacity="0.12" stroke="#0fa07f" stroke-width="1.7"/>
    <text x="645" y="194" text-anchor="middle">tool calling loop</text>
    <text x="645" y="213" text-anchor="middle" fill-opacity="0.7">model proposes</text>
    <path d="M630,116 L630,140 L135,140 L135,166" fill="none" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14k-ar)"/>
    <line x1="254" y1="198" x2="290" y2="198" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14k-ar)"/>
    <line x1="514" y1="198" x2="540" y2="198" stroke="currentColor" stroke-width="1.7" marker-end="url(#p14k-ar)"/>
    <text x="380" y="272" text-anchor="middle" fill-opacity="0.7">your registry executes; the model only ever proposes</text>
  </g>
</svg>
```

## Build It

[`code/structured_tools.py`](code/structured_tools.py) is one scripted
fake model (a fixed logit table) driving five mechanisms. The mask is
the whole constrained-decoding trick in four lines:

```python
def masked_probs(state):
    masked = {t: (LOGITS[t] if t in GRAMMAR[state] else -1e9) for t in VOCAB}
    peak = max(masked.values())
    exps = {t: math.exp(v - peak) for t, v in masked.items()}
    total = sum(exps.values())
    return {t: e / total for t, e in exps.items()}
```

And the tool loop is an ordinary bounded `for` over messages, with the
model as a function that either proposes a call or answers:

```python
for step in range(4):                       # max_steps: always bound loops
    reply = fake_model(messages)
    if "tool_call" not in reply:
        messages.append(reply)
        break
    name = reply["tool_call"]["name"]
    args = reply["tool_call"]["args"]
    result = tools[name](**args) if name in tools else {"error": ...}
    messages.append({"role": "tool", "name": name, "content": result})
```

Run it:

```bash
python3 phases/14-ai-inference/11-structured-output-and-tool-calling/code/structured_tools.py
```

```console
  strict json.loads accepts 0/4 samples.

  step 4: state allows ['"Delhi"', '"Pune"', '"Oslo"'] -> picked '"Delhi"'
  parses AND validates: {'city': 'Delhi', 'temp_c': 18} errors=[]

  {'city': 'Pune', 'temp_c': 900}    INVALID: temp_c out of range [-40, 50]: 900

  attempt 3: OK -> {'city': 'Pune', 'temp_c': 24}

  step 2: model -> final answer 'It is 24C in Pune.'
```

## Use It

| Toy (this lesson) | Production equivalent |
|---|---|
| Grammar FSM + logit masking | Constrained decoding engines (Outlines, XGrammar and peers) and provider structured-output modes (`json_schema` response formats) |
| Hand-coded `validate()` | JSON Schema / Pydantic models on your service boundary, rejecting out-of-contract values the grammar cannot see |
| Repair loop with error feedback | Client-side retry-with-feedback in SDKs; always bounded and metered (Chapter 6), never for already-executed side effects |
| Tool registry dict | Provider function-calling schemas plus your allowlisted handlers; MCP-style tool servers expose the same propose/execute loop over a protocol |
| `max_steps=4` loop bound | Agent loop budgets (steps, tokens, wall-clock) in every serious framework; unbounded loops are incidents waiting for a deadline |

The senior notes: constrained decoding guarantees *shape*, so keep
semantic validation anyway (defense in depth, and providers' grammar
support varies by model); treat every tool argument as untrusted API
input (Phase 3 validation, Phase 8 least privilege); and give
side-effecting tools idempotency keys before any retry reaches them,
because a repaired tool call that executes twice is worse than a parse
error.

## Ship It

The artifact is a structured-output checklist:
[`outputs/checklist-structured-tools.md`](../outputs/checklist-structured-tools.md),
covering the syntax/meaning split, repair budgets, and tool registry
rules, each tied to a run in this lesson's code.

## Key takeaways

- **Raw model text is not a contract**: strict parsing accepted 0 of 4 realistic samples. Structure must be enforced, not hoped for.
- **Syntax from grammar masking**: forbid illegal tokens per state (−∞ logits), and parseable output is guaranteed by construction, at a small quality and latency price.
- **Meaning from schema validation**: types, enums, ranges, and no surprise keys. Valid JSON can still be wrong; check both layers.
- **Repair loops are bounded and metered**: feed the exact error back, cap attempts, and never retry past an executed side effect.
- **Tools: the model proposes, your registry executes**: allowlisted handlers, validated arguments, errors returned as observations, and a hard `max_steps` bound on every loop.
