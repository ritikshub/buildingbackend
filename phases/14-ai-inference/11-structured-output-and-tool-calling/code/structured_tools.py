"""
Structured output and tool calling, guaranteed the boring way.

Section 1 shows raw model text failing to parse. Section 2 masks the
logits with a tiny grammar state machine so invalid tokens are
impossible, then parses. Section 3 validates semantics against a
schema. Section 4 repairs by retrying with the error as feedback.
Section 5 runs the tool-calling loop: the model proposes, your code
executes, the result goes back as a message, the model answers.

Docs: docs/en.md (Phase 14, Lesson 11). Standard library only, seeded.
Run:
    python3 phases/14-ai-inference/11-structured-output-and-tool-calling/code/structured_tools.py
"""

from __future__ import annotations

import json
import math

# One fixed logit per token (the "model"). The junk tokens score
# highest on purpose: unconstrained, this model never produces JSON.
LOGITS = {
    "probably": 5.0, "maybe": 4.2, "the": 3.9,
    "{": 1.0, '"city"': 0.8, ":": 0.5, ",": 0.4, "}": 0.3,
    '"temp_c"': 0.9, '"Delhi"': 0.7, '"Pune"': 0.6, '"Oslo"': 0.2,
    "18": 0.8, "24": 0.7, "-2": 0.1,
}
VOCAB = list(LOGITS)

# A grammar as a state machine: state -> tokens allowed next.
GRAMMAR = {
    "start": ["{"],
    "open": ['"city"'],
    "city_key": [":"],
    "city_val": ['"Delhi"', '"Pune"', '"Oslo"'],
    "after_city": [","],
    "comma": ['"temp_c"'],
    "temp_key": [":"],
    "temp_val": ["18", "24", "-2"],
    "close": ["}"],
    "done": [],
}
NEXT_STATE = {
    "{": "open", '"city"': "city_key", ":": "city_val",
    '"Delhi"': "after_city", '"Pune"': "after_city", '"Oslo"': "after_city",
    ",": "comma", '"temp_c"': "temp_key", "18": "close",
    "24": "close", "-2": "close", "}": "done",
}
# ':' appears twice (after city key and temp key); the state resolves it.
STATE_AFTER_COLON = {"city_key": "city_val", "temp_key": "temp_val"}


def banner(n, title):
    print(f"\n== {n} · {title} ==")


def masked_probs(state):
    """Logits with disallowed tokens masked to -inf, then softmax."""
    masked = {t: (LOGITS[t] if t in GRAMMAR[state] else -1e9) for t in VOCAB}
    peak = max(masked.values())
    exps = {t: math.exp(v - peak) for t, v in masked.items()}
    total = sum(exps.values())
    return {t: e / total for t, e in exps.items()}


def validate(obj):
    """Schema as code: required keys, types, enum, range. Returns errors."""
    errors = []
    if not isinstance(obj, dict):
        return ["top level must be an object"]
    for key in ("city", "temp_c"):
        if key not in obj:
            errors.append(f"missing required key: {key}")
    if "city" in obj and obj["city"] not in ("Delhi", "Pune", "Oslo"):
        errors.append(f"city must be Delhi/Pune/Oslo, got {obj['city']!r}")
    tc = obj.get("temp_c")
    if tc is not None:
        if not isinstance(tc, (int, float)) or isinstance(tc, bool):
            errors.append(f"temp_c must be a number, got {type(tc).__name__}")
        elif not (-40 <= tc <= 50):
            errors.append(f"temp_c out of range [-40, 50]: {tc}")
    extra = set(obj) - {"city", "temp_c"}
    if extra:
        errors.append(f"unexpected keys: {sorted(extra)}")
    return errors


def main():
    print("Phase 14 · Lesson 11 · Structured Output and Tool Calling")
    print("standard library only; one fixed logit table, scripted fake model")

    banner(1, "RAW TEXT: THE BACKEND GETS PROSE, NOT FIELDS")
    raw_samples = [
        'Here is the weather: {"city": "Pune", "temp_c": 24} enjoy!',
        '```json\n{"city": "Delhi", "temp_c": 18}\n```',
        '{"city": "Oslo", "temp_c": -2',
        'probably 24 degrees in Pune',
    ]
    ok = 0
    for raw in raw_samples:
        try:
            parsed = json.loads(raw)
            ok += 1
            print(f"  parsed:   {raw!r}")
        except json.JSONDecodeError as e:
            print(f"  REJECTED: {raw!r} ({e.msg}, char {e.pos})")
    print(f"  strict json.loads accepts {ok}/{len(raw_samples)} samples.")

    banner(2, "CONSTRAINED GENERATION: MASK EVERYTHING THE GRAMMAR FORBIDS")
    tokens, state = [], "start"
    while state != "done":
        probs = masked_probs(state)
        allowed = GRAMMAR[state]
        pick = max(allowed, key=lambda t: probs[t])  # greedy among allowed
        tokens.append(pick)
        if pick == ":":
            state = STATE_AFTER_COLON[state]
        elif pick == "}":
            state = "done"
        else:
            state = NEXT_STATE[pick]
        shown = " ".join(tokens)
        print(f"  step {len(tokens):>2}: state allows {allowed} -> picked"
              f" {pick!r}   so far: {shown}")
    text = " ".join(tokens)
    print(f"  unmasked greedy would have said: {max(LOGITS, key=LOGITS.get)!r}"
          " first (highest junk logit). Masked output:")
    print(f"    {text}")
    obj = json.loads(text)
    print(f"  parses AND validates: {obj} errors={validate(obj)}")

    banner(3, "SCHEMA VALIDATION: SYNTAX IS NOT MEANING")
    cases = [
        {"city": "Pune", "temp_c": 24},
        {"city": "Pune"},
        {"city": "Pune", "temp_c": "24"},
        {"city": "Pune", "temp_c": 900},
        {"city": "Atlantis", "temp_c": 10},
        {"city": "Pune", "temp_c": 24, "humidity": 40},
    ]
    for case in cases:
        errs = validate(case)
        verdict = "VALID" if not errs else "INVALID: " + "; ".join(errs)
        print(f"  {str(case):<52} {verdict}")

    banner(4, "REPAIR LOOP: SEND THE ERROR BACK, BOUNDED RETRIES")
    scripted = [
        'Sure! temp is {"city": "Pune", "temp_c": "warm"}',  # prose + bad type
        '{"city": "Pune", "temp_c": 24',                      # truncated
        '{"city": "Pune", "temp_c": 24}',                     # valid
    ]
    feedback = None
    for attempt, raw in enumerate(scripted, 1):
        try:
            candidate = json.loads(raw)
            errs = validate(candidate)
            if errs:
                raise ValueError("; ".join(errs))
            print(f"  attempt {attempt}: OK -> {candidate}")
            break
        except (json.JSONDecodeError, ValueError) as e:
            feedback = f"attempt {attempt} failed: {e}; reply with JSON only"
            print(f"  attempt {attempt}: REJECTED ({e}); feedback sent back:"
                  f" {feedback!r}")

    banner(5, "TOOL CALLING: MODEL PROPOSES, YOUR CODE EXECUTES")
    weather_db = {"Delhi": 18, "Pune": 24, "Oslo": -2}
    tools = {
        "get_weather": lambda city: (
            {"city": city, "temp_c": weather_db[city]} if city in weather_db
            else {"error": f"unknown city {city!r}"}),
    }
    def fake_model(msgs):
        last = msgs[-1]
        if last["role"] == "tool":
            c = last["content"]
            if "error" in c:
                return {"role": "assistant",
                        "content": f"I could not get that: {c['error']}"}
            return {"role": "assistant",
                    "content": f"It is {c['temp_c']}C in {c['city']}."}
        return {"role": "assistant",
                "tool_call": {"name": "get_weather",
                              "args": {"city": "Pune"}}}

    messages = [{"role": "user", "content": "Weather in Pune?"}]
    for step in range(4):                      # max_steps: always bound loops
        reply = fake_model(messages)
        if "tool_call" not in reply:
            messages.append(reply)
            print(f"  step {step+1}: model -> final answer {reply['content']!r}")
            break
        name = reply["tool_call"]["name"]
        args = reply["tool_call"]["args"]
        print(f"  step {step+1}: model -> tool call {name}{args}")
        if name not in tools:
            result = {"error": f"no such tool {name!r}"}
        else:
            result = tools[name](**args)
        print(f"           backend executes -> {result}")
        messages.append({"role": "tool", "name": name, "content": result})
    print(f"  message trace: {[m['role'] for m in messages]}")
    print("  the model never ran anything: it emitted JSON naming a tool,")
    print("  your registry decided what exists, your function did the work.")


if __name__ == "__main__":
    main()
