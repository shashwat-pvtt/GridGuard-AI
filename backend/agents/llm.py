from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any, Optional

from dotenv import load_dotenv

logger = logging.getLogger(__name__)

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"


class LLMUnavailableError(RuntimeError):
    """Raised when Gemini API credentials are missing or the LLM invocation fails."""


@dataclass(frozen=True)
class GeminiConfig:
    """Safe runtime configuration for Gemini LLM integration."""

    model_name: str
    temperature: float
    configured: bool


def get_gemini_config() -> GeminiConfig:
    """Load environment configuration without ever returning or logging API keys."""
    load_dotenv()
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model_name = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    return GeminiConfig(
        model_name=model_name,
        temperature=0.1,
        configured=bool(api_key),
    )


def sanitize_error_text(error: Exception) -> str:
    """Sanitize exception text so no API key or secret material is leaked."""
    from backend.core.config import redact_secrets

    load_dotenv()
    return redact_secrets(f"{type(error).__name__}: {error}")


def create_gemini_llm(
    *,
    model_name: Optional[str] = None,
    temperature: Optional[float] = None,
) -> Any:
    """Instantiate ChatGoogleGenerativeAI using GEMINI_API_KEY from .env."""
    load_dotenv()
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise LLMUnavailableError("GEMINI_API_KEY is not configured in .env.")

    try:
        from langchain_google_genai import ChatGoogleGenerativeAI
    except ImportError as exc:
        raise LLMUnavailableError(
            "langchain-google-genai is not installed in the active environment."
        ) from exc

    cfg = get_gemini_config()
    selected_model = (model_name or cfg.model_name).strip() or DEFAULT_GEMINI_MODEL
    llm_kwargs: dict[str, Any] = {
        "model": selected_model,
        "google_api_key": api_key,
    }
    if temperature is not None:
        llm_kwargs["temperature"] = temperature
    elif not selected_model.startswith("gemini-3."):
        llm_kwargs["temperature"] = cfg.temperature

    return ChatGoogleGenerativeAI(**llm_kwargs)


def invoke_gemini_text(
    *,
    system_prompt: str,
    user_prompt: str,
    llm: Optional[Any] = None,
) -> tuple[str, str]:
    """Invoke Gemini (or an injected mock LLM) and return (content_text, model_name)."""
    cfg = get_gemini_config()
    client = llm if llm is not None else create_gemini_llm()
    model_used = str(getattr(client, "model", None) or getattr(client, "model_name", None) or cfg.model_name)

    try:
        from langchain_core.messages import HumanMessage, SystemMessage

        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt),
        ]
        response = client.invoke(messages)
    except Exception as exc:
        raise LLMUnavailableError(
            f"Gemini invocation failed ({sanitize_error_text(exc)})."
        ) from exc

    content = getattr(response, "content", response)
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and "text" in item:
                parts.append(str(item["text"]))
            else:
                parts.append(str(item))
        text = "\n".join(parts).strip()
    else:
        text = str(content).strip()

    if not text:
        raise LLMUnavailableError("Gemini returned an empty response.")
    return text, model_used
