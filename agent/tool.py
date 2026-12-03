import json
import random
import re
from pathlib import Path

from langchain_core.messages import HumanMessage
from langchain_core.tools import tool

from agent.models import chat_model

DATA_DIR = Path("data")
WORD_LIST_FILE = "word-list-cleaned.json"
DIFFICULTY_LEVELS = ("beginner", "intermediate", "advanced")

# Temperature 0: same accuracy as 0.7 in Stage 1, and the answers are repeatable.
# reasoning=False: qwen3 on Ollama thinks by default; skip it so the reply is plain JSON.
translation_model = chat_model(temperature=0, reasoning=False)


# ---------------------------------------------------------------------------
# Helpers. They raise ValueError with a message written for the model: main.py
# sends the message back to the model instead of stopping the agent.
# ---------------------------------------------------------------------------

def available_languages() -> list[str]:
    """Languages that have a cleaned word list, e.g. ["English", "Spanish"]."""
    return sorted(path.parent.name for path in DATA_DIR.glob(f"*/{WORD_LIST_FILE}"))


def resolve_language(language: str) -> str:
    """Match a language name in any case ("spanish" -> "Spanish") to a word list folder."""
    languages = available_languages()
    for name in languages:
        if name.lower() == language.strip().lower():
            return name
    raise ValueError(
        f"There is no word list for '{language}'. "
        f"Available languages: {', '.join(languages) or 'none'}."
    )


def load_words(language: str, difficulty_level: str | None = None) -> list[str]:
    """All words of a language, optionally only one difficulty level."""
    name = resolve_language(language)
    data = json.loads((DATA_DIR / name / WORD_LIST_FILE).read_text(encoding="utf-8"))
    return [
        entry["word"]
        for entry in data.values()
        if difficulty_level is None or entry.get("word_difficulty") == difficulty_level
    ]


def sample_words(words: list[str], n: int, description: str) -> list[str]:
    """Pick n different words, or explain why that is not possible."""
    if n < 1:
        raise ValueError(f"The number of words must be at least 1, but it was {n}.")
    if n > len(words):
        raise ValueError(
            f"There are only {len(words)} {description}, so {n} words cannot be returned. "
            f"Ask for {len(words)} or fewer."
        )
    return random.sample(words, n)


def parse_json_object(text: str) -> dict:
    """Read the first JSON object in a model reply, with or without ```json fences."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        parsed = json.loads(text)
    except ValueError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            return {}
        try:
            parsed = json.loads(match.group(0))
        except ValueError:
            return {}
    return parsed if isinstance(parsed, dict) else {}


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

@tool
def get_n_random_words(language: str, n: int) -> list:
    """
    Selects n random words from the word list of a language.

    :param language: The language of the word list, for example "English" or "Spanish".
    :param n: How many words to return. Must be at least 1.
    :return: A list of n different random words.
    """
    words = load_words(language)
    return sample_words(words, n, f"{resolve_language(language)} words")


@tool
def get_n_random_words_by_difficulty_level(language: str, difficulty_level: str, n: int) -> list:
    """
    Selects n random words of one difficulty level from the word list of a language.

    :param language: The language of the word list, for example "English" or "Spanish".
    :param difficulty_level: One of "beginner", "intermediate" or "advanced".
        Use "beginner" for easy words and "advanced" for hard words.
    :param n: How many words to return. Must be at least 1.
    :return: A list of n different random words of that difficulty level.
    """
    level = difficulty_level.strip().lower()
    if level not in DIFFICULTY_LEVELS:
        raise ValueError(
            f"Unknown difficulty level '{difficulty_level}'. Use one of: {', '.join(DIFFICULTY_LEVELS)}."
        )
    words = load_words(language, level)
    return sample_words(words, n, f"{level} {resolve_language(language)} words")


@tool
def translate_words(random_words: list, source_language: str, target_language: str) -> dict:
    """
    Translates a list of words from a source language to a target language.

    :param random_words: The words to translate, exactly as the word tool returned them.
    :param source_language: The language of the words.
    :param target_language: The language to translate the words into.
    :return: {"translations": [{"source": "<word>", "target": "<translation or null>"}, ...],
              "missing": ["<words that could not be translated>"]}.
        A null target means the word was not translated: tell the user, do not make up a translation.
    """
    prompt = (
        "You are a precise translation engine.\n"
        f"Translate each of the following {len(random_words)} words from {source_language} to {target_language}.\n"
        "Return ONLY valid JSON with this exact structure:\n"
        '{"translations": [{"source": "<original>", "target": "<translated>"}, ...]}\n'
        "If a word is not a real word, or you do not know its meaning, use null as its target.\n"
        "No explanations, no extra fields, no markdown.\n"
        f"Words: {json.dumps(random_words, ensure_ascii=False)}"
    )

    response = translation_model.invoke([HumanMessage(content=prompt)])
    # .text joins the text blocks: Gemini returns a list of blocks, Ollama a plain string.
    parsed = parse_json_object(response.text)

    # Map the model's answers back to the input words; match exactly first, then ignoring case.
    exact, lower = {}, {}
    for item in parsed.get("translations", []):
        if isinstance(item, dict) and isinstance(item.get("source"), str):
            target = item.get("target")
            target = target.strip() if isinstance(target, str) and target.strip() else None
            exact.setdefault(item["source"], target)
            lower.setdefault(item["source"].lower(), target)

    translations = [
        {"source": word, "target": exact.get(word, lower.get(word.lower()))}
        for word in random_words
    ]
    return {
        "translations": translations,
        "missing": [t["source"] for t in translations if t["target"] is None],
    }
