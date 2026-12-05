# Evaluation results

- [Stage 4: less thinking for translation](#stage-4-less-thinking-for-translation) (2026-12-03)
- [Stage 3: local model vs Gemini](#stage-3-local-model-vs-gemini) (2026-12-03)
- [Stage 2: after the fixes](#stage-2-after-the-fixes) (2026-12-03)
- [Stage 1: measuring the agent](#stage-1-measuring-the-agent) (2026-12-03)

## Stage 4: less thinking for translation

Stage 3 found that thinking was most of Gemini 3's cost when translating: 2,717 output tokens for 40
words, of which about 500 are the visible JSON. `translate_words` calls the model with `reasoning=False`;
for Gemini 3 and later this now means thinking level `minimal` (Flash-Lite) or `low` (other models).

Measured on 2026-12-03 and 2026-12-05 with the translation test set (40 words × 3 runs, temperature 0
for 2.5; Gemini 3 keeps its default temperature):

| Model name sent | Thinking | Accepted | Output tokens per 40 words | Time per 40 words |
| --- | --- | --- | --- | --- |
| `gemini-2.5-flash` | default | 120/120 | 512 | 26.1 s (11.0 s rate-limit waits) |
| `gemini-2.5-flash` | `thinking_budget=0` | 120/120 | 548 | 29.7 s (9.0 s rate-limit waits) |
| `gemini-3.8-flash` (Stage 3) | default | 120/120 | 2,717 | 31.2 s |
| `gemini-3.8-flash` | `minimal` | rejected: 400 "Thinking level MINIMAL is not supported for this model" | | |
| `gemini-3.8-flash` | `low` | 120/120 | 512 | 133.4 s (2.7 s rate-limit waits) |

- **No difference on `gemini-2.5-flash`, and the reason is that it is not 2.5 any more.** The client
  warned: "'gemini-2.5-flash' is served by 'gemini-3.5-flash-lite', which does not accept
  thinking_budget=0", and that it ignores the temperature too. That model already thinks minimally, so
  its output tokens are just the JSON. The code therefore sets thinking only for Gemini 3 names, and
  the service now uses the real name, `gemini-3.5-flash-lite`.
- **`gemini-3.8-flash` does not accept `minimal`.** The first attempt (2026-12-04) failed on its first
  request with a 400, so the code used before this fix would have broken every translation on that
  model. Now only Flash-Lite names get `minimal`; every other Gemini 3 model gets `low`
  (agent/models.py, with a unit test).
- **With `low`, thinking almost disappears and accuracy holds.** Output tokens fell from 2,717 to 512
  per 40 words (−81%), which is about the size of the JSON answer itself. All 120 translations were
  still accepted, and 37/40 words got the same answer in all 3 runs (36/40 with the default).
- **The time did not improve; it got worse, and this run cannot say why.** The three runs took 131 s,
  197 s and 72 s, against 31.2 s per run on 2026-12-03, and a single test request just before answered
  at once. Fewer output tokens cannot make a call slower, so the likely cause is the free tier being
  slow or busy that day (the client retries "high demand" errors quietly), but the eval does not record
  retries. A fair time comparison needs both settings run back to back on the same day.
- Raw runs: `translation/runs_gemini-3.8-flash_low.json`, `translation/runs_gemini-2.5-flash_*.json`.

## Stage 3: local model vs Gemini

The same evaluation (1b translation, 1c agent) on the local model and on the hosted one:

- **Local:** `qwen3:8b` on Ollama (RTX 5070 Ti laptop GPU), temperature 0, translation without thinking.
- **Hosted:** `gemini-3.8-flash` through `langchain-google-genai`, free tier, the model's default temperature
  (Google advises against lowering it for Gemini 3), `MODEL_RPM=10`. Gemini 3 always thinks; its thinking
  tokens are counted as output tokens.

Both ran on the same evening, at the same time. Raw runs: `agent/runs.json` and `agent/runs_gemini.json`,
`translation/runs.json` and `translation/runs_gemini.json`. The Stage 2 runs are kept as `*/runs_stage2.json`.

| Metric | qwen3:8b (local) | gemini-3.8-flash (hosted) |
| --- | --- | --- |
| **1c** Everything right | 60/60 | 60/60 |
| **1c** Tool calls per run, mean / max | 1.3 / 2 | 1.4 / 2 |
| **1c** Source word returned as the translation | 10/120 (8%) | 2/120 (2%) |
| **1c** Translations marked missing | 10/120 (8%) | 3/120 (2%) |
| **1c** Time per request, mean / median / max | **7.4 / 5.7 / 17.6 s** | 20.5 / 14.2 / 113.4 s |
| **1c** … without the rate-limit waits | same (no limiter) | 14.7 / 10.5 / 104.7 s |
| **1c** Tokens per request, input / output | 2,381 / 531 | 2,475 / 740 |
| **1b** Accepted translations (40 words × 3) | 120/120 (temperature 0) | 120/120 |
| **1b** Same answer in all 3 runs | 40/40 | 36/40 |
| **1b** Time per 40 words | 6.7 s | 31.2 s (2.0 s of it rate-limit waits) |
| **1b** Output tokens per 40 words | 524 | 2,717 (mostly thinking) |
| Cost per agent request | no API fee (own GPU and power) | $0 on the free tier; paid: about **$0.009** |

The paid price is the standard Gemini API price from 2027-01-01, $1.50 per million input tokens and $7.50
per million output tokens (until 2026-12-31 it is half that, so about $0.005 per request):
2,475 × $1.50/M + 740 × $7.50/M ≈ $0.0037 + $0.0056 ≈ $0.009, or about $9 per 1,000 requests.

What this shows:

- **Accuracy is not what decides between them.** Both get every agent case right and every test-set
  translation accepted. The four words where Gemini's answer changed between runs got synonyms each time
  (`happy` 快乐/开心, `red` 红/红色, `brutal` 残忍的/残酷的, `bunch` 串/束).
- Inside the agent, Gemini returned the source word or `null` less often (2% vs 8%). These are random
  words, different in every run, so this is a hint rather than a measured difference.
- **The local model is about twice as fast** (median 5.7 s vs 10.5 s without the rate-limit waits). Gemini
  pays for the network round trips and for thinking. Its slowest request (113 s) spent 4,576 output tokens
  translating five "tricky" Spanish words.
- **Thinking is most of Gemini's cost.** Output tokens cost five times as much as input tokens, and
  translating 40 words produced 2,717 output tokens for about 500 tokens of visible JSON. Translation is a
  simple task, so a lower thinking level for `translate_words` is the obvious next experiment.
- The rate limit (10 requests per minute) adds about 6 s per request: fine for one user, not for many.
- On the free tier Google may use prompts and answers to improve its products (see the Gemini API terms).
  The word lists are public data, so this is acceptable here.

Conclusion: keep Ollama for development and the evaluation (faster, free, same accuracy) and use Gemini
where there is no GPU, such as Cloud Run.

The deployed service runs `gemini-3.5-flash-lite`, which this comparison did not measure: on deploy day
the free tier answered "high demand" for `gemini-3.8-flash` (see [docs/DEPLOY.md](../docs/DEPLOY.md) and
Stage 4 below).

## Stage 2: after the fixes

What changed (see `git log`): tool errors go back to the model as a message; language and level names are
matched in any case; a bad number of words gets a clear reason; a missed translation is `null` and listed in
`missing` instead of being the source word; translation and the agent use temperature 0; the graph stops
after 12 steps (`RECURSION_LIMIT`); the system prompt tells the model to explain errors and not retry them;
the word lists drop single characters and (except in German) words with a capital letter; 28 pytest unit tests
(`python -m pytest`, no model needed).

The Stage 1 runs were re-scored with the same scorer for this comparison (raw runs:
`agent/runs_stage1.json`, `translation/runs_stage1.json`). One scoring change: for a request whose word
tool must fail (no list, too many words), the right outcome is now "the agent answers and does not call
`translate_words`".

| Metric | Stage 1 | Stage 2 |
| --- | --- | --- |
| **1a** Unusable English beginner words | 38% (50 words); 24% on a fresh 100 | **6%** of the words the new filter keeps (fresh 100) |
| **1a** Usable words removed by the filter | – | **0** of 76 (the `PROPN` filter removed 8) |
| **1b** Accepted translations, temperature 0 / 0.7 | 100% / 98% | 100% / 100% |
| **1b** Real words wrongly marked missing | – | 0/240 |
| **1c** Runs that finish with an answer | 51/60 (85%) | **60/60 (100%)** |
| **1c** Everything right | 50/60 (83%) | **60/60 (100%)** |
| **1c** Language name passed exactly (`Spanish`) | 54/60 | 60/60 (and the tool now accepts any case) |
| **1c** Repeated identical tool calls | 1 run (5 calls) | 0 |
| **1c** Invented words sent for translation | 1 | 0 |
| **1c** Source word returned as the translation | 34/120 (28%) | **17/120 (14%)** |
| **1c** Translations marked missing (and said so to the user) | 0 | 7/120 (6%) |
| **1c** Tool calls per run, mean / max | 1.4 / 5 | 1.3 / 2 |
| **1c** Time per run, mean / max | 7.9 s / 17.1 s | 7.5 s / 14.3 s |

### 2a Word list filter

The two candidate filters were compared on a fresh sample of 100 English beginner words (seed 3, none of
them seen before), judged with the same [rules](wordlist/RULES.md). Script: `python eval/wordlist_eval.py compare`.

| Filter | Unusable removed | `ok` words lost | `too_hard` words lost | Unusable among kept words |
| --- | --- | --- | --- | --- |
| None | 0/24 | 0 | 0 | 24/100 (24%) |
| Drop `PROPN` (spaCy) | 20/24 | 3 (`sang`, `nail`, `hurt`) | 5 | 4/72 (6%) |
| **Drop a capital letter or one character** | 19/24 | **0** | **0** | 5/81 (6%) |
| Both | 21/24 | 3 | 5 | 3/71 (4%) |

- Both filters leave about 6% unusable words, but the capital-letter rule loses no usable words, so it was
  added to the notebook (`is_learnable`, applied in `clean_up_and_export`). German skips the capital rule,
  because every German noun starts with a capital.
- What it still misses: names written in lower case (`montana`, `leo`, `albert`, `african`) and dialect
  forms (`t'other`).
- The filter was applied to the existing `data/` lists with the notebook's own function, which gives the same
  result as re-running the notebook because the filter only looks at the final word. English went from
  111,867 to 73,803 words (beginner 5,910 → 4,656). **Spanish lost 1 word**: its raw list is almost all lower
  case, so its problems (verb forms, missing accents such as `psiquiatricas`) need a different fix.
- The two Stage 1 samples (38% vs this 24% unusable before filtering) differ by more than one would like;
  with 50 and 100 words both are within the sampling error. Pooled, about 29% of unfiltered beginner words
  were unusable.

### 2b Translation

Same 40 words, same runs (`translation/runs.json`). Accuracy is 100% at both temperatures; at temperature 0
all 40 words get the same answer in all 3 runs (38/40 at 0.7). The new "use null if you do not know the
word" instruction did not make the model drop any of these real words. The test set is still all clean
dictionary words, so it says nothing about how the tool handles the messy words in 1c.

### 2c Agent

Same 20 requests, 3 runs each (`agent/runs.json`):

- Every error case now ends with an answer, for example: "The system doesn't have a word list for French.
  Available languages are English and Spanish." and "The system can only provide up to 4,656 beginner-level
  English words." For "0 words" the model answers from the tool description without calling a tool.
- Missed translations reach the user, for example `zaza → ❌ Could not translate`.
- The 17 remaining "source word" translations are mostly correct: `tennis`, `intelligent`, `staff` and `finale`
  are the same in French, and `basilica`, `aerobic` and `distal` are close loanwords. A few are still wrong:
  `tronaba` ("it thundered") and `fullero` ("cheat") were left untranslated.
- Temperature 0 makes runs repeatable but does not remove the randomness of the word tool itself.

### What is still open

- Spanish word list quality (verb forms, missing accents) is not measured and not fixed.
- Lower-case names in the English list (`montana`, `leo`).
- "Too hard" beginner words stay at about a quarter of the list: difficulty comes only from frequency.
- The 1b test set has no messy words; a "should be missing" group would test the `null` rule directly.
- The word-list labels are still judged only by Claude; the samples are small. (The 40 accepted
  translations were reviewed by the project owner on 2026-12-05; see Limits under Stage 1.)

## Stage 1: measuring the agent

Run on 2026-12-03 with `qwen3:8b` on Ollama (RTX 5070 Ti laptop GPU), the English and Spanish word lists
built by `clean-word-list.ipynb`, and the code at commit `2382399` plus the scripts in this folder.

### Summary

| Area | Main number | What it means |
| --- | --- | --- |
| 1a Word lists | **38%** of English "beginner" words are unusable (letters, names, abbreviations, ...); **10%** after dropping proper nouns | The word list is the weakest part. It also causes most of the bad translations in 1c |
| 1b Translation | **98%** accepted at temperature 0.7, **100%** at temperature 0 (40 clean English words → Chinese) | On real words the translation is good. Temperature 0 is also fully repeatable |
| 1c Agent | Right tool and arguments in **60/60** runs, but only **51/60** runs finish: every missing language and "too many words" request crashes | Tool choice is reliable; error handling is missing |

The three biggest problems, in order: unusable words in the lists (1a), tool errors that stop the agent (1c),
and translations that silently return the source word, 28% of translations in real agent runs (1c).

### 1a Word lists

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

### 1b Translation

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

### 1c Agent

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

### What Stage 2 should fix first (written after Stage 1)

1. **Tool errors** (9/60 runs crash): return a clear message for an unknown language, too many words and
   zero words, so the model can answer the user. Normalize language names (`spanish` → `Spanish`).
2. **Word lists** (38% unusable): try the "capital letter or one character" filter on a fresh sample and
   compare it with `PROPN`; keep whichever removes more unusable words for fewer good ones.
3. **Missed translations** (28% source word returned): mark them as missing instead of copying the word.
4. **Temperature 0 for translation:** same accuracy, and the answers become repeatable.
5. **Step limit:** the zero-words loop shows the need for a lower `recursion_limit` and a stop condition.
6. Add realistic, messy words to the 1b test set, so it catches what 1c found.

### Limits

- **One judge.** Claude judged the word samples and wrote the accepted translations, using general knowledge
  of English, Chinese and CEFR levels, not a CEFR word list. B1 vs B2 is a judgement call. The project
  owner should review [wordlist/judgments.csv](wordlist/judgments.csv) and [translation/en_zh.json](translation/en_zh.json).
  **Update (2026-12-05):** the project owner reviewed all 40 words in `translation/en_zh.json` and
  agreed with every accepted translation. The word-list labels in `wordlist/judgments.csv` have not
  been reviewed by a person yet.
- **Small samples.** 50 words give a rate of 38% a 95% interval of roughly ±13 points; 20 agent cases
  cover the main request types but not every wording.
- **One language pair** for translation (English → Chinese) in 1b, and only English and Spanish lists exist.
- **One machine.** Times are from a local GPU and will differ elsewhere.
- **The word lists are not in git** (`data/` is ignored), so re-running needs the notebook output. The judged
  samples are saved in `eval/wordlist/`, so the 1a numbers can be re-scored without them.
