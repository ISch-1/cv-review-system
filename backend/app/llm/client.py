"""Structured calls to the model (OpenAI Responses API, or a service compatible with it).

Every call asks for JSON that follows a strict JSON Schema, goes through the shared
token budget, and is retried on rate limits (HTTP 429, honouring Retry-After),
timeouts and server errors. Errors that retrying cannot fix are raised at once with
a message a reviewer can read.
"""

from __future__ import annotations

import json
import logging
import random
import time
from dataclasses import dataclass
from typing import Any, Protocol

import openai

from ..config import Settings
from .ratelimit import TokenBudget

log = logging.getLogger(__name__)

IMAGE_TOKENS = 1_100  # rough cost of one page image at high detail
CHARS_PER_TOKEN = 3.5  # conservative for English text and JSON


class LlmError(Exception):
    """A model call failed. `retryable` tells the job runner whether to try later."""

    def __init__(self, message: str, *, retryable: bool):
        super().__init__(message)
        self.retryable = retryable


class LlmTruncated(LlmError):
    """The answer reached max_output_tokens; asking again with a larger limit can help."""

    def __init__(self):
        super().__init__("The model's answer was cut off before it was complete.",
                         retryable=False)


@dataclass
class LlmResult:
    data: dict[str, Any]
    input_tokens: int
    output_tokens: int
    attempts: int


class StructuredLlm(Protocol):
    def complete_json(
        self,
        *,
        name: str,
        schema: dict[str, Any],
        instructions: str,
        content: list[dict[str, Any]],
        max_output_tokens: int,
    ) -> LlmResult: ...


def text_part(text: str) -> dict[str, Any]:
    return {"type": "input_text", "text": text}


def image_part(png_base64: str) -> dict[str, Any]:
    return {"type": "input_image", "image_url": f"data:image/png;base64,{png_base64}",
            "detail": "high"}


def estimate_input_tokens(instructions: str, content: list[dict], schema: dict) -> int:
    chars = len(instructions) + len(json.dumps(schema))
    images = 0
    for part in content:
        if part["type"] == "input_text":
            chars += len(part["text"])
        else:
            images += 1
    return int(chars / CHARS_PER_TOKEN) + images * IMAGE_TOKENS


def _retry_after(exc: openai.APIStatusError) -> float | None:
    headers = exc.response.headers if exc.response is not None else {}
    for key, scale in (("retry-after-ms", 0.001), ("retry-after", 1.0)):
        value = headers.get(key)
        if value:
            try:
                return float(value) * scale
            except ValueError:
                pass
    return None


class ResponsesLlm:
    def __init__(self, settings: Settings, budget: TokenBudget, sleep=time.sleep):
        if not (settings.llm_api_key and settings.llm_model):
            raise RuntimeError("LLM_API_KEY and LLM_MODEL must be set.")
        self.settings = settings
        self.budget = budget
        self._sleep = sleep
        self.client = openai.OpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key.get_secret_value(),
            max_retries=0,  # retries are ours, so they respect the shared budget
            timeout=settings.llm_timeout_seconds,
        )

    def complete_json(self, *, name, schema, instructions, content, max_output_tokens):
        input_estimate = estimate_input_tokens(instructions, content, schema)
        if input_estimate > self.budget.capacity * 0.8:
            raise LlmError("The document is too long for the model's per-minute token limit.",
                           retryable=False)
        max_output = max_output_tokens
        request: dict[str, Any] = {
            "model": self.settings.llm_model,
            "instructions": instructions,
            "input": [{"role": "user", "content": content}],
            "text": {"format": {"type": "json_schema", "name": name, "schema": schema,
                                "strict": True}},
            "max_output_tokens": max_output,
            "store": False,  # candidate data is not kept by the service
        }
        if self.settings.llm_reasoning_effort:
            request["reasoning"] = {"effort": self.settings.llm_reasoning_effort}

        attempts = self.settings.llm_max_attempts
        for attempt in range(1, attempts + 1):
            # Rate limits may count a request as its input plus the *maximum* output requested,
            # so the budget counts that way and callers keep max_output_tokens tight.
            reservation = self.budget.acquire(input_estimate + max_output)
            try:
                response = self.client.responses.create(**request)
            except openai.RateLimitError as exc:
                self.budget.settle(reservation, 0)
                wait = _retry_after(exc) or self._backoff(attempt)
                log.warning("Model rate limited (429); waiting %.1fs (attempt %d)", wait, attempt)
                self.budget.pause_for(wait)
                last: Exception = exc
                continue
            except (openai.APITimeoutError, openai.APIConnectionError,
                    openai.InternalServerError) as exc:
                wait = self._backoff(attempt)
                log.warning("Model call failed (%s); retrying in %.1fs", type(exc).__name__, wait)
                self._sleep(wait)
                last = exc
                continue
            except openai.AuthenticationError as exc:
                raise LlmError("The model credentials were rejected.", retryable=False) from exc
            except openai.APIStatusError as exc:
                raise LlmError(f"The model rejected the request ({exc.status_code}).",
                               retryable=exc.status_code >= 500) from exc
            usage = getattr(response, "usage", None)
            used_in = getattr(usage, "input_tokens", 0) or input_estimate
            used_out = getattr(usage, "output_tokens", 0) or 0
            self.budget.settle(reservation, used_in + max_output)
            log.info("model call %s: %d in, %d out (limit %d)", name, used_in, used_out, max_output)
            return self._parse(response, attempt)

        raise LlmError("The model is busy or unavailable; the job will be retried.",
                       retryable=True) from last

    def _parse(self, response, attempt: int) -> LlmResult:
        if getattr(response, "status", None) == "incomplete":
            raise LlmTruncated()
        for item in response.output or []:
            for part in getattr(item, "content", None) or []:
                if getattr(part, "type", None) == "refusal":
                    raise LlmError("The model declined to process this document.",
                                   retryable=False)
        try:
            data = json.loads(response.output_text)
        except (json.JSONDecodeError, TypeError) as exc:
            raise LlmError("The model returned malformed JSON.", retryable=True) from exc
        usage = response.usage
        return LlmResult(
            data=data,
            input_tokens=getattr(usage, "input_tokens", 0) or 0,
            output_tokens=getattr(usage, "output_tokens", 0) or 0,
            attempts=attempt,
        )

    @staticmethod
    def _backoff(attempt: int) -> float:
        return min(60.0, 2.0 ** attempt) + random.uniform(0, 1)
