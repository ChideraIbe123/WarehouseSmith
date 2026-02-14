"""Designer agent — proposes warehouse layouts by calling structured tools."""

from __future__ import annotations

import logging

from warehousesmith.agents.base_agent import BaseAgent
from warehousesmith.agents.prompts.designer_prompts import (
    DESIGNER_INITIAL_INSTRUCTION,
    DESIGNER_REVISION_INSTRUCTION,
    DESIGNER_SYSTEM_PROMPT,
)
from warehousesmith.models.layout_state import LayoutState
from warehousesmith.models.scoring import LayoutCritiqueScores
from warehousesmith.tools.warehouse_layout_tools import WarehouseLayoutTools
from warehousesmith.utils.llm_client import LLMClient

logger = logging.getLogger(__name__)


class DesignerAgent(BaseAgent):
    """Designer agent that creates and modifies warehouse layouts via tools."""

    def __init__(self, llm_client: LLMClient) -> None:
        super().__init__(llm_client, DESIGNER_SYSTEM_PROMPT)

    async def create_initial_design(
        self, state: LayoutState, prompt: str
    ) -> LayoutState:
        """Create the initial warehouse layout from a prompt."""
        self.reset_messages()
        tools_obj = WarehouseLayoutTools(state)
        tool_defs = WarehouseLayoutTools.get_tool_definitions()

        instruction = DESIGNER_INITIAL_INSTRUCTION.format(global_prompt=prompt)
        self.add_user_message(instruction)

        text, self._messages = await self._llm.run_agent_turn(
            system_prompt=self._system_prompt,
            messages=self._messages,
            tools=tool_defs,
            tool_dispatcher=tools_obj,
        )

        logger.info(f"Designer initial design complete: {text[:200]}")
        return tools_obj.state

    async def revise_design(
        self,
        state: LayoutState,
        scores: LayoutCritiqueScores,
        orchestrator_guidance: str,
    ) -> LayoutState:
        """Revise the layout based on Critic feedback."""
        tools_obj = WarehouseLayoutTools(state)
        tool_defs = WarehouseLayoutTools.get_tool_definitions()

        score_summary = scores.format_summary()
        critic_feedback = "\n".join(
            f"- {s.name}: {s.grade}/10 — {s.comment}" for s in scores.all_scores
        )

        instruction = DESIGNER_REVISION_INSTRUCTION.format(
            critic_feedback=critic_feedback,
            score_summary=score_summary,
            orchestrator_guidance=orchestrator_guidance,
        )
        self.add_user_message(instruction)

        text, self._messages = await self._llm.run_agent_turn(
            system_prompt=self._system_prompt,
            messages=self._messages,
            tools=tool_defs,
            tool_dispatcher=tools_obj,
        )

        logger.info(f"Designer revision complete: {text[:200]}")
        return tools_obj.state
