"""Tests for the CI threshold in eval/translation_eval.py, on a saved run. No model is called."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, "eval")  # the script imports eval/rate_wait.py the way it does when run directly
SPEC = importlib.util.spec_from_file_location("translation_eval", Path("eval/translation_eval.py"))
translation_eval = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(translation_eval)

WORDS = {"dog": {"group": "common", "accept": ["狗"]}, "cat": {"group": "common", "accept": ["猫"]}}


def runs(*answers):
    return [{"answers": dict(zip(WORDS, a))} for a in answers]


@pytest.mark.parametrize("minimum, expected", [(None, 0), ("", 0), ("0.75", 0), ("0.76", 1), ("1", 1)])
def test_minimum_accuracy_sets_the_exit_code(minimum, expected):
    results = runs(["狗", "猫"], ["狗", "猫"], ["狗", "猫"], ["狗", None])  # 7 of 8 accepted = 87.5%...
    results[0]["answers"]["cat"] = "老虎"                                  # ...now 6 of 8 = 75%
    assert translation_eval.check_accuracy(WORDS, results, minimum) == expected


def test_a_saved_run_passes_the_ci_threshold():
    words = json.loads(Path("eval/translation/en_zh.json").read_text(encoding="utf-8"))["words"]
    saved = json.loads(Path("eval/translation/runs_gemini-2.5-flash_default.json").read_text(encoding="utf-8"))
    assert translation_eval.check_accuracy(words, saved, "0.95") == 0
