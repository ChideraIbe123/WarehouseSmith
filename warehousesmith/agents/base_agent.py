"""Shared base class for agentic trio members."""

from __future__ import annotations

import logging
from typing import Any

from warehousesmith.utils.llm_client import LLMClient

logger = logging.getLogger(__name__)


class BaseAgent:
    """Base class providing LLM interaction and message management."""

    def __init__(
        self,
        llm_client: LLMClient,
        system_prompt: str,
    ) -> None:
        self._llm = llm_client
        self._system_prompt = system_prompt
        self._messages: list[dict[str, Any]] = []

    def reset_messages(self) -> None:
        """Clear conversation history."""
        self._messages = []

    def add_user_message(self, content: str) -> None:
        self._messages.append({"role": "user", "content": content})

    @property
    def message_count(self) -> int:
        return len(self._messages)
