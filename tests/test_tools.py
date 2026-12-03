"""Unit tests for agent/tool.py. No real model and no real data/ folder are used.

Run from the project root:  python -m pytest
"""
import json

import pytest
from langchain_core.messages import AIMessage

import agent.tool as tool

WORDS = {
    "0": {"word": "house", "word_difficulty": "beginner"},
    "1": {"word": "dog", "word_difficulty": "beginner"},
    "2": {"word": "water", "word_difficulty": "beginner"},
    "3": {"word": "journalist", "word_difficulty": "intermediate"},
    "4": {"word": "syndrome", "word_difficulty": "advanced"},
}


@pytest.fixture(autouse=True)
def word_lists(tmp_path, monkeypatch):
    """A small English word list in a temporary data/ folder."""
    folder = tmp_path / "English"
    folder.mkdir()
    (folder / tool.WORD_LIST_FILE).write_text(json.dumps(WORDS), encoding="utf-8")
    (tmp_path / "French").mkdir()  # a folder without a word list does not count as a language
    monkeypatch.setattr(tool, "DATA_DIR", tmp_path)


class FakeModel:
    """Stands in for ChatOllama: returns a fixed reply and remembers the prompt."""

    def __init__(self, reply):
        self.reply = reply  # a string (Ollama) or a list of content blocks (Gemini)
        self.prompts = []

    def invoke(self, messages):
        self.prompts.append(messages[0].content)
        return AIMessage(content=self.reply)


def use_model(monkeypatch, reply) -> FakeModel:
    fake = FakeModel(reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False))
    monkeypatch.setattr(tool, "translation_model", fake)
    return fake


def translate(words, source="English", target="Chinese"):
    return tool.translate_words.invoke(
        {"random_words": words, "source_language": source, "target_language": target}
    )


# --- languages --------------------------------------------------------------

def test_available_languages_only_lists_folders_with_a_word_list():
    assert tool.available_languages() == ["English"]


@pytest.mark.parametrize("name", ["English", "english", "ENGLISH", " English "])
def test_language_name_is_matched_in_any_case(name):
    assert tool.resolve_language(name) == "English"


def test_unknown_language_lists_the_available_ones():
    with pytest.raises(ValueError, match="no word list for 'French'.*Available languages: English"):
        tool.get_n_random_words.invoke({"language": "French", "n": 2})


# --- get_n_random_words -----------------------------------------------------

def test_returns_n_different_words_from_the_list():
    words = tool.get_n_random_words.invoke({"language": "english", "n": 3})
    assert len(words) == 3
    assert len(set(words)) == 3
    assert set(words) <= {entry["word"] for entry in WORDS.values()}


def test_all_words_can_be_requested():
    words = tool.get_n_random_words.invoke({"language": "English", "n": 5})
    assert sorted(words) == sorted(entry["word"] for entry in WORDS.values())


@pytest.mark.parametrize("n", [0, -3])
def test_fewer_than_one_word_is_an_error(n):
    with pytest.raises(ValueError, match="at least 1"):
        tool.get_n_random_words.invoke({"language": "English", "n": n})


def test_too_many_words_says_how_many_there_are():
    with pytest.raises(ValueError, match="only 5 English words.*5 or fewer"):
        tool.get_n_random_words.invoke({"language": "English", "n": 6})


# --- get_n_random_words_by_difficulty_level ---------------------------------

def test_only_words_of_the_level_are_returned():
    words = tool.get_n_random_words_by_difficulty_level.invoke(
        {"language": "English", "difficulty_level": "beginner", "n": 3}
    )
    assert sorted(words) == ["dog", "house", "water"]


def test_level_name_is_matched_in_any_case():
    words = tool.get_n_random_words_by_difficulty_level.invoke(
        {"language": "English", "difficulty_level": " Advanced ", "n": 1}
    )
    assert words == ["syndrome"]


def test_unknown_level_lists_the_valid_ones():
    with pytest.raises(ValueError, match="Unknown difficulty level 'easy'.*beginner, intermediate, advanced"):
        tool.get_n_random_words_by_difficulty_level.invoke(
            {"language": "English", "difficulty_level": "easy", "n": 1}
        )


def test_too_many_words_of_a_level_says_how_many_there_are():
    with pytest.raises(ValueError, match="only 1 intermediate English words"):
        tool.get_n_random_words_by_difficulty_level.invoke(
            {"language": "English", "difficulty_level": "intermediate", "n": 2}
        )


# --- translate_words --------------------------------------------------------

def test_translations_keep_the_input_order(monkeypatch):
    use_model(monkeypatch, {"translations": [
        {"source": "dog", "target": "狗"},
        {"source": "house", "target": "房子"},
    ]})
    result = translate(["house", "dog"])
    assert result == {
        "translations": [{"source": "house", "target": "房子"}, {"source": "dog", "target": "狗"}],
        "missing": [],
    }


def test_word_left_out_by_the_model_is_missing_not_copied(monkeypatch):
    use_model(monkeypatch, {"translations": [{"source": "house", "target": "房子"}]})
    result = translate(["house", "forofos"])
    assert result["translations"][1] == {"source": "forofos", "target": None}
    assert result["missing"] == ["forofos"]


@pytest.mark.parametrize("target", [None, "", "   "])
def test_null_or_empty_target_is_missing(monkeypatch, target):
    use_model(monkeypatch, {"translations": [{"source": "Brad", "target": target}]})
    assert translate(["Brad"])["missing"] == ["Brad"]


def test_source_is_matched_ignoring_case(monkeypatch):
    use_model(monkeypatch, {"translations": [{"source": "House", "target": "房子"}]})
    assert translate(["house"])["translations"] == [{"source": "house", "target": "房子"}]


def test_json_inside_markdown_fences_is_read(monkeypatch):
    reply = '```json\n{"translations": [{"source": "dog", "target": "狗"}]}\n```'
    use_model(monkeypatch, reply)
    assert translate(["dog"])["missing"] == []


def test_reply_as_a_list_of_content_blocks_is_read(monkeypatch):
    # Gemini returns the text as content blocks, not as one string.
    blocks = [{"type": "text", "text": '{"translations": [{"source": "dog", "target": "狗"}]}',
               "extras": {"signature": "abc"}}]
    monkeypatch.setattr(tool, "translation_model", FakeModel(blocks))
    assert translate(["dog"])["translations"] == [{"source": "dog", "target": "狗"}]


def test_json_after_extra_text_is_read(monkeypatch):
    use_model(monkeypatch, 'Sure! {"translations": [{"source": "dog", "target": "狗"}]} Done.')
    assert translate(["dog"])["translations"][0]["target"] == "狗"


@pytest.mark.parametrize("reply", ["not json at all", "{broken", "[]", '{"translations": "oops"}'])
def test_unreadable_reply_marks_every_word_missing(monkeypatch, reply):
    use_model(monkeypatch, reply)
    assert translate(["house", "dog"])["missing"] == ["house", "dog"]


def test_prompt_names_the_languages_and_the_words(monkeypatch):
    fake = use_model(monkeypatch, {"translations": []})
    translate(["casa"], source="Spanish", target="English")
    assert "from Spanish to English" in fake.prompts[0]
    assert '["casa"]' in fake.prompts[0]
    assert "null" in fake.prompts[0]
