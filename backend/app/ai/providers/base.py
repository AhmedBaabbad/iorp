"""The provider seam (ADR-011 decision 5, AI-001 spec §4.2). No provider is chosen here; AI-001 has only `fake`.

An adapter receives the cleaned payload and the prompt version, never a database session, the language or the refs
table: the model writes no text for the user, it returns claims that IORP checks. IORP computes the cost itself from
the token counts and the adapter's price; it never takes a cost from the provider as text.
"""
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol


@dataclass(frozen=True)
class Price:
    """Cost of one input and one output token, in IORP_AI_COST_CURRENCY."""
    input: Decimal = Decimal(0)
    output: Decimal = Decimal(0)


@dataclass(frozen=True)
class ProviderResult:
    output: object  # the decoded JSON the provider returned (claims.verify checks its shape)
    model: str
    input_tokens: int | None
    output_tokens: int | None


class ProviderError(Exception):
    """The provider failed (transport or provider error). Its message is never logged, stored or shown."""


class ProviderTimeout(ProviderError):
    """The provider did not answer within the timeout."""


class ModelProvider(Protocol):
    name: str
    price: Price
    input_margin: int  # tokens the adapter adds around the prompt and the payload (framing), for the reservation (§6.3)

    def generate(self, *, prompt_version: str, payload: dict, max_output_tokens: int, timeout_s: float) -> ProviderResult: ...
