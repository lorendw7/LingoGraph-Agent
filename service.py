"""HTTP service for the agent.

    uvicorn service:app --port 8080
    curl -X POST localhost:8080/words -H "Content-Type: application/json" \
         -d '{"request": "Get 5 easy Spanish words and translate them to English."}'

The graph is built once at start-up and shared by all requests. The response gives the agent's answer
plus the structured result of the tools, so a client does not have to parse the answer text.

GET / serves the web page from web/dist when it has been built (cd web && npm run build).

Every POST /words also writes one JSON line to stdout (see log_request). Cloud Run stores it as a
structured log entry, so requests can be filtered and counted in Logs Explorer.
"""
import json
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from langchain_core.callbacks import UsageMetadataCallbackHandler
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
    # Counts the tokens of every model call in this request, including the one inside translate_words,
    # which is not in the graph's messages. Callbacks reach nested calls through LangChain's context.
    usage = UsageMetadataCallbackHandler()
    try:
        state = await app.state.graph.ainvoke({"messages": [HumanMessage(content=body.request)]},
                                              config={"callbacks": [usage]})
    except GraphRecursionError:
        log_request(body.request, 422, start, usage, error="GraphRecursionError")
        raise HTTPException(422, f"The agent took more than {main.RECURSION_LIMIT} steps without finishing.")
    except Exception as exc:  # the model API failed (rate limit after retries, overload, bad key)
        # The client gets only the type; the log keeps the provider's message, e.g. "high demand".
        log.exception("Model call failed for %s", models.describe())
        log_request(body.request, 503, start, usage, error=type(exc).__name__)
        raise HTTPException(503, f"The model is not available: {type(exc).__name__}") from exc
    response = summarize(state["messages"], time.time() - start)
    log_request(body.request, 200, start, usage, response=response)
    return response


def log_request(request: str, status: int, start: float, usage: UsageMetadataCallbackHandler,
                response: WordsResponse | None = None, error: str | None = None) -> dict:
    """Write one JSON line about a /words request to stdout and return it.

    Cloud Run turns a JSON line into a structured entry: "severity" sets the log level and "message"
    is the summary shown in the list; the other fields can be used in filters, e.g.
    jsonPayload.status=503 or jsonPayload.tokens.output>2000.
    """
    seconds = round(time.time() - start, 2)
    totals = usage.usage_metadata.values()
    record = {
        "severity": "INFO" if status == 200 else "WARNING" if status == 422 else "ERROR",
        "message": f"POST /words {status} in {seconds}s",
        "request": request[:200],
        "model": models.describe(),
        "status": status,
        "seconds": seconds,
        "tokens": {"input": sum(u.get("input_tokens", 0) for u in totals),
                   "output": sum(u.get("output_tokens", 0) for u in totals)},
    }
    if response is not None:
        record["message"] += f", {response.steps} steps"
        record.update(
            steps=response.steps,
            tools=[call.name for call in response.tool_calls],
            tool_errors=sum(call.error is not None for call in response.tool_calls),
            words=len(response.words),
            missing=len(response.missing),
        )
    if error is not None:
        record["error"] = error
    print(json.dumps(record, ensure_ascii=False), flush=True)
    return record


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


WEB_DIST = Path(__file__).parent / "web" / "dist"


def mount_web(target: FastAPI, directory: Path) -> bool:
    """Serve the built web page at "/". Call it after the API routes are defined: a mount at "/"
    catches every path, so it has to come last. Without a build only the API is served."""
    if not (directory / "index.html").is_file():
        return False
    target.mount("/", StaticFiles(directory=directory, html=True), name="web")
    return True


mount_web(app, WEB_DIST)
