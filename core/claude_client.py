"""Thin wrapper around the Anthropic SDK (Anhang F.4, F.7).

Fail-closed: after `max_retries` failed attempts (network error, timeout,
non-2xx, or an empty/unparseable response), this raises ClaudeCallError and
the caller (core/phase6_pipeline.py) writes NO signal. There is no
"best-effort" fallback — the same principle as an unvalidated scraped
Actual value (Anhang C.3) applies to an unreachable LLM.

F.7: a smaller/faster model is enough for this task (classification +
short German summary, not complex reasoning) — defaults to Haiku.
"""
from __future__ import annotations

import json
import time

import anthropic

from core.circuit_breaker import CircuitBreaker
from core.logging_setup import get_logger, log_extra

logger = get_logger("claude_client")

DEFAULT_MODEL = "claude-haiku-4-5-20251001"
DEFAULT_MAX_RETRIES = 3
DEFAULT_TIMEOUT_SECONDS = 20
CLAUDE_SOURCE_ID = "claude_api"


class ClaudeCallError(Exception):
    """Raised after all retries are exhausted. Always caught by the pipeline."""


class ClaudeClient:
    def __init__(
        self,
        api_key: str,
        circuit_breaker: CircuitBreaker,
        model: str = DEFAULT_MODEL,
        max_retries: int = DEFAULT_MAX_RETRIES,
        timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
        sleep_fn=time.sleep,
        sdk_client: "anthropic.Anthropic | None" = None,
    ):
        self._model = model
        self._max_retries = max_retries
        self._circuit_breaker = circuit_breaker
        self._sleep_fn = sleep_fn
        self._client = sdk_client or anthropic.Anthropic(api_key=api_key, timeout=timeout_seconds)

    def call(self, prompt: str, max_tokens: int = 1024) -> dict:
        """Sends `prompt`, expects a single JSON object back (Anhang F.2),
        parses it, and returns the parsed dict. Raises ClaudeCallError on
        any failure after retries — never returns a partial/best-guess
        result."""
        if self._circuit_breaker.is_disabled(CLAUDE_SOURCE_ID):
            raise ClaudeCallError("Claude API circuit breaker is disabled — refusing to call")

        last_error: Exception | None = None
        for attempt in range(1, self._max_retries + 1):
            try:
                raw_text = self._single_attempt(prompt, max_tokens)
                parsed = _extract_json(raw_text)
                self._circuit_breaker.record_success(CLAUDE_SOURCE_ID)
                return parsed
            except (anthropic.APIError, TimeoutError, ValueError) as exc:
                last_error = exc
                logger.warning(
                    "Claude API call attempt failed",
                    extra=log_extra(attempt=attempt, max_retries=self._max_retries, error=str(exc)),
                )
                if attempt < self._max_retries:
                    backoff_seconds = 2 ** (attempt - 1)  # 1s, 2s, 4s, ...
                    self._sleep_fn(backoff_seconds)

        self._circuit_breaker.record_failure(CLAUDE_SOURCE_ID, str(last_error))
        raise ClaudeCallError(f"Claude API call failed after {self._max_retries} attempts: {last_error}")

    def _single_attempt(self, prompt: str, max_tokens: int) -> str:
        response = self._client.messages.create(
            model=self._model,
            max_tokens=max_tokens,
            messages=[{"role": "user", "content": prompt}],
        )
        if not response.content:
            raise ValueError("Claude response has no content blocks")
        text = response.content[0].text
        if not text or not text.strip():
            raise ValueError("Claude response text is empty")
        return text


def _extract_json(text: str) -> dict:
    """Claude is instructed to return only JSON, but strips/fences
    sometimes slip in — extract the first {...} block defensively rather
    than trusting the raw text is exactly parseable."""
    text = text.strip()
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise ValueError(f"No JSON object found in Claude response: {text[:200]!r}")
    candidate = text[start : end + 1]
    try:
        return json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Claude response is not valid JSON: {exc}") from exc
