from __future__ import annotations

import re

import httpx

from platform_core.errors import PlatformError
from platform_core.platform_config import PlatformConfig
from platform_core.settings import Settings


def html_to_text(payload: bytes) -> str:
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", payload.decode("utf-8", errors="replace"))
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def answer_question(config: PlatformConfig, settings: Settings, report_text: str, question: str) -> str:
    if config.ai.provider == "stub":
        return _stub_answer(report_text, question)
    return _openai_compatible(config, settings, report_text, question)


def _stub_answer(report_text: str, question: str) -> str:
    words = {word.lower() for word in re.findall(r"[A-Za-z0-9]{4,}", question)}
    sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", report_text) if part.strip()]
    scored: list[tuple[int, str]] = []
    for sentence in sentences:
        score = sum(1 for word in words if word in sentence.lower())
        if score:
            scored.append((score, sentence))
    scored.sort(key=lambda item: item[0], reverse=True)
    picked = [sentence for _, sentence in scored[:2]]
    if not picked:
        return "Demo assistant (no external model). The report does not state an answer to that question."
    return "Demo assistant (no external model). From this report: " + " ".join(picked)


def _openai_compatible(config: PlatformConfig, settings: Settings, report_text: str, question: str) -> str:
    if not settings.ai_base_url or not settings.ai_api_key or not config.ai.model:
        raise PlatformError(503, "The AI provider is not configured.")
    url = settings.ai_base_url.rstrip("/") + "/chat/completions"
    payload = {
        "model": config.ai.model,
        "messages": [
            {
                "role": "system",
                "content": (
                    f"{config.ai.disclaimer} Answer only from the report text. "
                    "If the report does not say, say so. Do not start a job or discuss other people."
                ),
            },
            {"role": "user", "content": f"Report:\n{report_text[:12000]}\n\nQuestion:\n{question}"},
        ],
    }
    try:
        response = httpx.post(
            url,
            json=payload,
            headers={"Authorization": f"Bearer {settings.ai_api_key}"},
            timeout=30,
        )
        response.raise_for_status()
        body = response.json()
        text = body["choices"][0]["message"]["content"]
    except Exception as exc:
        raise PlatformError(502, "The AI provider did not answer.") from exc
    if not isinstance(text, str) or not text.strip():
        raise PlatformError(502, "The AI provider did not answer.")
    return text.strip()
