"""Critic agent — evaluates warehouse layouts on 5 dimensions."""

from __future__ import annotations

import json
import logging

from warehousesmith.agents.base_agent import BaseAgent
from warehousesmith.agents.prompts.critic_prompts import (
    CRITIC_INSTRUCTION,
    CRITIC_SYSTEM_PROMPT,
)
from warehousesmith.models.layout_state import LayoutState
from warehousesmith.models.scoring import CategoryScore, LayoutCritiqueScores
from warehousesmith.tools.ascii_renderer import render_ascii
from warehousesmith.tools.warehouse_layout_tools import WarehouseLayoutTools
from warehousesmith.utils.llm_client import LLMClient

logger = logging.getLogger(__name__)


class CriticAgent(BaseAgent):
    """Critic agent that scores layouts on 5 warehouse-specific dimensions."""

    def __init__(self, llm_client: LLMClient) -> None:
        super().__init__(llm_client, CRITIC_SYSTEM_PROMPT)

    async def critique(
        self, state: LayoutState, global_prompt: str
    ) -> LayoutCritiqueScores:
        """Evaluate the current layout and return scores."""
        # Prepare context
        ascii_layout = render_ascii(state)
        layout_json = json.dumps(state.model_dump(), indent=2, default=str)

        # Run validation for context
        tools_obj = WarehouseLayoutTools(state)
        validation = tools_obj.validate()
        validation_summary = "\n".join(
            f"- [{c.severity.upper()}] {c.name}: {'PASS' if c.passed else 'FAIL'} — {c.message}"
            for c in validation.checks
        )

        instruction = CRITIC_INSTRUCTION.format(
            global_prompt=global_prompt,
            layout_state_json=layout_json[:4000],  # Truncate if very long
            ascii_layout=ascii_layout,
            validation_summary=validation_summary,
        )

        response = await self._llm.run_simple_prompt(
            system_prompt=self._system_prompt,
            user_message=instruction,
        )

        logger.info(f"Critic response: {response[:300]}")
        return self._parse_scores(response)

    def _parse_scores(self, response: str) -> LayoutCritiqueScores:
        """Parse the Critic's JSON response into LayoutCritiqueScores."""
        # Extract JSON from response (may be wrapped in markdown code blocks)
        json_str = response.strip()
        if "```json" in json_str:
            json_str = json_str.split("```json")[1].split("```")[0].strip()
        elif "```" in json_str:
            json_str = json_str.split("```")[1].split("```")[0].strip()

        try:
            data = json.loads(json_str)
            return LayoutCritiqueScores.model_validate(data)
        except (json.JSONDecodeError, Exception) as e:
            logger.warning(f"Failed to parse critic scores: {e}. Using defaults.")
            return LayoutCritiqueScores(
                spatial_flow=CategoryScore(name="spatial_flow", grade=5, comment="Parse error"),
                space_efficiency=CategoryScore(name="space_efficiency", grade=5, comment="Parse error"),
                safety_compliance=CategoryScore(name="safety_compliance", grade=5, comment="Parse error"),
                operational_logic=CategoryScore(name="operational_logic", grade=5, comment="Parse error"),
                prompt_fidelity=CategoryScore(name="prompt_fidelity", grade=5, comment="Parse error"),
            )
