from __future__ import annotations

import asyncio
import logging
import random
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass

import httpx
from pydantic import BaseModel, ValidationError

log = logging.getLogger(__name__)
MAX_ATTEMPTS = 3
PATIENCE = 10  # seconds; a provider that asks for a longer wait is out of quota, and asking again now is pointless


class LLMError(Exception):
    """User-readable failure. `retryable` drives backoff in the worker."""

    def __init__(self, message: str, *, retryable: bool = False, auth: bool = False, wait: float = 0) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.auth = auth
        self.wait = wait  # seconds the provider asked for

    @property
    def retry_soon(self) -> bool:
        return self.retryable and self.wait <= PATIENCE


def retry_after(res: httpx.Response) -> float:
    try:
        return float(res.headers.get("retry-after", 0))
    except ValueError:
        return 0


async def pause(backoff: float, attempt: int) -> None:
    await asyncio.sleep(backoff * 2 ** (attempt - 1) * (1 + random.random() / 2))


@dataclass(slots=True)
class LLMResult[T: BaseModel]:
    value: T
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    latency_ms: int
    attempts: int


@dataclass(slots=True)
class Answer:
    """One raw reply, before it is checked against the schema."""
    text: str
    input_tokens: int
    output_tokens: int
    finish: str


class LLMProvider(ABC):
    name: str
    model: str

    @abstractmethod
    async def generate[T: BaseModel](self, *, system: str, content: str, schema: type[T]) -> LLMResult[T]:
        """Returns output validated against `schema`, or raises LLMError."""

    @abstractmethod
    async def check(self) -> None:
        """Raises LLMError if the credentials do not work."""


class HttpLLM(LLMProvider):
    """Retries, validation and cost tracking shared by every vendor. A vendor adapter only asks and checks."""
    label: str

    def __init__(self, api_key: str, model: str, base_url: str, input_price: float, output_price: float,
                 backoff: float = 1.0) -> None:
        self._key = api_key
        self.model = model
        self._base = base_url.rstrip("/")
        self._prices = (input_price, output_price)
        self.backoff = backoff
        self.max_attempts: int | None = None  # None means MAX_ATTEMPTS
        self.timeout = 45.0

    @abstractmethod
    async def _ask(self, system: str, content: str, schema: type[BaseModel]) -> Answer: ...

    async def generate[T: BaseModel](self, *, system: str, content: str, schema: type[T]) -> LLMResult[T]:
        limit = self.max_attempts or MAX_ATTEMPTS
        started = time.monotonic()
        tokens_in = tokens_out = 0
        for attempt in range(1, limit + 1):
            try:
                answer = await self._ask(system, content, schema)
                tokens_in += answer.input_tokens
                tokens_out += answer.output_tokens
                try:
                    value = schema.model_validate_json(answer.text)
                except ValidationError as exc:
                    raise LLMError(f"{self.label}'s answer did not match the expected format (finish reason: {answer.finish}).",
                                   retryable=True) from exc
                return LLMResult(
                    value=value, provider=self.name, model=self.model, input_tokens=tokens_in, output_tokens=tokens_out,
                    cost_usd=round((tokens_in * self._prices[0] + tokens_out * self._prices[1]) / 1_000_000, 6),
                    latency_ms=int((time.monotonic() - started) * 1000), attempts=attempt)
            except LLMError as exc:
                if not exc.retry_soon or attempt == limit:
                    raise
                log.warning("%s attempt %s failed: %s", self.name, attempt, exc)
                await pause(self.backoff, attempt)
        raise AssertionError("unreachable")


class FallbackLLM(LLMProvider):
    """Asks each provider in turn, and goes round again while one of them may still recover."""

    def __init__(self, providers: list[HttpLLM]) -> None:
        self.providers = providers
        self.name, self.model = providers[0].name, providers[0].model
        for p in providers:
            p.max_attempts = 1  # a second vendor is a better retry than the same one again
            p.timeout = 20.0

    async def generate[T: BaseModel](self, *, system: str, content: str, schema: type[T]) -> LLMResult[T]:
        started = time.monotonic()
        errors: list[LLMError] = []
        waiting = list(self.providers)
        for attempt in range(1, MAX_ATTEMPTS + 1):
            for p in list(waiting):
                try:
                    result = await p.generate(system=system, content=content, schema=schema)
                except LLMError as exc:
                    log.warning("%s failed in round %s: %s", p.name, attempt, exc)
                    errors.append(exc)
                    if not exc.retry_soon:
                        waiting.remove(p)
                else:
                    result.attempts = len(errors) + 1
                    result.latency_ms = int((time.monotonic() - started) * 1000)
                    return result
            if not waiting or attempt == MAX_ATTEMPTS:
                break
            await pause(self.providers[0].backoff, attempt)
        # Waiting can fix a retryable failure, so it outranks a rejected key.
        raise next((e for e in errors if e.retryable), errors[0])

    async def check(self) -> None:
        for p in self.providers:
            await p.check()
