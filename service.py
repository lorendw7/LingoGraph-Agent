"""HTTP service for the agent.

    uvicorn service:app --port 8080
    curl -X POST localhost:8080/words -H "Content-Type: application/json" \
         -d '{"request": "Get 5 easy Spanish words and translate them to English."}'

The graph is built once at start-up and shared by all requests. The response gives the agent's answer
plus the structured result of the tools, so a client does not have to parse the answer text.
"""
import json
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.errors import GraphRecursionError
from pydantic import BaseModel, Field

import main
from agent import models
from agent.tool import available_languages

WORD_TOOLS = {"get_n_random_words", "get_n_random_words_by_difficulty_level"}
# uvicorn sets this logger up, so its lines reach the console and the Cloud Run logs.
log = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.graph = await main.build_graph()
    yield


app = FastAPI(title="LingoGraph Agent", version="0.3.0", lifespan=lifespan)


class WordsRequest(BaseModel):
    request: str = Field(min_length=1, max_length=500,
                         examples=["Get 5 easy Spanish words and translate them to English."])


class Translation(BaseModel):
    source: str
    target: str | None


class ToolCall(BaseModel):
    name: str
    args: dict
    error: str | None = None


class WordsResponse(BaseModel):
    answer: str = Field(description="The agent's final message to the user")
    words: list[str] = Field(description="Words the word tool returned")
    translations: list[Translation] = Field(description="Empty when no translation was asked for")
    missing: list[str] = Field(description="Words the model could not translate")
    tool_calls: list[ToolCall]
    steps: int = Field(description="Model turns plus tool calls")
    seconds: float
    model: str


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "model": models.describe(), "languages": available_languages()}


@app.post("/words", response_model=WordsResponse)
async def words(body: WordsRequest) -> WordsResponse:
    start = time.time()
    try:
        state = await app.state.graph.ainvoke({"messages": [HumanMessage(content=body.request)]})
    except GraphRecursionError:
        raise HTTPException(422, f"The agent took more than {main.RECURSION_LIMIT} steps without finishing.")
    except Exception as exc:  # the model API failed (rate limit after retries, overload, bad key)
        # The client gets only the type; the log keeps the provider's message, e.g. "high demand".
        log.exception("Model call failed for %s", models.describe())
        raise HTTPException(503, f"The model is not available: {type(exc).__name__}") from exc
    return summarize(state["messages"], time.time() - start)


def summarize(messages: list, seconds: float) -> WordsResponse:
    """Turn the graph's message list into the response: answer, tool results, steps."""
    outputs = {m.tool_call_id: m for m in messages if isinstance(m, ToolMessage)}
    calls, words, translations, missing = [], [], [], []
    model_turns = 0

    for message in messages:
        if not isinstance(message, AIMessage):
            continue
        model_turns += 1
        for call in message.tool_calls:
            output = outputs.get(call["id"])
            content = output.content if output else ""
            error = content if content.startswith("Error:") else None
            calls.append(ToolCall(name=call["name"], args=call["args"], error=error))
            if error or not content:
                continue
            if call["name"] in WORD_TOOLS:
                words = json.loads(content)
            elif call["name"] == "translate_words":
                result = json.loads(content)
                translations = [Translation(**t) for t in result["translations"]]
                missing = result["missing"]

    last = messages[-1]
    answer = last.text if isinstance(last, AIMessage) else ""  # .text: Gemini replies are lists of blocks
    return WordsResponse(
        answer=answer,
        words=words,
        translations=translations,
        missing=missing,
        tool_calls=calls,
        steps=model_turns + len(calls),
        seconds=round(seconds, 2),
        model=models.describe(),
    )
