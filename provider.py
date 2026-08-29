"""Єдине місце для LLM-провайдера.

Пріоритет:
    1) MISTRAL_API_KEY  → ChatMistralAI (як у Task_001)
    2) GOOGLE_API_KEY   → ChatGoogleGenerativeAI
    3) LLM_PROVIDER=openai → ChatOpenAI (сумісний шлюз)

.env приклад:
    MISTRAL_API_KEY=...
    MISTRAL_MODEL=mistral-small-latest
"""
from __future__ import annotations

import logging
import os

from dotenv import load_dotenv
from pydantic import SecretStr

load_dotenv(".env")

logging.getLogger("google_genai.models").setLevel(logging.ERROR)


def _detect_provider() -> str:
    explicit = (os.getenv("LLM_PROVIDER") or "").strip().lower()
    if explicit:
        return explicit
    if os.getenv("MISTRAL_API_KEY"):
        return "mistral"
    if os.getenv("GOOGLE_API_KEY"):
        return "google"
    return "openai"


PROVIDER = _detect_provider()


def make_llm():
    """Чат-модель із підтримкою tool calling."""
    if PROVIDER == "mistral":
        from langchain_mistralai import ChatMistralAI

        api_key = os.getenv("MISTRAL_API_KEY", "").strip()
        if not api_key or api_key.startswith("your-"):
            raise RuntimeError("Немає валідного MISTRAL_API_KEY у .env")
        model = os.getenv("MISTRAL_MODEL", "mistral-small-latest")
        return ChatMistralAI(model=model, temperature=0.2, api_key=api_key)

    if PROVIDER == "google":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=os.getenv("GEMINI_MODEL", os.getenv("LLM_MODEL", "gemini-2.5-flash")),
            temperature=0.2,
            max_retries=6,
        )

    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=os.environ["LLM_MODEL"],
        base_url=os.environ.get("OPENAI_BASE_URL"),
        api_key=SecretStr(os.environ["OPENAI_API_KEY"]),
        temperature=0.2,
    )


def text_of(message) -> str:
    """Текст відповіді моделі (Gemini може повертати список блоків)."""
    content = getattr(message, "content", message)
    if isinstance(content, str):
        return content
    return " ".join(
        b.get("text", "") for b in content if isinstance(b, dict)
    ).strip()
