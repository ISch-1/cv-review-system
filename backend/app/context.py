"""The services shared by the API and the worker, built once per process."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from .config import Settings
from .db import Database
from .llm.client import LlmError, ResponsesLlm, StructuredLlm
from .llm.ratelimit import TokenBudget
from .storage import FileStore, make_store


@dataclass
class AppContext:
    settings: Settings
    db: Database
    store: FileStore
    llm_factory: Callable[[], StructuredLlm]
    _llm: StructuredLlm | None = field(default=None, init=False)

    @property
    def llm(self) -> StructuredLlm:
        if self._llm is None:
            self._llm = self.llm_factory()
        return self._llm


class _NotConfigured:
    def complete_json(self, **_):
        raise LlmError("The AI service is not configured on the server "
                       "(LLM_API_KEY / LLM_MODEL).", retryable=False)


def build_context(settings: Settings) -> AppContext:
    budget = TokenBudget(settings.llm_tokens_per_minute)  # one budget per process

    def llm() -> StructuredLlm:
        if not (settings.llm_api_key and settings.llm_model):
            return _NotConfigured()
        return ResponsesLlm(settings, budget)

    return AppContext(
        settings=settings,
        db=Database(settings.database_url),
        store=make_store(settings),
        llm_factory=llm,
    )
