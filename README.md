# LingoGraph Agent

[![tests](https://github.com/lorendw7/LingoGraph-Agent/actions/workflows/tests.yml/badge.svg)](https://github.com/lorendw7/LingoGraph-Agent/actions/workflows/tests.yml)

A small language-learning agent. I built it by following the free JetBrains course
[AI Agent Course – Build a Language-Learning Agent with OpenAI, LangGraph, Ollama & MCP](https://www.youtube.com/watch?v=j4sNAwrx3kc)
by Jodie Burchell ([t-redactyl](https://github.com/t-redactyl)).

The agent design, the tools and the word-list notebook come from the course and its repository,
[t-redactyl/language-learning-agent](https://github.com/t-redactyl/language-learning-agent).
My own work on top of it: an evaluation with measured before/after results, error handling and unit
tests, a word list filter, a model switch (local Ollama or a hosted API), an HTTP service and a Docker image.

It is still in progress.

## What it does

You give the agent a request in plain English, for example
"Get 10 easy words in Spanish and translate them to English."
A model decides which tool to call next, in a LangGraph loop (the ReAct pattern). It runs from the
command line (`main.py`) or as an HTTP service (`service.py`, `POST /words`).

| Tool | What it does |
| --- | --- |
| `get_n_random_words` | Picks random words from a cleaned word list |
| `get_n_random_words_by_difficulty_level` | The same, but only beginner, intermediate or advanced words |
| `translate_words` | Asks the model to translate the words and return JSON |
| `create-deck`, `create-card` (optional) | Anki tools from the clanki MCP server. They are loaded only when `CLANKI_JS` is set |

## Status

- **Works:** `python main.py` runs the example request end to end with `qwen3:8b` on Ollama, without the Anki tools, in about 10 seconds on my machine.
- **Measured:** in 20 test requests × 3 runs the agent picks the right tool and arguments and finishes with an answer every time, including unknown languages and impossible numbers of words. See [eval/RESULTS.md](eval/RESULTS.md).
- **Tested:** 67 unit tests for the tools, the model switch, the service and the eval helper (`python -m pytest`). GitHub
  Actions runs them on every push ([.github/workflows/tests.yml](.github/workflows/tests.yml)).
- **Service:** `service.py` answers `POST /words` with the words, translations, tool calls, steps and time.
  It runs in Docker (checked on Linux) with Ollama on the host. See [docs/DEPLOY.md](docs/DEPLOY.md).
- **Hosted model:** set `MODEL_PROVIDER=gemini` to use the Google Gemini free tier instead of Ollama.
  Measured: `gemini-3.8-flash` is as accurate as `qwen3:8b` (60/60 agent runs right for both) but about
  twice as slow, and would cost about $0.009 per request on the paid tier. See [eval/RESULTS.md](eval/RESULTS.md).
- **Deployed:** a private Cloud Run service in Tokyo that only the owner's Google account can call. It
  runs `gemini-3.5-flash-lite`, because `gemini-3.8-flash` was overloaded on the free tier on deploy day
  (the API also serves the name `gemini-2.5-flash` with it). Each request writes one structured log line (tools, steps, time, tokens) that can be filtered in
  Cloud Logging. See [docs/DEPLOY.md](docs/DEPLOY.md).
- **Not tested yet:** the Anki tools through MCP.
- Only the English and Spanish word lists are built.

## Known limitations

- About 6% of English beginner words are still unusable (mostly names written in lower case, such as `montana`). The Spanish list has verb forms and words without accents (`psiquiatricas`); it is not measured yet.
- Difficulty comes only from word frequency, so about a quarter of "beginner" words are really harder (`principal`, `syndrome`).
- 8–14% of translations in agent runs with `qwen3:8b` are the source word. Most are correct (`tennis` in French), a few are missed translations.
- All evaluation judging was done by one reviewer, on small samples.

Next step: Stage 4 (tests in CI, request logs, a lower thinking level for Gemini). See [ROADMAP.md](ROADMAP.md).

## Tech stack

* **Orchestration:** [LangGraph](https://github.com/langchain-ai/langgraph)
* **Model:** Ollama (local, `qwen3:8b`), Google Gemini (`langchain-google-genai`) or any OpenAI-compatible API
* **Service:** FastAPI, Docker
* **Tools:** LangChain tools, plus Model Context Protocol (MCP) for the optional Anki tools
* **Language:** Python 3.10+

## Project structure

```
LingoGraph-Agent/
├── agent/
│   ├── models.py           # Picks the chat model from environment variables (Ollama, Gemini, ...)
│   └── tool.py             # LangChain tools: random words (optionally by difficulty) and translation
├── main.py                 # The LangGraph agent; also runs one example request from the command line
├── service.py              # FastAPI service: POST /words, GET /health
├── Dockerfile              # Image for the service, with the cleaned word lists
├── requirements-service.txt
├── .env.example            # Every setting, with comments
├── docs/DEPLOY.md          # Running the service locally, in Docker and on Cloud Run
├── tests/                  # pytest unit tests (no model needed)
├── .github/workflows/      # GitHub Actions: the unit tests on every push
├── eval/                   # Evaluation scripts, test sets and RESULTS.md
├── clean-word-list.ipynb   # Notebook that builds the cleaned word lists
├── raw-word-lists/         # Raw per-language word lists (not tracked in git, see below)
├── data/                   # Cleaned per-language output generated by the notebook (not tracked)
├── ROADMAP.md              # What I plan to build next
├── LICENSE
└── README.md
```

### Vocabulary Data

The `raw-word-lists/` directory contains word lists for 100+ languages sourced from
[eymenefealtun/all-words-in-all-languages](https://github.com/eymenefealtun/all-words-in-all-languages).
Because of its size (~350 MB), it is excluded from version control — clone that repository (or download the
languages you need) and place the folders under `raw-word-lists/` to reproduce the setup.

## Getting started

### 1. Install dependencies

```bash
pip install pandas spacy spacy-transformers wordfreq langchain langchain-core langchain-ollama langchain-openai langchain-google-genai langchain-mcp-adapters langgraph python-dotenv pytest fastapi uvicorn
```

The service alone needs much less: `pip install -r requirements-service.txt`.

`langchain-ollama` 1.x needs `langchain-core` 1.x. If importing it fails with
`cannot import name 'content' from 'langchain_core.messages'`, upgrade the core package:
`pip install -U langchain-core`.

For MCP, use `langchain-mcp-adapters` (`MultiServerMCPClient`). The older `langchain-mcp` package
requires `langchain-core` 0.3 and conflicts with the versions above, so uninstall it if present.

### 2. Download the spaCy models

Each language uses the model listed in `spacy_models` in the notebook. Download only the ones you need, for example:

```bash
python -m spacy download en_core_web_trf
python -m spacy download es_dep_news_trf
```

### 3. Build the cleaned word lists

Run `clean-word-list.ipynb` from top to bottom. For each language in `languages` (English and Spanish by default) it:

1. loads `raw-word-lists/<Language>/<Language>.txt` and strips whitespace and punctuation,
2. lemmatises each word with spaCy,
3. looks up the lemma's [Zipf frequency](https://github.com/rspeer/wordfreq) and drops words with frequency 0,
4. keeps one row per lemma and labels it `beginner` (Zipf > 4), `intermediate` (2–4) or `advanced` (≤ 2),
5. writes `data/<Language>/word-list-cleaned.json`.

The transformer models are slow on the full lists (hundreds of thousands of words), so expect a long run.

### 4. Choose the model

By default both the agent and `translate_words` use `qwen3:8b` on Ollama, which supports tool calling:

```bash
ollama pull qwen3:8b
```

To use Google Gemini (free tier) instead, copy [.env.example](.env.example) to `.env` and set
`MODEL_PROVIDER=gemini`, `MODEL_API_KEY` and `MODEL_NAME`. `python -m agent.models` lists the model ids
your key can use.

### 5. Run the agent

```bash
python main.py
```

Optional settings (environment variables or a `.env` file; all of them are in [.env.example](.env.example)):

* `MODEL_PROVIDER`, `MODEL_NAME`, `MODEL_API_KEY`, `MODEL_BASE_URL`, `MODEL_RPM` — the model (see step 4).
  `AGENT_MODEL` still works as the old name of `MODEL_NAME`.
* `CLANKI_JS` — path to a built clanki (Anki) MCP server (`build/index.js`).
  When it is unset, the agent runs without the Anki tools (`create-deck`, `create-card`).
* `RECURSION_LIMIT` — the most graph steps per request (default `12`; a word + translate request takes 5).
  Raise it for long Anki workflows.

### 6. Run the HTTP service

```bash
uvicorn service:app --port 8080      # then open http://localhost:8080/docs
docker build -t lingograph-agent .   # or run it in Docker
```

Details, the response format and the Cloud Run steps: [docs/DEPLOY.md](docs/DEPLOY.md).

### 7. Run the tests and the evaluation

```bash
python -m pytest                      # unit tests, no model needed
python eval/wordlist_eval.py compare  # word list filters on the judged sample
python eval/translation_eval.py       # the English -> Chinese test set (40 words to start with)
python eval/agent_eval.py             # 20 requests x 3 runs (about 10 minutes on Ollama)
```

The evaluation uses the configured model. Results for a hosted model go to their own files, for example
`eval/agent/runs_gemini.json`. Run everything from the project root: the scripts read `data/` and `eval/`
with relative paths.

Found a wrong translation? Add the word to the test set with every translation you would accept; it goes
into the group `reported`, which the translation summary shows on its own:

```bash
python eval/add_word.py pitcher 投手 水罐   # existing word: only the new answers are added
```

## Learning objectives

1. Designing multi-step AI agent workflows.
2. Implementing state management within LangGraph.
3. Managing tool-calling and external API integrations via MCP.
4. Optimizing prompt engineering for language-specific nuances.

## Acknowledgments

* [Language Learning Agent](https://github.com/t-redactyl/language-learning-agent) — the original course repository by Jodie Burchell (t-redactyl).
* [all-words-in-all-languages](https://github.com/eymenefealtun/all-words-in-all-languages) — vocabulary data source.

## License

This project is licensed under the [MIT License](LICENSE).
