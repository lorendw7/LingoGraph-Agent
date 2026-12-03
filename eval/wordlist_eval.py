"""Stage 1a: how many English "beginner" words are not real beginner words?

Usage (from the project root):
    python eval/wordlist_eval.py tag      # POS-tag every beginner word once (slow, cached)
    python eval/wordlist_eval.py sample   # write the before/after samples to judge
    python eval/wordlist_eval.py score    # score the judged samples and compare filters

The judged labels live in eval/wordlist/judgments.csv (see eval/wordlist/RULES.md).
"""
import csv
import json
import random
import sys
from collections import Counter
from pathlib import Path

DATA = Path("data/English/word-list-cleaned.json")
OUT = Path("eval/wordlist")
POS_CACHE = OUT / "beginner_pos.json"
JUDGMENTS = OUT / "judgments.csv"
UNUSABLE = {"letter", "name", "abbreviation", "capitalized", "foreign", "archaic", "offensive"}
SAMPLE_SIZE = 50


def beginner_words() -> list[str]:
    data = json.loads(DATA.read_text(encoding="utf-8"))
    return sorted({v["word"] for v in data.values() if v["word_difficulty"] == "beginner"})


def tag() -> None:
    """Tag each word on its own, the same way the cleaning notebook lemmatises it."""
    import spacy

    nlp = spacy.load("en_core_web_trf", disable=["parser", "ner"])
    words = beginner_words()
    pos = {w: doc[0].pos_ for w, doc in zip(words, nlp.pipe(words, batch_size=256))}
    POS_CACHE.write_text(json.dumps(pos, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"Tagged {len(pos)} words: {Counter(pos.values()).most_common()}")


def no_propn(word: str, pos: dict) -> bool:
    """The filter under test: drop words that spaCy tags as proper nouns."""
    return pos[word] != "PROPN"


def sample() -> None:
    words = beginner_words()
    pos = json.loads(POS_CACHE.read_text(encoding="utf-8"))

    before = random.Random(1).sample(words, SAMPLE_SIZE)
    filtered = [w for w in words if no_propn(w, pos) and w not in before]
    after = random.Random(2).sample(filtered, SAMPLE_SIZE)

    print(f"Beginner words: {len(words)}; after the PROPN filter: {len(filtered) + sum(no_propn(w, pos) for w in before)}")
    for name, sample_words in (("before", before), ("after", after)):
        (OUT / f"sample_{name}.json").write_text(json.dumps(sample_words, indent=0), encoding="utf-8")
        print(name, sample_words)


def score() -> None:
    pos = json.loads(POS_CACHE.read_text(encoding="utf-8"))
    rows = list(csv.DictReader(JUDGMENTS.open(encoding="utf-8")))

    for name in ("before", "after"):
        labels = [r["label"] for r in rows if r["sample"] == name]
        assert len(labels) == SAMPLE_SIZE, (name, len(labels))
        unusable = sum(label in UNUSABLE for label in labels)
        too_hard = labels.count("too_hard")
        ok = labels.count("ok")
        print(f"\n[{name}] unusable {unusable}/{SAMPLE_SIZE} ({unusable / SAMPLE_SIZE:.0%}), "
              f"too_hard {too_hard} ({too_hard / SAMPLE_SIZE:.0%}), ok {ok} ({ok / SAMPLE_SIZE:.0%})")
        print("  by label:", Counter(labels).most_common())

    # What would each candidate filter do to the judged "before" sample?
    before = [r for r in rows if r["sample"] == "before"]
    candidates = {
        "drop PROPN (spaCy)": lambda w: no_propn(w, pos),
        "drop words with a capital letter or length 1": lambda w: w == w.lower() and len(w) > 1,
    }
    print("\nFilters applied to the judged 'before' sample:")
    for name, keep in candidates.items():
        dropped = [r for r in before if not keep(r["word"])]
        bad_dropped = sum(r["label"] in UNUSABLE for r in dropped)
        bad_total = sum(r["label"] in UNUSABLE for r in before)
        good_dropped = [r["word"] for r in dropped if r["label"] not in UNUSABLE]
        print(f"  {name}: drops {len(dropped)}, of which unusable {bad_dropped}/{bad_total}; "
              f"usable words lost: {good_dropped}")
        missed = [f"{r['word']} ({pos[r['word']]})" for r in before
                  if r["label"] in UNUSABLE and keep(r["word"])]
        print(f"    unusable words it keeps: {missed}")


def capital_or_single(word: str) -> bool:
    """The second filter: drop words with a capital letter or only one character."""
    return word == word.lower() and len(word) > 1


def compare() -> None:
    """Stage 2: compare the filters on a fresh sample that neither filter was designed from."""
    pos = json.loads(POS_CACHE.read_text(encoding="utf-8"))
    rows = [r for r in csv.DictReader(JUDGMENTS.open(encoding="utf-8")) if r["sample"] == "fresh"]
    unusable = [r for r in rows if r["label"] in UNUSABLE]
    print(f"Fresh sample: {len(rows)} words, {len(unusable)} unusable ({len(unusable) / len(rows):.0%}), "
          f"{sum(r['label'] == 'ok' for r in rows)} ok, {sum(r['label'] == 'too_hard' for r in rows)} too_hard")

    candidates = {
        "no filter": lambda w: True,
        "drop PROPN": lambda w: no_propn(w, pos),
        "drop capital or single character": capital_or_single,
        "both": lambda w: no_propn(w, pos) and capital_or_single(w),
    }
    print(f"\n{'filter':<34}{'unusable removed':>18}{'ok lost':>9}{'too_hard lost':>15}{'unusable left':>16}")
    for name, keep in candidates.items():
        kept = [r for r in rows if keep(r["word"])]
        dropped = [r for r in rows if not keep(r["word"])]
        removed = sum(r["label"] in UNUSABLE for r in dropped)
        ok_lost = [r["word"] for r in dropped if r["label"] == "ok"]
        hard_lost = [r["word"] for r in dropped if r["label"] == "too_hard"]
        left = sum(r["label"] in UNUSABLE for r in kept)
        print(f"{name:<34}{f'{removed}/{len(unusable)}':>18}{len(ok_lost):>9}{len(hard_lost):>15}"
              f"{f'{left}/{len(kept)} ({left / len(kept):.0%})':>16}")
        if ok_lost:
            print(f"    ok words lost: {ok_lost}")
        missed = [r["word"] for r in kept if r["label"] in UNUSABLE]
        if missed and name != "no filter":
            print(f"    unusable words kept: {missed}")


if __name__ == "__main__":
    {"tag": tag, "sample": sample, "score": score, "compare": compare}[sys.argv[1]]()
