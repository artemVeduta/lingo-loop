"""The names of the AI providers that read the text of the learner."""

from __future__ import annotations

from lingo_loop.memory.names import HOST_LABELS

_COMPANIES = {
    "anthropic": "Anthropic",
    "openai": "OpenAI",
    "openai-api": "OpenAI",
    "openai-codex": "OpenAI",
}


def provider_name(provider: str | None, host: str) -> str:
    """Name the company of a known provider, else the host where the provider is set up."""
    return _COMPANIES.get(provider or "", f"not known, set up in {HOST_LABELS[host]}")
