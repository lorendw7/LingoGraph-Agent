"""Pick the chat model from environment variables: Ollama locally, a hosted API in the cloud.

    MODEL_PROVIDER  ollama (default) | gemini | openai
    MODEL_NAME      model id, e.g. qwen3:8b for Ollama or a Gemini Flash model id
    MODEL_API_KEY   API key for gemini / openai (keep it in .env or a secret store, never in git)
    MODEL_BASE_URL  optional: any other OpenAI-compatible endpoint (Groq, OpenRouter, ...)
    MODEL_RPM       optional: most requests per minute, to stay inside a free tier

The agent and the translation tool both use this, so one setting switches the whole app.
"""
import os

from dotenv import load_dotenv
from langchain_core.language_models import BaseChatModel
from langchain_core.rate_limiters import InMemoryRateLimiter

load_dotenv()

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
DEFAULT_OLLAMA_MODEL = "qwen3:8b"

_rate_limiter = None


def provider() -> str:
    return os.getenv("MODEL_PROVIDER", "ollama").strip().lower()


def model_name() -> str:
    # AGENT_MODEL is the older name of MODEL_NAME and still works.
    name = os.getenv("MODEL_NAME") or os.getenv("AGENT_MODEL")
    if name:
        return name
    if provider() == "ollama":
        return DEFAULT_OLLAMA_MODEL
    raise RuntimeError(f"Set MODEL_NAME for MODEL_PROVIDER={provider()}.")


def describe() -> str:
    """For logs and API responses, e.g. "ollama:qwen3:8b"."""
    return f"{provider()}:{model_name()}"


def rate_limiter() -> InMemoryRateLimiter | None:
    """One limiter shared by every model this process creates (agent and translation)."""
    global _rate_limiter
    rpm = os.getenv("MODEL_RPM")
    if rpm and _rate_limiter is None:
        _rate_limiter = InMemoryRateLimiter(requests_per_second=float(rpm) / 60, max_bucket_size=1)
    return _rate_limiter


def chat_model(temperature: float = 0, reasoning: bool | None = None) -> BaseChatModel:
    """A chat model for the configured provider.

    :param reasoning: Ollama only. qwen3 "thinks" before answering; False skips it, True keeps the
        thinking out of the reply text. Hosted models ignore it.
    """
    name = provider()
    if name == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(model=model_name(), temperature=temperature, reasoning=reasoning,
                          rate_limiter=rate_limiter())

    if name in ("gemini", "openai"):
        from langchain_openai import ChatOpenAI

        api_key = os.getenv("MODEL_API_KEY")
        if not api_key:
            raise RuntimeError(f"Set MODEL_API_KEY for MODEL_PROVIDER={name}.")
        base_url = os.getenv("MODEL_BASE_URL") or (GEMINI_BASE_URL if name == "gemini" else None)
        return ChatOpenAI(
            model=model_name(),
            temperature=temperature,
            api_key=api_key,
            base_url=base_url,
            max_retries=6,  # backs off and retries on 429 (free-tier rate limits) and 5xx
            timeout=60,
            rate_limiter=rate_limiter(),
        )

    raise RuntimeError(f"Unknown MODEL_PROVIDER '{name}'. Use ollama, gemini or openai.")


def list_hosted_models() -> list[str]:
    """Model ids the configured hosted API offers (python -m agent.models)."""
    from openai import OpenAI

    client = OpenAI(api_key=os.getenv("MODEL_API_KEY"),
                    base_url=os.getenv("MODEL_BASE_URL") or (GEMINI_BASE_URL if provider() == "gemini" else None))
    return sorted(model.id for model in client.models.list())


if __name__ == "__main__":
    if provider() == "ollama":
        print("MODEL_PROVIDER is ollama: run `ollama list` to see the local models.")
    else:
        for model_id in list_hosted_models():
            print(model_id)
