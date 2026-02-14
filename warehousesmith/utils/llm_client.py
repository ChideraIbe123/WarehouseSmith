"""Claude API wrapper using the Anthropic Python SDK with tool use.

Handles the tool-use loop: send message, receive tool_use blocks,
dispatch to tool methods, send tool_result, repeat until end_turn.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import anthropic

logger = logging.getLogger(__name__)


class LLMClient:
    """Manages Claude API interactions for all three agents."""

    def __init__(
        self,
        model: str = "claude-sonnet-4-5-20250929",
        max_tokens: int = 4096,
    ) -> None:
        self._client = anthropic.AsyncAnthropic()
        self._model = model
        self._max_tokens = max_tokens

    async def run_agent_turn(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict] | None = None,
        tool_dispatcher: Any | None = None,
        max_tool_rounds: int = 10,
    ) -> tuple[str, list[dict[str, Any]]]:
        """Execute a single agent turn with tool use.

        Loops until the agent produces a text response (end_turn) or
        hits max_tool_rounds.

        Args:
            system_prompt: Agent's system prompt.
            messages: Conversation history (mutated in-place).
            tools: Tool definitions for this agent.
            tool_dispatcher: Object with dispatch_tool(name, input) -> dict.
            max_tool_rounds: Max tool-use iterations per turn.

        Returns:
            Tuple of (final_text_response, updated_messages).
        """
        for _ in range(max_tool_rounds):
            kwargs: dict[str, Any] = {
                "model": self._model,
                "max_tokens": self._max_tokens,
                "system": system_prompt,
                "messages": messages,
            }
            if tools:
                kwargs["tools"] = tools

            response = await self._client.messages.create(**kwargs)

            # Collect text and tool_use blocks
            text_parts: list[str] = []
            tool_uses: list[dict[str, Any]] = []

            for block in response.content:
                if block.type == "text":
                    text_parts.append(block.text)
                elif block.type == "tool_use":
                    tool_uses.append(
                        {
                            "id": block.id,
                            "name": block.name,
                            "input": block.input,
                        }
                    )

            # Append assistant message
            messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason == "end_turn" or not tool_uses:
                return "\n".join(text_parts), messages

            # Dispatch tool calls
            tool_results: list[dict[str, Any]] = []
            for tu in tool_uses:
                logger.info(f"Tool call: {tu['name']}({json.dumps(tu['input'], indent=2)[:200]})")
                if tool_dispatcher is not None:
                    result = tool_dispatcher.dispatch_tool(tu["name"], tu["input"])
                else:
                    result = {"error": "No tool dispatcher configured"}

                tool_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": tu["id"],
                        "content": json.dumps(result),
                    }
                )

            messages.append({"role": "user", "content": tool_results})

        # Max rounds reached — return whatever text we have
        return "\n".join(text_parts) if text_parts else "(max tool rounds reached)", messages

    async def run_simple_prompt(
        self,
        system_prompt: str,
        user_message: str,
    ) -> str:
        """Run a simple prompt without tools (used by Critic and Orchestrator)."""
        response = await self._client.messages.create(
            model=self._model,
            max_tokens=self._max_tokens,
            system=system_prompt,
            messages=[{"role": "user", "content": user_message}],
        )
        return response.content[0].text if response.content else ""
