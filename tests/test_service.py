"""Tests for service.py with a fake graph: no model is called."""
import json

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, LLMResult
from langgraph.errors import GraphRecursionError

import main
import service


def ai(content="", calls=()):
    return AIMessage(content=content, tool_calls=[
        {"id": call_id, "name": name, "args": args} for call_id, name, args in calls
    ])


def tool_result(call_id, name, content):
    return ToolMessage(content=content if isinstance(content, str) else json.dumps(content, ensure_ascii=False),
                       tool_call_id=call_id, name=name)


class FakeGraph:
    """Returns fixed messages. `usage` fakes model calls: (model name, input tokens, output tokens),
    reported to the request's callbacks the way a real chat model reports them."""

    def __init__(self, messages=None, error=None, usage=()):
        self.messages, self.error, self.usage, self.requests = messages, error, usage, []

    async def ainvoke(self, state, config=None):
        self.requests.append(state["messages"][0].content)
        for model_name, tokens_in, tokens_out in self.usage:
            message = AIMessage(content="", response_metadata={"model_name": model_name}, usage_metadata={
                "input_tokens": tokens_in, "output_tokens": tokens_out, "total_tokens": tokens_in + tokens_out})
            for callback in (config or {}).get("callbacks", []):
                callback.on_llm_end(LLMResult(generations=[[ChatGeneration(message=message)]]))
        if self.error:
            raise self.error
        return {"messages": [state["messages"][0], *self.messages]}


def last_log_line(capsys) -> dict:
    """The JSON line service.log_request printed last."""
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    return json.loads(lines[-1])


@pytest.fixture
def client_with(monkeypatch):
    def make(graph):
        async def build_graph():
            return graph
        monkeypatch.setattr(main, "build_graph", build_graph)
        return TestClient(service.app)
    return make


WORDS_AND_TRANSLATION = [
    ai(calls=[("1", "get_n_random_words_by_difficulty_level",
               {"language": "Spanish", "difficulty_level": "beginner", "n": 2})]),
    tool_result("1", "get_n_random_words_by_difficulty_level", ["casa", "zaza"]),
    ai(calls=[("2", "translate_words",
               {"random_words": ["casa", "zaza"], "source_language": "Spanish", "target_language": "English"})]),
    tool_result("2", "translate_words", {
        "translations": [{"source": "casa", "target": "house"}, {"source": "zaza", "target": None}],
        "missing": ["zaza"],
    }),
    ai("casa → house; zaza could not be translated."),
]


def test_words_returns_answer_tool_results_and_steps(client_with):
    graph = FakeGraph(WORDS_AND_TRANSLATION)
    with client_with(graph) as client:
        response = client.post("/words", json={"request": "Get 2 easy Spanish words in English."})

    assert response.status_code == 200
    body = response.json()
    assert graph.requests == ["Get 2 easy Spanish words in English."]
    assert body["answer"] == "casa → house; zaza could not be translated."
    assert body["words"] == ["casa", "zaza"]
    assert body["translations"] == [{"source": "casa", "target": "house"}, {"source": "zaza", "target": None}]
    assert body["missing"] == ["zaza"]
    assert [c["name"] for c in body["tool_calls"]] == ["get_n_random_words_by_difficulty_level", "translate_words"]
    assert body["steps"] == 5  # 3 model turns + 2 tool calls
    assert body["seconds"] >= 0
    assert body["model"]


def test_tool_error_is_reported_and_has_no_words(client_with):
    graph = FakeGraph([
        ai(calls=[("1", "get_n_random_words", {"language": "French", "n": 5})]),
        tool_result("1", "get_n_random_words", "Error: There is no word list for 'French'."),
        ai("There is no French word list."),
    ])
    with client_with(graph) as client:
        body = client.post("/words", json={"request": "Get 5 French words."}).json()

    assert body["words"] == []
    assert body["tool_calls"][0]["error"] == "Error: There is no word list for 'French'."
    assert body["answer"] == "There is no French word list."


def test_answer_without_tools(client_with):
    with client_with(FakeGraph([ai("Please ask for at least 1 word.")])) as client:
        body = client.post("/words", json={"request": "Get 0 words."}).json()
    assert body["tool_calls"] == [] and body["steps"] == 1


@pytest.mark.parametrize("request_text", ["", "x" * 501])
def test_empty_or_too_long_request_is_rejected(client_with, request_text):
    with client_with(FakeGraph([])) as client:
        assert client.post("/words", json={"request": request_text}).status_code == 422


def test_step_limit_gives_422(client_with):
    with client_with(FakeGraph(error=GraphRecursionError("too many steps"))) as client:
        response = client.post("/words", json={"request": "loop"})
    assert response.status_code == 422
    assert "steps" in response.json()["detail"]


def test_model_failure_gives_503_and_logs_the_reason(client_with, caplog):
    with client_with(FakeGraph(error=ConnectionError("model is under high demand"))) as client:
        response = client.post("/words", json={"request": "Get 5 words."})
    assert response.status_code == 503
    assert response.json()["detail"] == "The model is not available: ConnectionError"
    assert "high demand" in caplog.text  # the provider's message is in the log, not in the response


def test_health_lists_model_and_languages(client_with, monkeypatch):
    monkeypatch.setattr(service, "available_languages", lambda: ["English", "Spanish"])
    with client_with(FakeGraph([])) as client:
        body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["languages"] == ["English", "Spanish"]
    assert body["model"]


def test_each_request_writes_one_json_log_line(client_with, capsys):
    # Two model calls: the agent's and the one inside translate_words; both count.
    graph = FakeGraph(WORDS_AND_TRANSLATION, usage=[("agent-model", 1000, 200), ("agent-model", 1200, 300),
                                                    ("translation-model", 400, 100)])
    with client_with(graph) as client:
        client.post("/words", json={"request": "Get 2 easy Spanish words in English."})

    record = last_log_line(capsys)
    assert record["severity"] == "INFO"
    assert record["message"].startswith("POST /words 200 in ") and record["message"].endswith(", 5 steps")
    assert record["request"] == "Get 2 easy Spanish words in English."
    assert record["status"] == 200 and record["steps"] == 5
    assert record["tools"] == ["get_n_random_words_by_difficulty_level", "translate_words"]
    assert record["tool_errors"] == 0 and record["words"] == 2 and record["missing"] == 1
    assert record["tokens"] == {"input": 2600, "output": 600}
    assert "error" not in record


def test_long_requests_are_cut_in_the_log(client_with, capsys):
    with client_with(FakeGraph([ai("ok")])) as client:
        client.post("/words", json={"request": "x" * 500})
    assert len(last_log_line(capsys)["request"]) == 200


@pytest.mark.parametrize("error, status, severity", [
    (ConnectionError("model is under high demand"), 503, "ERROR"),
    (GraphRecursionError("too many steps"), 422, "WARNING"),
])
def test_failed_requests_are_logged_with_the_error(client_with, capsys, error, status, severity):
    with client_with(FakeGraph(error=error, usage=[("m", 50, 5)])) as client:
        client.post("/words", json={"request": "Get 5 words."})
    record = last_log_line(capsys)
    assert record["status"] == status and record["severity"] == severity
    assert record["error"] == type(error).__name__
    assert record["tokens"] == {"input": 50, "output": 5}  # tokens spent before the failure still count
    assert "steps" not in record


def test_the_built_page_is_served_after_the_api(tmp_path):
    (tmp_path / "index.html").write_text("<h1>page</h1>", encoding="utf-8")
    app = service.FastAPI()

    @app.get("/health")
    def health():
        return {"status": "ok"}

    assert service.mount_web(app, tmp_path)
    client = TestClient(app)
    assert client.get("/").text == "<h1>page</h1>"
    assert client.get("/health").json() == {"status": "ok"}  # the API still wins


def test_without_a_build_only_the_api_is_served(tmp_path):
    assert not service.mount_web(service.FastAPI(), tmp_path)
