"""Tests for eval/add_word.py, on a copy of the test set."""
import importlib.util
import json
import shutil
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location("add_word", Path("eval/add_word.py"))
add_word = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(add_word)

REAL_TEST_SET = Path("eval/translation/en_zh.json")


@pytest.fixture
def test_set(tmp_path) -> Path:
    copy = tmp_path / "en_zh.json"
    shutil.copy(REAL_TEST_SET, copy)
    return copy


def run(test_set: Path, *args: str) -> int:
    return add_word.main([*args, "--file", str(test_set)])


def test_the_real_file_keeps_its_layout():
    # Writing the file back unchanged must give the same bytes, so a diff shows only real changes.
    assert add_word.dump(add_word.load(REAL_TEST_SET)) == REAL_TEST_SET.read_text(encoding="utf-8")


def test_a_new_word_goes_into_the_reported_group(test_set, capsys):
    before = test_set.read_text(encoding="utf-8").splitlines()
    assert run(test_set, "pitcher", "投手", "水罐", "投手") == 0

    words = json.loads(test_set.read_text(encoding="utf-8"))["words"]
    assert words["pitcher"] == {"group": "reported", "accept": ["投手", "水罐"]}  # no repeats
    after = test_set.read_text(encoding="utf-8").splitlines()
    added = [line for line in after if line not in before]
    # The word before it gets a comma, a blank line starts the new group, then the new word.
    assert [line.strip() for line in added if line.strip()] == [
        '"marathon":    {"group": "hard", "accept": ["马拉松"]},',
        '"pitcher":     {"group": "reported", "accept": ["投手", "水罐"]}']
    assert "Added 'pitcher' (reported)" in capsys.readouterr().out


def test_an_existing_word_only_gets_the_new_answers(test_set, capsys):
    run(test_set, "bat", "蝙蝠", "球拍子")
    words = json.loads(test_set.read_text(encoding="utf-8"))["words"]
    assert words["bat"]["accept"] == ["蝙蝠", "球棒", "球拍", "棒", "球拍子"]
    assert words["bat"]["group"] == "ambiguous"  # unchanged without --group
    assert "now accepts 球拍子" in capsys.readouterr().out


def test_nothing_new_changes_nothing(test_set, capsys):
    before = test_set.read_text(encoding="utf-8")
    run(test_set, "bat", "蝙蝠")
    assert test_set.read_text(encoding="utf-8") == before
    assert "nothing changed" in capsys.readouterr().out


def test_group_can_be_changed(test_set):
    run(test_set, "bat", "蝙蝠", "--group", "reported")
    assert json.loads(test_set.read_text(encoding="utf-8"))["words"]["bat"]["group"] == "reported"


@pytest.mark.parametrize("args, message", [
    (["pitcher", " "], "at least one accepted translation"),
    (["pitcher", "jug"], "should be Chinese"),
])
def test_bad_input_is_an_error_and_leaves_the_file_alone(test_set, capsys, args, message):
    before = test_set.read_text(encoding="utf-8")
    assert run(test_set, *args) == 1
    assert message in capsys.readouterr().err
    assert test_set.read_text(encoding="utf-8") == before
