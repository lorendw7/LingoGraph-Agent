"""Tests for agent/models.py: which model class each setting creates. No model is called."""
import pytest
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI

from agent import models


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ("MODEL_PROVIDER", "MODEL_NAME", "AGENT_MODEL", "MODEL_API_KEY", "MODEL_BASE_URL", "MODEL_RPM"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(models, "_rate_limiter", None)


def test_default_is_local_ollama_qwen3():
    model = models.chat_model()
    assert isinstance(model, ChatOllama)
    assert model.model == "qwen3:8b"
    assert models.describe() == "ollama:qwen3:8b"


def test_old_agent_model_variable_still_works(monkeypatch):
    monkeypatch.setenv("AGENT_MODEL", "llama3.1:8b")
    assert models.chat_model().model == "llama3.1:8b"


def test_gemini_uses_googles_client_with_the_default_temperature(monkeypatch):
    # Google's client keeps Gemini 3's thought signatures, which tool calls need.
    monkeypatch.setenv("MODEL_PROVIDER", "Gemini")
    monkeypatch.setenv("MODEL_NAME", "gemini-3-flash-test")
    monkeypatch.setenv("MODEL_API_KEY", "test-key")
    model = models.chat_model(temperature=0)
    assert isinstance(model, ChatGoogleGenerativeAI)
    assert model.model.endswith("gemini-3-flash-test")
    assert model.temperature is None  # Google advises against lowering it for Gemini 3


def test_gemini_2_keeps_the_temperature_asked_for(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "gemini")
    monkeypatch.setenv("MODEL_NAME", "gemini-2.5-flash")
    monkeypatch.setenv("MODEL_API_KEY", "test-key")
    model = models.chat_model(temperature=0)
    assert isinstance(model, ChatGoogleGenerativeAI)
    assert model.temperature == 0


@pytest.mark.parametrize("name, reasoning, budget, level", [
    ("gemini-3.8-flash", False, None, "low"),  # it rejects "minimal" with a 400
    ("gemini-3.1-pro-preview", False, None, "low"),
    ("gemini-3.5-flash-lite", False, None, "minimal"),
    ("gemini-2.5-flash", False, None, None),  # served by gemini-3.5-flash-lite, which ignores it
    ("gemini-3.8-flash", True, None, None),   # the agent keeps the model's default
    ("gemini-2.5-flash", None, None, None),
])
def test_reasoning_false_asks_gemini_for_the_least_thinking(monkeypatch, name, reasoning, budget, level):
    monkeypatch.setenv("MODEL_PROVIDER", "gemini")
    monkeypatch.setenv("MODEL_NAME", name)
    monkeypatch.setenv("MODEL_API_KEY", "test-key")
    model = models.chat_model(temperature=0, reasoning=reasoning)
    assert model.thinking_budget == budget
    assert model.reasoning_effort == level


def test_gemini_with_a_base_url_uses_the_openai_compatible_client(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "gemini")
    monkeypatch.setenv("MODEL_NAME", "gemini-2.5-flash")
    monkeypatch.setenv("MODEL_API_KEY", "test-key")
    monkeypatch.setenv("MODEL_BASE_URL", models.GEMINI_BASE_URL)
    model = models.chat_model(temperature=0)
    assert isinstance(model, ChatOpenAI)
    assert model.openai_api_base == models.GEMINI_BASE_URL
    assert model.temperature == 0


def test_base_url_can_point_to_another_compatible_api(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "openai")
    monkeypatch.setenv("MODEL_NAME", "some-model")
    monkeypatch.setenv("MODEL_API_KEY", "test-key")
    monkeypatch.setenv("MODEL_BASE_URL", "https://example.test/v1")
    assert models.chat_model().openai_api_base == "https://example.test/v1"


@pytest.mark.parametrize("missing", ["MODEL_NAME", "MODEL_API_KEY"])
def test_hosted_model_needs_a_name_and_a_key(monkeypatch, missing):
    monkeypatch.setenv("MODEL_PROVIDER", "gemini")
    monkeypatch.setenv("MODEL_NAME", "gemini-flash-test")
    monkeypatch.setenv("MODEL_API_KEY", "test-key")
    monkeypatch.delenv(missing)
    with pytest.raises(RuntimeError, match=missing):
        models.chat_model()


def test_unknown_provider_is_an_error(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "cohere")
    with pytest.raises(RuntimeError, match="Unknown MODEL_PROVIDER"):
        models.chat_model()


def test_rpm_creates_one_shared_rate_limiter(monkeypatch):
    monkeypatch.setenv("MODEL_RPM", "10")
    first, second = models.chat_model(), models.chat_model()
    assert first.rate_limiter is not None
    assert first.rate_limiter is second.rate_limiter


@pytest.mark.parametrize("rpm", ["10  # stay under the limit", "0", "-5"])
def test_rpm_that_is_not_a_positive_number_is_a_clear_error(monkeypatch, rpm):
    monkeypatch.setenv("MODEL_RPM", rpm)
    with pytest.raises(RuntimeError, match="MODEL_RPM must be"):
        models.chat_model()
