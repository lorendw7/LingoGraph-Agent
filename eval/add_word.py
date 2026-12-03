"""Add a word to the translation test set (eval/translation/en_zh.json), or more accepted answers to one.

Usage (from the project root):
    python eval/add_word.py pitcher 投手 水罐          # a word the model translated wrongly
    python eval/add_word.py pitcher 大水罐             # pitcher exists: only adds the new answer
    python eval/add_word.py pitcher 投手 --group ambiguous

New words go into the group "reported" unless --group says otherwise, so the summary of
eval/translation_eval.py shows how the model does on words it once got wrong. The test set is English to
Simplified Chinese; accept every translation a teacher would mark as right, not only the best one.
"""
import argparse
import json
import sys
from pathlib import Path

TEST_SET = Path("eval/translation/en_zh.json")
DEFAULT_GROUP = "reported"


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def dump(data: dict) -> str:
    """The file's own layout: one word per line, the entries lined up, so a diff shows one line per word."""
    words = data["words"]
    width = max([len(json.dumps(w, ensure_ascii=False)) + 1 for w in words] + [14]) + 1
    entries = list(words.items())
    lines = []
    for i, (w, entry) in enumerate(entries):
        line = f'    {(json.dumps(w, ensure_ascii=False) + ":").ljust(width)}{json.dumps(entry, ensure_ascii=False)}'
        if i < len(entries) - 1:
            line += ","
            if entries[i + 1][1]["group"] != entry["group"]:
                line += "\n"  # a blank line before the next group
        lines.append(line)
    head = [f"  {json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False)}," for k, v in data.items()
            if k != "words"]
    return "{\n" + "\n".join(head) + '\n  "words": {\n' + "\n".join(lines) + "\n  }\n}\n"


def add(data: dict, word: str, answers: list[str], group: str | None = None) -> str:
    """Change `data` in place and say what changed."""
    word = word.strip()
    answers = list(dict.fromkeys(a.strip() for a in answers if a.strip()))  # no blanks, no repeats
    if not word:
        raise ValueError("The word is empty.")
    if not answers:
        raise ValueError(f"Give at least one accepted translation for '{word}'.")
    if any(c.isascii() and c.isalpha() for a in answers for c in a):
        raise ValueError(f"The accepted translations should be Chinese, got {answers}. Usage: WORD ANSWER...")

    words = data["words"]
    entry = words.get(word)
    if entry is None:
        words[word] = {"group": group or DEFAULT_GROUP, "accept": answers}
        return f"Added '{word}' ({group or DEFAULT_GROUP}): {', '.join(answers)}"

    new = [a for a in answers if a not in entry["accept"]]
    entry["accept"] += new
    changes = [f"accepts {', '.join(new)}"] if new else []
    if group and group != entry["group"]:
        changes.append(f"group {entry['group']} -> {group}")
        entry["group"] = group
    if not changes:
        return f"'{word}' already accepts {', '.join(answers)}; nothing changed."
    return f"'{word}' now " + " and ".join(changes) + f" (all: {', '.join(entry['accept'])})"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("word", help="the English word")
    parser.add_argument("answers", nargs="+", help="accepted Simplified Chinese translations")
    parser.add_argument("--group", help=f"default for a new word: {DEFAULT_GROUP}")
    parser.add_argument("--file", type=Path, default=TEST_SET, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    data = load(args.file)
    try:
        message = add(data, args.word, args.answers, args.group)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    args.file.write_text(dump(data), encoding="utf-8")
    print(message)
    print(f"The test set has {len(data['words'])} words. Check them with: python eval/translation_eval.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
