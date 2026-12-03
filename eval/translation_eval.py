"""Stage 1b: how good is translate_words, English -> Simplified Chinese?

Usage (from the project root, with the configured model available):
    python eval/translation_eval.py
    python eval/translation_eval.py summary [runs file]

Runs the test set (eval/translation/en_zh.json; add words with eval/add_word.py) through agent.tool.translate_words in batches of 10 (the size the agent
uses), 3 runs at temperature 0.7 (the Stage 1 setting) and 3 runs at temperature 0 (the current one). Writes every
answer to eval/translation/runs.json (runs_<provider>.json for a hosted model) and prints the
summary. Set EVAL_OUT to write somewhere else, e.g. to keep runs of two settings apart, and
EVAL_MIN_ACCURACY (e.g. 0.95) to exit with code 1 when fewer translations are accepted (used in CI).
"""
import json
import os
import re
import sys
import time
from pathlib import Path


sys.path.insert(0, ".")
import agent.tool as tool  # noqa: E402
from agent import models  # noqa: E402
from rate_wait import WaitClock  # noqa: E402  (eval/rate_wait.py)

TEST_SET = Path("eval/translation/en_zh.json")
# Local Ollama runs keep the original file name; a hosted model gets its own, e.g. runs_gemini.json.
OUT = Path(os.getenv("EVAL_OUT") or ("eval/translation/runs.json" if models.provider() == "ollama"
                                     else f"eval/translation/runs_{models.provider()}.json"))
RUNS = 3
BATCH = 10
# Hosted models get one group at the tool's own temperature, 0. Gemini 3 ignores it and keeps its
# default (see agent/models.py); the results record the temperature the model really used (None there).
TEMPERATURES = [0.7, 0.0] if models.provider() == "ollama" else [0.0]
SPLIT = re.compile(r"[，,、/；;（）()\s]+")


class RecordingModel:
    """Wraps the real model so we can see the raw reply that translate_words parsed."""

    def __init__(self, temperature: float | None):
        self.model = models.chat_model(temperature=temperature, reasoning=False)
        self.raw = []
        self.tokens = {"input": 0, "output": 0}

    def invoke(self, messages):
        reply = self.model.invoke(messages)
        self.raw.append(reply.text)
        usage = reply.usage_metadata or {}
        self.tokens["input"] += usage.get("input_tokens", 0)
        self.tokens["output"] += usage.get("output_tokens", 0)
        return reply


def is_correct(target: str | None, accept: list[str]) -> bool:
    if not target:
        return False
    target = target.strip()
    return target in accept or any(part in accept for part in SPLIT.split(target) if part)


def parses_as_json(text: str) -> bool:
    try:
        json.loads(text)
        return True
    except ValueError:
        return False


def main():
    words = json.loads(TEST_SET.read_text(encoding="utf-8"))["words"]
    word_list = list(words)
    results = []
    clock = WaitClock()

    for temperature in TEMPERATURES:
        for run in range(1, RUNS + 1):
            recorder = RecordingModel(temperature)
            tool.translation_model = recorder
            clock.take()
            start = time.time()
            answers = {}
            for i in range(0, len(word_list), BATCH):
                batch = word_list[i:i + BATCH]
                out = tool.translate_words.invoke(
                    {"random_words": batch, "source_language": "English", "target_language": "Chinese"}
                )
                answers.update({t["source"]: t["target"] for t in out["translations"]})
            results.append({
                "temperature": getattr(recorder.model, "temperature", temperature),  # what the model used
                # Gemini's thinking settings (None = the model's default); Ollama has neither.
                "thinking": {key: getattr(recorder.model, key, None) for key in ("thinking_budget", "reasoning_effort")},
                "run": run,
                "seconds": round(time.time() - start, 1),
                "rate_limit_wait": clock.take(),  # included in seconds
                "model": models.describe(),
                "tokens": recorder.tokens,
                "raw_replies": recorder.raw,
                "answers": answers,
            })
            print(f"temperature {temperature} run {run}: {time.time() - start:.0f}s", flush=True)

    OUT.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    summarize(words, results)
    return check_accuracy(words, results, os.getenv("EVAL_MIN_ACCURACY"))


def check_accuracy(words, results, minimum: str | None) -> int:
    """0 if the share of accepted translations (all runs) is at least `minimum`, else 1."""
    if not minimum:
        return 0
    accepted = sum(is_correct(r["answers"][w], words[w]["accept"]) for r in results for w in words)
    share = accepted / (len(words) * len(results))
    passed = share >= float(minimum)
    print(f"\nAccepted {accepted}/{len(words) * len(results)} ({share:.1%}); minimum {float(minimum):.0%}: "
          f"{'pass' if passed else 'FAIL'}")
    return 0 if passed else 1


def summarize(words, results):
    groups = sorted({w["group"] for w in words.values()})
    for temperature in dict.fromkeys(r["temperature"] for r in results):  # the groups in this file
        runs = [r for r in results if r["temperature"] == temperature]
        n_words = len(words) * len(runs)
        correct = sum(is_correct(r["answers"][w], words[w]["accept"]) for r in runs for w in words)
        identity = sum(r["answers"][w] == w for r in runs for w in words)
        missing = sum(r["answers"][w] is None for r in runs for w in words)
        replies = [raw for r in runs for raw in r["raw_replies"]]
        strict_fail = sum(not parses_as_json(raw) for raw in replies)
        thinking = {k: v for k, v in (runs[0].get("thinking") or {}).items() if v is not None}
        print(f"\n== {runs[0].get('model', 'ollama:qwen3:8b')}, temperature {temperature}"
              f"{', thinking ' + str(thinking) if thinking else ''} "
              f"({len(runs)} runs, {n_words} translations, {len(replies)} model calls)")
        if runs[0].get("tokens"):
            tin = sum(r["tokens"]["input"] for r in runs) / len(runs)
            tout = sum(r["tokens"]["output"] for r in runs) / len(runs)
            secs = sum(r["seconds"] for r in runs) / len(runs)
            wait = sum(r.get("rate_limit_wait") or 0 for r in runs) / len(runs)
            print(f"per run of 40 words: {secs:.1f} s ({wait:.1f} s of it waiting for the rate limit), "
                  f"{tin:.0f} input + {tout:.0f} output tokens")
        print(f"accuracy {correct}/{n_words} ({correct / n_words:.0%}); original word returned {identity}; "
              f"marked missing {missing}; "
              f"replies that are not plain JSON {strict_fail}/{len(replies)}")
        for g in groups:
            ws = [w for w in words if words[w]["group"] == g]
            c = sum(is_correct(r["answers"][w], words[w]["accept"]) for r in runs for w in ws)
            print(f"  {g:<12} {c}/{len(ws) * len(runs)}")
        consistent = sum(len({r["answers"][w] for r in runs}) == 1 for w in words)
        print(f"  same answer in all {len(runs)} runs: {consistent}/{len(words)} words")
        wrong = sorted({(w, r["answers"][w]) for r in runs for w in words
                        if not is_correct(r["answers"][w], words[w]["accept"])})
        print("  not accepted:", wrong)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "summary":
        # python eval/translation_eval.py summary [runs file], e.g. eval/translation/runs_stage1.json
        runs_file = Path(sys.argv[2]) if len(sys.argv) > 2 else OUT
        summarize(json.loads(TEST_SET.read_text(encoding="utf-8"))["words"],
                  json.loads(runs_file.read_text(encoding="utf-8")))
    else:
        sys.exit(main())
