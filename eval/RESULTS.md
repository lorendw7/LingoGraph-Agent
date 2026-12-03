# Stage 1 results: measuring the agent

Run on 2026-12-03 with `qwen3:8b` on Ollama (RTX 5070 Ti laptop GPU), the English and Spanish word lists
built by `clean-word-list.ipynb`, and the code at commit `2382399` plus the scripts in this folder.

## Summary

| Area | Main number | What it means |
| --- | --- | --- |
| 1a Word lists | **38%** of English "beginner" words are unusable (letters, names, abbreviations, ...); **10%** after dropping proper nouns | The word list is the weakest part. It also causes most of the bad translations in 1c |
| 1b Translation | **98%** accepted at temperature 0.7, **100%** at temperature 0 (40 clean English words → Chinese) | On real words the translation is good. Temperature 0 is also fully repeatable |
| 1c Agent | Right tool and arguments in **60/60** runs, but only **51/60** runs finish: every missing language and "too many words" request crashes | Tool choice is reliable; error handling is missing |

The three biggest problems, in order: unusable words in the lists (1a), tool errors that stop the agent (1c),
and translations that silently return the source word, 28% of translations in real agent runs (1c).

## 1a Word lists

How: 50 random English `beginner` words (seed 1), judged with the rules in
[wordlist/RULES.md](wordlist/RULES.md). Then a filter that drops words spaCy tags as `PROPN`
(1,699 of 5,910 beginner words), and 50 new words from the filtered list (seed 2).
Script: [wordlist_eval.py](wordlist_eval.py). Labels: [wordlist/judgments.csv](wordlist/judgments.csv).

| | Unusable | Too hard (B2+) | Beginner (A1–B1) |
| --- | --- | --- | --- |
| Before the filter | 19/50 (**38%**) | 13/50 (26%) | 18/50 (36%) |
| After dropping `PROPN` | 5/50 (**10%**) | 12/50 (24%) | 33/50 (66%) |

- Before: 5 single letters (`T`, `l`, `h`), 5 common words stored with a capital (`Rock`, `Chill`),
  4 names (`Milan`, `Canada`), 2 abbreviations (`ARC`, `CAMP`), plus `o'er`, `shit` and the German `der`.
- After: 3 single letters (`i`, `t`, `j`), 1 abbreviation (`prof`) and 1 vulgar word.
- **The `PROPN` filter has a cost.** spaCy tags each word on its own, without a sentence, so it also tags some
  normal words as proper nouns. In the judged sample it dropped `sauce`, `marathon`, `nerve` and `virgin`
  (4 of the 15 words it removed), and it missed 8 of the 19 unusable words (all the single letters).
- **A simpler rule looked better on the same sample:** drop words that contain a capital letter or are one
  character long. It removed 16 of the 19 unusable words and no usable ones. I found this rule after looking
  at that sample, so it still needs a fresh sample to confirm it.
- "Too hard" stays at about 25% with either filter. Difficulty comes only from word frequency, and frequent
  words like `principal` or `syndrome` are not beginner words.

## 1b Translation

How: a fixed set of 40 English words in four groups, with the Chinese translations accepted for each
([translation/en_zh.json](translation/en_zh.json)). `translate_words` is called in batches of 10, as the agent
does, 3 runs at temperature 0.7 (the current setting) and 3 runs at 0. Script:
[translation_eval.py](translation_eval.py). Raw replies: [translation/runs.json](translation/runs.json).

| | Temperature 0.7 | Temperature 0 |
| --- | --- | --- |
| Accepted | 118/120 (98%) | 120/120 (100%) |
| Common / intermediate / ambiguous / hard | 45/45, 30/30, 14/15, 29/30 | 45/45, 30/30, 15/15, 30/30 |
| Same answer in all 3 runs | 36/40 words | 40/40 words |
| Replies that are not plain JSON | 0/12 | 0/12 |
| Source word returned as the translation | 0 | 0 |
| Time per run (40 words) | about 6 s | about 6 s |

- The two answers outside the accepted list were `bat → 棒球棒` (baseball bat) and `bunch → 一帮`
  (a bunch of people). On review both are correct, so the real accuracy is 100% in both settings.
- **This test set is too clean.** It has only real dictionary words. In the agent runs (1c), where the words
  come from the word lists, 28% of translations returned the source word. The next version of the test set
  should include words like the ones the lists actually produce.

## 1c Agent

How: 20 requests ([agent/cases.json](agent/cases.json)), each with the expected tool, arguments and
translation, run 3 times each through `main.build_graph()` unchanged (`recursion_limit` 25).
Script: [agent_eval.py](agent_eval.py). Every message and tool call: [agent/runs.json](agent/runs.json).

| Metric | Result |
| --- | --- |
| Finished without an error | 51/60 (85%) |
| Right word tool | 60/60 (100%) |
| Right arguments (language, number, difficulty) | 60/60 (100%) |
| Language name spelled exactly (`Spanish`, not `spanish`) | 54/60 (90%) |
| Right translation call (or none when none was asked for) | 57/60 (95%) |
| No repeated identical tool call | 59/60 (98%) |
| **Everything right** | **50/60 (83%)** |
| Tool calls per run | mean 1.4, max 5 |
| Time per run | mean 7.9 s, max 17.1 s |
| Words sent for translation that the word tool never returned | 1 word in 1 run |
| Translations that return the source word | 34/120 (28%) |

By request type (everything right):

| Type | Result | Notes |
| --- | --- | --- |
| Plain, difficulty, translate, other wording ("three", "a dozen", "simple") | 39/39 | |
| "Hard words" → `advanced` | 3/3 | |
| Lower-case language name | 6/6 | The model passes `spanish` to the tool. It works only because Windows paths ignore case; on Linux (Docker, Cloud Run) it would fail |
| Zero words | 2/3 | In one run the empty result made the model call the tool 5 more times, then answer with raw tool-call JSON |
| Language without a list (French, German) | 0/6 | `FileNotFoundError` stops the agent; the user gets no answer |
| More words than the list has (6000) | 0/3 | `ValueError` from `random.sample` stops the agent |

Other findings:

- **Invented word:** in one run the word tool returned `hermanda`, and the model sent `hermana` (sister) to
  `translate_words` instead. Before the prompt rule "translate only the exact words" was added, a
  trial run invented all 10 words it translated; with the rule it happened to 1 word in 60 runs, but not zero.
- **Source word returned:** most of the 34 cases are words that should not be in the list: names and
  abbreviations (`Brad`, `NATO`, `MAC`, `Inc`) and rare Spanish forms without accents (`forofos`,
  `contagias`, `psiquiatricas`). A few are fine (`tempo`, `modem`). The final answer often hides this as
  "same in English".

## What Stage 2 should fix first

1. **Tool errors** (9/60 runs crash): return a clear message for an unknown language, too many words and
   zero words, so the model can answer the user. Normalize language names (`spanish` → `Spanish`).
2. **Word lists** (38% unusable): try the "capital letter or one character" filter on a fresh sample and
   compare it with `PROPN`; keep whichever removes more unusable words for fewer good ones.
3. **Missed translations** (28% source word returned): mark them as missing instead of copying the word.
4. **Temperature 0 for translation:** same accuracy, and the answers become repeatable.
5. **Step limit:** the zero-words loop shows the need for a lower `recursion_limit` and a stop condition.
6. Add realistic, messy words to the 1b test set, so it catches what 1c found.

## Limits

- **One judge.** Claude judged the word samples and wrote the accepted translations, using general knowledge
  of English, Chinese and CEFR levels, not a CEFR word list. B1 vs B2 is a judgement call. The project
  owner should review [wordlist/judgments.csv](wordlist/judgments.csv) and [translation/en_zh.json](translation/en_zh.json).
- **Small samples.** 50 words give a rate of 38% a 95% interval of roughly ±13 points; 20 agent cases
  cover the main request types but not every wording.
- **One language pair** for translation (English → Chinese) in 1b, and only English and Spanish lists exist.
- **One machine.** Times are from a local GPU and will differ elsewhere.
- **The word lists are not in git** (`data/` is ignored), so re-running needs the notebook output. The judged
  samples are saved in `eval/wordlist/`, so the 1a numbers can be re-scored without them.
