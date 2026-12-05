# Roadmap

**Finished (2026-12-05).** Stages 0–4 are done. The items marked "still open" below are known limitations, not planned work.

The course part is done. From here, the work is my own: measure how well the agent works, fix what
the numbers show, and run it as a small service. Each stage ends with a measurement, so I can tell
whether a change made things better or worse.

## Stage 0: Make the README honest — done

- The README now says this follows a course, what came from the course, and what works today.
- First full run (2026-12-03): the example request finished end to end with `qwen3:8b` in about
  20 seconds, without the Anki tools.

## Stage 1: Measure — done (2026-12-03)

Results: [eval/RESULTS.md](eval/RESULTS.md). In short: 38% of English beginner words are unusable (10% after
dropping proper nouns); translation of real words is 98–100% correct; the agent picks the right tool and
arguments in 60/60 runs but crashes in 9/60 (missing language, too many words); 28% of translations in agent
runs return the source word. The judging was done by Claude. I reviewed the 40 accepted translations on 2026-12-05 and agreed
with all of them; the word-list labels still need my own review.

I use English to Chinese for translation checks, because I can judge both languages myself.

| Step | What I do | What I measure |
| --- | --- | --- |
| 1a Word lists | Pick 50 random English "beginner" words. Set the rules first (names, abbreviations and technical terms do not count), then judge each word by hand. Add one filter (for example, drop proper nouns with spaCy's part-of-speech tags) and check 50 new words | Share of words that are not real beginner words, before and after the filter |
| 1b Translation | A fixed set of 40 English words, with the Chinese translations I accept. Run it 3 times | Accuracy; JSON parse failures; how often the tool returns the original word as the "translation"; temperature 0.7 vs 0 |
| 1c Agent | 20 requests, each with the expected tools and arguments (language, number of words, difficulty). Include hard cases: a lower-case language name, zero words, a language that has no list, "hard words". Run each 3 times | Right tool; right arguments; number of steps; words in the translation that the word tool never returned |

Output: an `eval/` folder with the test sets, the scripts and `eval/RESULTS.md`. The results file
also lists the limits: one person judged everything, the test sets are small, and only one language
pair is checked.

## Stage 2: Make it robust, then measure again — done (2026-12-03)

Results: [eval/RESULTS.md](eval/RESULTS.md#stage-2-after-the-fixes). The agent now finishes with a right answer in
60/60 runs (50/60 before); translations that silently return the source word fell from 28% to 14%, and missed
ones are reported; unusable English beginner words fell to about 6% with a new filter that removes no usable
words; 28 unit tests. Still open: Spanish word list quality, lower-case names, "too hard" beginner words.

1. Tool errors go back to the model as a message instead of stopping the agent. Language names are
   normalized (`spanish` → `Spanish`), and a bad number of words gets a clear reason.
2. A missed translation is marked as missing, not filled with the original word.
3. Set a step limit (`recursion_limit`) and use temperature 0 for tool calls.
4. Unit tests for the three tools with pytest. The translation tool uses a fake model, so the tests
   do not call a real model.
5. Run the Stage 1 evaluation again and compare.

## Stage 3: Run it as a service in the cloud — done (2026-12-03)

An 8B model needs a GPU in the cloud, which is too expensive for this project. So the cloud version
uses a hosted model API, and the local version keeps Ollama.

Done (2026-12-03). `agent/models.py` switches between Ollama and
Google Gemini (free tier, through `langchain-google-genai`); `service.py` serves `POST /words`; the Docker
image works with Ollama on the host and with Gemini. Step 6: both models get 60/60 agent runs right;
Gemini is about twice as slow and would cost about $0.009 per request on the paid tier
([eval/RESULTS.md](eval/RESULTS.md#stage-3-local-model-vs-gemini)). Step 4: the service runs on Cloud Run
in Tokyo, private (only the owner can call it), with the key in Secret Manager, 0 minimum instances and
a budget alert ([docs/DEPLOY.md](docs/DEPLOY.md)). It uses `gemini-3.5-flash-lite`: on deploy day
`gemini-3.8-flash` answered "high demand" on the free tier.

1. Choose the model with an environment variable: Ollama locally, a hosted API in the cloud.
2. A small FastAPI service, for example `POST /words`: a request in, words and translations out as
   JSON, with the number of steps and the time taken.
3. A Dockerfile that includes the cleaned word lists. Run it in Docker locally first; Linux paths are
   case-sensitive, so this checks the language-name fix.
4. Deploy to Google Cloud Run. The API key lives in Secret Manager, minimum instances is 0, and a
   budget alert is set before the first deploy.
5. Anki stays local only (it needs the Anki desktop app). The cloud service returns JSON.
6. Run the same evaluation on the local and the hosted model: accuracy, latency and cost per request.

## Stage 4: Keep improving — done (2026-12-05)

- GitHub Actions runs the unit tests on every push — done (2026-12-03). The translation evaluation
  runs on GitHub Actions when started by hand — done (2026-12-04); it needs the Gemini key as the
  repository secret `MODEL_API_KEY` ([docs/DEPLOY.md](docs/DEPLOY.md#evaluation-on-github-actions)).
- Log each request: the tools called, the number of steps, the time and the tokens used — done
  (2026-12-03): one JSON line per request, structured in Cloud Logging ([docs/DEPLOY.md](docs/DEPLOY.md#request-logs)).
- Every wrong translation I find becomes a new test case — the tool is done (2026-12-03):
  `python eval/add_word.py WORD ANSWER...` adds it to the group `reported`.
- Use a lower thinking level for `translate_words` on Gemini — done (2026-12-05): Gemini 3 gets
  thinking level "minimal" (Flash-Lite) or "low" (others, because `gemini-3.8-flash` rejects "minimal").
  On `gemini-3.8-flash` output tokens fell by 81% with all translations still accepted; on the deployed
  `gemini-3.5-flash-lite` it changes nothing (it already thinks minimally). Still open: a fair time
  comparison, run back to back ([eval/RESULTS.md](eval/RESULTS.md#stage-4-less-thinking-for-translation)).
- A small React page for the service — done (2026-12-04): [web/](web/), served by the service at `/`,
  also on Cloud Run (through `gcloud run services proxy`).
