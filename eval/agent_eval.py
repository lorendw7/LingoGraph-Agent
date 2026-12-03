"""Stage 1c: does the agent pick the right tools with the right arguments?

Usage (from the project root, with the configured model available):
    python eval/agent_eval.py                        # run every case 3 times, then summarize
    python eval/agent_eval.py summary [runs file]    # summarize saved runs again

Each run goes through main.build_graph() unchanged. Results are saved to eval/agent/runs.json for
Ollama, or eval/agent/runs_<provider>.json for a hosted model (see MODEL_PROVIDER in .env.example).
"""
import asyncio
import json
import os
import sys
import time
from collections import defaultdict
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

sys.path.insert(0, ".")
import agent.tool as tool  # noqa: E402
import main  # noqa: E402
from agent import models  # noqa: E402
from rate_wait import WaitClock  # noqa: E402  (eval/rate_wait.py)

CASES = Path("eval/agent/cases.json")
# Local Ollama runs keep the original file name; a hosted model gets its own, e.g. runs_gemini.json.
OUT = Path(os.getenv("EVAL_OUT")  # e.g. to keep runs of two settings apart
           or ("eval/agent/runs.json" if models.provider() == "ollama" else f"eval/agent/runs_{models.provider()}.json"))


class TokenCounter:
    """Wraps the translation tool's model to count its tokens (they are not in the graph messages)."""

    def __init__(self, model):
        self.model, self.input, self.output = model, 0, 0

    def invoke(self, messages):
        reply = self.model.invoke(messages)
        usage = reply.usage_metadata or {}
        self.input += usage.get("input_tokens", 0)
        self.output += usage.get("output_tokens", 0)
        return reply


RUNS = 3
WORD_TOOLS = {"get_n_random_words", "get_n_random_words_by_difficulty_level"}


async def run_case(graph, case, clock: WaitClock) -> dict:
    """Run one request; keep the last state even if a tool raises and stops the graph."""
    state = {"messages": []}
    error = None
    current = tool.translation_model
    real_model = current.model if isinstance(current, TokenCounter) else current
    counter = tool.translation_model = TokenCounter(real_model)
    clock.take()
    start = time.time()
    try:
        async for state in graph.astream(
            {"messages": [HumanMessage(content=case["prompt"])]},
            stream_mode="values",
        ):  # the graph's own recursion_limit from main.py applies
            pass
    except Exception as exc:  # noqa: BLE001 - we want to record every failure
        error = f"{type(exc).__name__}: {exc}"[:300]

    calls, outputs = [], {}
    for msg in state["messages"]:
        if isinstance(msg, AIMessage):
            calls += [{"id": c["id"], "name": c["name"], "args": c["args"]} for c in msg.tool_calls]
        elif isinstance(msg, ToolMessage):
            outputs[msg.tool_call_id] = msg.content
    for call in calls:
        call["output"] = outputs.get(call["id"])

    last = state["messages"][-1] if state["messages"] else None
    usage = [m.usage_metadata or {} for m in state["messages"] if isinstance(m, AIMessage)]
    return {
        "model": models.describe(),
        "tokens": {
            "input": sum(u.get("input_tokens", 0) for u in usage) + counter.input,
            "output": sum(u.get("output_tokens", 0) for u in usage) + counter.output,
        },
        "seconds": round(time.time() - start, 1),
        "rate_limit_wait": clock.take(),  # included in seconds
        "error": error,
        "calls": calls,
        "model_turns": sum(isinstance(m, AIMessage) for m in state["messages"]),
        "final_answer": last.text if isinstance(last, AIMessage) else None,
    }


def score(case, run) -> dict:
    calls = run["calls"]
    word_calls = [c for c in calls if c["name"] in WORD_TOOLS]
    translate_calls = [c for c in calls if c["name"] == "translate_words"]
    first = word_calls[0] if word_calls else None

    if case.get("zero_ok") and (first is None or first["args"].get("n") == 0):
        right_tool = right_args = True
        language_exact = True
    else:
        right_tool = first is not None and first["name"] == case["tool"]
        args = first["args"] if first else {}
        language = str(args.get("language", ""))
        right_args = (
            right_tool
            and language.lower() == case["language"].lower()
            and args.get("n") == case["n"]
            and (case["difficulty"] is None or args.get("difficulty_level") == case["difficulty"])
        )
        language_exact = language == case["language"]

    if case["translate_to"] is None or case.get("expect_error"):
        right_translate = not translate_calls
    else:
        right_translate = bool(translate_calls) and all(
            str(c["args"].get("target_language", "")).lower() == case["translate_to"].lower()
            and str(c["args"].get("source_language", "")).lower() == case["language"].lower()
            for c in translate_calls
        )

    # Words sent for translation that the word tool never returned.
    returned = set()
    for c in word_calls:
        try:
            returned |= set(json.loads(c["output"] or "[]"))
        except (TypeError, ValueError):
            pass
    sent = [w for c in translate_calls for w in c["args"].get("random_words", [])]
    invented = [w for w in sent if w not in returned]

    # The same tool called again with the same arguments: the model is stuck in a loop.
    seen = [(c["name"], json.dumps(c["args"], sort_keys=True)) for c in calls]
    repeated = len(seen) != len(set(seen))

    # Translations that just return the source word (translate_words hides a missed word this way).
    identity = missing = total = 0
    for c in translate_calls:
        try:
            pairs = json.loads(c["output"] or "{}").get("translations", [])
        except (TypeError, ValueError):
            pairs = []
        total += len(pairs)
        identity += sum(p.get("source") == p.get("target") for p in pairs)
        missing += sum(p.get("target") is None for p in pairs)

    return {
        "completed": run["error"] is None,
        "answered": bool(run["final_answer"]) and run["error"] is None,
        "right_tool": right_tool,
        "right_args": right_args,
        "language_exact": language_exact,
        "right_translate": right_translate,
        "no_repeats": not repeated,
        "all_right": (run["error"] is None and bool(run["final_answer"]) and right_tool and right_args
                      and right_translate and not repeated),
        "identity": identity,
        "missing": missing,
        "translated": total,
        "tool_calls": len(calls),
        "invented_words": invented,
    }


async def run_all():
    cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
    graph = await main.build_graph()
    clock = WaitClock()
    results = []
    for case in cases:
        for i in range(1, RUNS + 1):
            run = await run_case(graph, case, clock)
            run.update({"case": case["id"], "run": i})
            results.append(run)
            print(f"case {case['id']:>2} run {i}: {run['seconds']:>5}s "
                  f"calls={[c['name'] for c in run['calls']]} error={run['error'] and run['error'][:80]}",
                  flush=True)
            OUT.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    summarize(cases, results)


def summarize(cases, results):
    by_id = {c["id"]: c for c in cases}
    scored = [(by_id[r["case"]], r, score(by_id[r["case"]], r)) for r in results]
    n = len(scored)

    def rate(key, rows=scored):
        k = sum(s[key] for _, _, s in rows)
        return f"{k}/{len(rows)} ({k / len(rows):.0%})"

    print(f"\n== {results[0].get('model', 'ollama:qwen3:8b')}: {n} runs ({len(cases)} cases x {RUNS})")
    for key in ("completed", "answered", "right_tool", "right_args", "language_exact", "right_translate", "no_repeats",
                "all_right"):
        print(f"  {key:<16} {rate(key)}")
    print(f"  tool calls per run: mean {sum(s['tool_calls'] for *_, s in scored) / n:.1f}, "
          f"max {max(s['tool_calls'] for *_, s in scored)}")
    times = sorted(r["seconds"] for _, r, _ in scored)
    print(f"  seconds per run: mean {sum(times) / n:.1f}, median {times[n // 2]}, max {times[-1]}")
    waits = [r.get("rate_limit_wait") or 0 for r in results]
    if any(waits):
        own = sorted(r["seconds"] - w for r, w in zip(results, waits))
        print(f"    of which waiting for the rate limit (MODEL_RPM): mean {sum(waits) / n:.1f}; "
              f"without it: mean {sum(own) / n:.1f}, median {own[n // 2]:.1f}, max {own[-1]:.1f}")
    if "tokens" in results[0]:
        tin = sum(r["tokens"]["input"] for r in results) / n
        tout = sum(r["tokens"]["output"] for r in results) / n
        print(f"  tokens per run (agent + translation): {tin:.0f} input, {tout:.0f} output")
    identity = sum(s["identity"] for *_, s in scored)
    translated = sum(s["translated"] for *_, s in scored)
    missing = sum(s["missing"] for *_, s in scored)
    print(f"  translations that return the source word: {identity}/{translated} ({identity / translated:.0%})")
    print(f"  translations marked missing: {missing}/{translated} ({missing / translated:.0%})")
    for lang in sorted({c["language"] for c, *_ in scored if c["translate_to"]}):
        rows = [s for c, _, s in scored if c["translate_to"] and c["language"] == lang]
        i, t = sum(s["identity"] for s in rows), sum(s["translated"] for s in rows)
        if t:
            print(f"    from {lang}: {i}/{t} ({i / t:.0%})")
    invented = [(c["id"], w) for c, _, s in scored for w in s["invented_words"]]
    print(f"  runs with invented words: {sum(bool(s['invented_words']) for *_, s in scored)}; words: {invented}")

    print("\nBy kind (all_right):")
    kinds = defaultdict(list)
    for row in scored:
        kinds[row[0]["kind"]].append(row)
    for kind, rows in sorted(kinds.items()):
        print(f"  {kind:<16} {rate('all_right', rows)}")

    print("\nPer case (all_right in 3 runs; problems):")
    for case in cases:
        rows = [row for row in scored if row[0]["id"] == case["id"]]
        problems = []
        for _, r, s in rows:
            if r["error"]:
                problems.append(r["error"].split(":")[0])
            elif not s["all_right"]:
                first = next((c for c in r["calls"] if c["name"] in WORD_TOOLS), None)
                problems.append(f"{[c['name'] for c in r['calls']]} {first and first['args']}")
        ok = sum(s["all_right"] for *_, s in rows)
        print(f"  {case['id']:>2} {case['kind']:<16} {ok}/{len(rows)}  {case['prompt']}")
        for p in sorted(set(problems)):
            print(f"       - {p}")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "summary":
        # python eval/agent_eval.py summary [runs file], e.g. eval/agent/runs_stage1.json
        runs_file = Path(sys.argv[2]) if len(sys.argv) > 2 else OUT
        summarize(json.loads(CASES.read_text(encoding="utf-8"))["cases"],
                  json.loads(runs_file.read_text(encoding="utf-8")))
    else:
        asyncio.run(run_all())
