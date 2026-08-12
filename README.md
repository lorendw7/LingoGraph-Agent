# LingoGraph-Agent: AI-Powered Language Learning Agent

LingoGraph-Agent is an end-to-end autonomous agent designed to streamline the language learning process. Built with **LangGraph** and **Python**, the agent utilizes a **ReAct** (Reasoning and Acting) architecture to assist users in sourcing vocabulary, translating complex phrases, and automating the creation of Anki flashcards.

> 📚 This is a learning project built by following the free JetBrains course
> [AI Agent Course – Build a Language-Learning Agent with OpenAI, LangGraph, Ollama & MCP](https://www.youtube.com/watch?v=j4sNAwrx3kc)
> by Jodie Burchell ([t-redactyl](https://github.com/t-redactyl)).

## 🚀 Overview

This project explores the intersection of Agentic workflows and language acquisition. By leveraging the **Model Context Protocol (MCP)**, the agent connects to external tools and balances the strengths of both proprietary models (OpenAI) and local LLMs (Ollama).

## 🛠️ Tech Stack

* **Orchestration:** [LangGraph](https://github.com/langchain-ai/langgraph)
* **Inference:** OpenAI & Ollama (local models)
* **Tooling:** Model Context Protocol (MCP)
* **Language:** Python 3.10+
* **Output:** Anki-compatible flashcard generation

## 🧠 Key Features

* **ReAct Agent Architecture:** Implements a "think-act-observe" loop for complex task solving.
* **Hybrid LLM Strategy:** Seamlessly switches between high-performance cloud models and cost-effective local models.
* **Automated Flashcards:** Automatically formats and exports vocabulary data into Anki decks for long-term retention.
* **External Tool Integration:** Uses MCP to source real-world data and context for more accurate translations.

## 📂 Project Structure

```
LingoGraph-Agent/
├── clean-word-list.ipynb   # Notebook for cleaning and analyzing raw vocabulary lists
├── raw-word-lists/         # Raw per-language word lists (not tracked in git, see below)
└── README.md
```

### Vocabulary Data

The `raw-word-lists/` directory contains word lists for 100+ languages sourced from
[eymenefealtun/all-words-in-all-languages](https://github.com/eymenefealtun/all-words-in-all-languages).
Because of its size (~350 MB), it is excluded from version control — clone that repository (or download the
languages you need) and place the folders under `raw-word-lists/` to reproduce the setup.

## 📈 Learning Objectives

1. Designing multi-step AI agent workflows.
2. Implementing state management within LangGraph.
3. Managing tool-calling and external API integrations via MCP.
4. Optimizing prompt engineering for language-specific nuances.

## 🙏 Acknowledgments

* [Language Learning Agent](https://github.com/t-redactyl/language-learning-agent) — the original course repository by Jodie Burchell (t-redactyl).
* [all-words-in-all-languages](https://github.com/eymenefealtun/all-words-in-all-languages) — vocabulary data source.

## 📄 License

This project is licensed under the [MIT License](LICENSE).
