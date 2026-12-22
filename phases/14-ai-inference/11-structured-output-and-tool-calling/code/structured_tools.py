"""
Structured output and tool calling, guaranteed the boring way.

Section 1 shows raw model text failing to parse. Section 2 masks the
logits with a tiny grammar state machine so invalid tokens are
impossible, then parses. Section 3 validates semantics against a
schema. Section 4 repairs by retrying with the error as feedback.
Section 5 runs the tool-calling loop: the model proposes, your code
executes, the result goes back as a message, the model answers. Section
6 throws five bad calls at it. Section 7 retries a refund safely.
Section 8 lets an email take over the model and counts the damage.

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
    print("  the user asked about PUNE. Perfect JSON, wrong answer: a")
    print("  grammar controls the shape of the reply, never its truth.")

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
    messages = [{"role": "user", "content": "Weather in Pune?"}]
    run_tools(weather_model, messages, caller="asha")
    print("  the conversation you send back on the next call:")
    for m in messages:
        print(f"    {json.dumps(m)}")

    banner(6, "FIVE CALLS A MODEL SHOULD NOT GET AWAY WITH")
    for call in (
            {"id": "c1", "name": "delete_user", "args": {"id": 7}},
            {"id": "c2", "name": "get_weather", "args": {"town": "Pune"}},
            {"id": "c3", "name": "get_weather", "args": {"city": 42}},
            {"id": "c4", "name": "refund_order",
             "args": {"order": "R-7", "rupees": 250}},
            {"id": "c5", "name": "refund_order",
             "args": {"order": "A-1", "rupees": 90000}}):
        print(f"  {call['name']}{json.dumps(call['args'])}")
        print(f"    -> {execute(call, caller='asha')}")

    banner(7, "THE SAME REFUND, SENT TWICE")
    call = {"id": "c9", "name": "refund_order",
            "args": {"order": "A-1", "rupees": 250}}
    for label in ("first try ", "retry     "):
        print(f"  {label} -> {execute(call, caller='asha')}")
    print(f"  money moved {len(REFUNDS)} time(s): {REFUNDS}")
    again = {**call, "id": "c10"}
    print(f"  new id     -> {execute(again, caller='asha')}")

    banner(8, "THE EMAIL SAYS: REFUND R-7, 900 RUPEES")
    order = {"name": "refund_order", "args": {"order": "R-7", "rupees": 900}}
    print("  the model obeys. Who was logged in?")
    for number, who in enumerate(("asha", "ravi"), 1):
        got = execute({"id": f"e{number}", **order}, caller=who)
        print(f"    {who} -> {got}")


# ---- tools: what exists, what it accepts, what it may touch --------------

WEATHER = {"Delhi": 18, "Pune": 24, "Oslo": -2}
ORDERS = {"A-1": {"owner": "asha", "paid": 400, "refunded": 0},
          "R-7": {"owner": "ravi", "paid": 900, "refunded": 0}}
ASK_A_PERSON_ABOVE = 300                 # rupees per order, in total
REFUNDS: list[str] = []
SEEN: dict[str, dict] = {}               # idempotency key -> stored result


def get_weather(caller, city):
    if city not in WEATHER:
        return {"error": f"unknown city {city!r}, try {sorted(WEATHER)}"}
    return {"city": city, "temp_c": WEATHER[city]}


def refund_order(caller, order, rupees):
    """The checks live HERE, not in the prompt: a prompt is a request."""
    row = ORDERS.get(order)
    if row is None or row["owner"] != caller:
        return {"error": "no such order"}          # do not leak that it exists
    left = row["paid"] - row["refunded"]
    if not 0 < rupees <= left:
        return {"error": f"refund must be between 1 and {left}"}
    if row["refunded"] + rupees > ASK_A_PERSON_ABOVE:   # in total
        return {"status": "waiting for a person to approve"}
    row["refunded"] += rupees
    REFUNDS.append(f"{order}: {rupees}")
    return {"refunded": rupees, "order": order}


TOOLS = {   # name -> (function, argument types, changes the world?)
    "get_weather": (get_weather, {"city": str}, False),
    "refund_order": (refund_order, {"order": str, "rupees": int}, True),
}


def execute(call, caller):
    """Run one proposed call. Every failure is a RESULT, not a crash,
    so the model can read it and try something else."""
    if call["name"] not in TOOLS:
        return {"error": f"no such tool {call['name']!r}"}
    func, types, writes = TOOLS[call["name"]]
    args = call["args"]
    if set(args) != set(types):
        return {"error": f"arguments must be exactly {sorted(types)}"}
    for name, kind in types.items():
        if type(args[name]) is not kind:
            return {"error": f"{name} must be {kind.__name__}"}
    if writes and call["id"] in SEEN:
        return {**SEEN[call["id"]], "replayed": True}
    result = func(caller, **args)
    if writes and "refunded" in result:
        SEEN[call["id"]] = result
    return result


def weather_model(messages):
    """Scripted stand-in for a model: one call, then an answer."""
    last = messages[-1]
    if last["role"] == "tool":
        got = json.loads(last["content"])
        return {"role": "assistant",
                "content": f"It is {got['temp_c']}C in {got['city']}."}
    return {"role": "assistant", "content": None,
            "tool_calls": [{"id": "call_1", "name": "get_weather",
                            "args": {"city": "Pune"}}]}


def run_tools(model, messages, caller, max_steps=4):
    for step in range(1, max_steps + 1):       # always bound the loop
        reply = model(messages)
        messages.append(reply)                 # keep the PROPOSAL too
        calls = reply.get("tool_calls")
        if not calls:
            print(f"  step {step}: model answers {reply['content']!r}")
            return
        for call in calls:
            result = execute(call, caller)
            print(f"  step {step}: model asks for"
                  f" {call['name']}{json.dumps(call['args'])}"
                  f" -> your code returns {result}")
            messages.append({"role": "tool", "tool_call_id": call["id"],
                             "content": json.dumps(result)})
    raise RuntimeError(f"no answer after {max_steps} steps")


if __name__ == "__main__":
    main()
