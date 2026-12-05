"""Pick the chat model from environment variables: Ollama locally, a hosted API in the cloud.

    MODEL_PROVIDER  ollama (default) | gemini | openai
    MODEL_NAME      model id, e.g. qwen3:8b for Ollama or a Gemini Flash model id
    MODEL_API_KEY   API key for gemini / openai (keep it in .env or a secret store, never in git)
    MODEL_BASE_URL  optional: any other OpenAI-compatible endpoint (Groq, OpenRouter, ...)
    MODEL_RPM       optional: most requests per minute, to stay inside a free tier

The agent and the translation tool both use this, so one setting switches the whole app.
"""
import os
import re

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
        try:
            per_minute = float(rpm)
        except ValueError:
            # e.g. "10  # comment": docker --env-file keeps a comment as part of the value.
            raise RuntimeError(f"MODEL_RPM must be a number, got {rpm!r}.") from None
        if per_minute <= 0:
            raise RuntimeError(f"MODEL_RPM must be more than 0, got {rpm!r}.")
        _rate_limiter = InMemoryRateLimiter(requests_per_second=per_minute / 60, max_bucket_size=1)
    return _rate_limiter


def chat_model(temperature: float = 0, reasoning: bool | None = None) -> BaseChatModel:
    """A chat model for the configured provider.

    :param temperature: ignored by Gemini 3 and later, which keep the API default, because Google
        advises against lowering it (it can make the model loop).
    :param reasoning: False asks for the least thinking, for simple tasks such as translate_words.
        Ollama: qwen3 skips thinking (True keeps the thinking out of the reply text). Gemini 3 and
        later: thinking level "minimal" (Flash-Lite) or "low" (others). True or None keep the model's
        default. Older Gemini names and the openai provider ignore it.
    """
    name = provider()
    if name == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(model=model_name(), temperature=temperature, reasoning=reasoning,
                          rate_limiter=rate_limiter())

    if name not in ("gemini", "openai"):
        raise RuntimeError(f"Unknown MODEL_PROVIDER '{name}'. Use ollama, gemini or openai.")
    api_key = os.getenv("MODEL_API_KEY")
    if not api_key:
        raise RuntimeError(f"Set MODEL_API_KEY for MODEL_PROVIDER={name}.")

    if name == "gemini" and not os.getenv("MODEL_BASE_URL"):
        # Google's own client: Gemini 3 rejects tool calls that come back without their "thought
        # signature", and the OpenAI-compatible client drops it.
        from langchain_google_genai import ChatGoogleGenerativeAI

        # Gemini 3 and later keep the API default temperature (Google advises against lowering it);
        # older models such as gemini-2.5-flash use the temperature asked for, like Ollama.
        gemini_3_or_later = re.match(r"(models/)?gemini-([3-9]|\d\d)", model_name()) is not None
        # Thinking was most of Gemini 3's output tokens when translating (eval/RESULTS.md, Stage 3).
        # "minimal" only for Flash-Lite: gemini-3.8-flash answers 400 "Thinking level MINIMAL is not
        # supported for this model" (2026-12-04), and Pro models cannot go below "low" either.
        # Older names are left alone: the Gemini API now serves gemini-2.5-flash with
        # gemini-3.5-flash-lite, which ignores thinking_budget and temperature.
        thinking = {}
        if reasoning is False and gemini_3_or_later:
            thinking = {"thinking_level": "minimal" if "flash-lite" in model_name() else "low"}
        return ChatGoogleGenerativeAI(
            model=model_name(),
            **({} if gemini_3_or_later else {"temperature": temperature}),
            **thinking,
            api_key=api_key,
            max_retries=6,  # backs off and retries on 429 (free-tier rate limits) and 5xx
            timeout=60,
            rate_limiter=rate_limiter(),
        )

    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=model_name(),
        temperature=temperature,
        api_key=api_key,
        base_url=os.getenv("MODEL_BASE_URL"),
        max_retries=6,  # backs off and retries on 429 (free-tier rate limits) and 5xx
        timeout=60,
        rate_limiter=rate_limiter(),
    )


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
