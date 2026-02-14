"""Orchestrator — manages the Designer-Critic iteration loop with checkpoint rollback."""

from __future__ import annotations

import logging

from warehousesmith.agents.critic import CriticAgent
from warehousesmith.agents.designer import DesignerAgent
from warehousesmith.models.checkpoint import CheckpointEntry, CheckpointState
from warehousesmith.models.geometry import BoundingBox2D
from warehousesmith.models.layout_state import LayoutState
from warehousesmith.models.scoring import LayoutCritiqueScores
from warehousesmith.utils.config import OrchestratorConfig

logger = logging.getLogger(__name__)


class Orchestrator:
    """Manages the Designer-Critic iteration loop with dual-checkpoint rollback."""

    def __init__(
        self,
        config: OrchestratorConfig,
        designer: DesignerAgent,
        critic: CriticAgent,
    ) -> None:
        self._config = config
        self._designer = designer
        self._critic = critic
        self._checkpoint = CheckpointState()
        self._iteration = 0
        self._stagnation_count = 0
        self._best_score = 0
        self._best_state: LayoutState | None = None

    async def run(
        self,
        prompt: str,
        building_width: float = 100.0,
        building_depth: float = 80.0,
    ) -> LayoutState:
        """Execute the complete design-critique loop.

        Args:
            prompt: User's warehouse description.
            building_width: Building X dimension (meters).
            building_depth: Building Y dimension (meters).

        Returns:
            Final optimized LayoutState.
        """
        state = LayoutState(
            building_footprint=BoundingBox2D(
                x=0, y=0, width=building_width, depth=building_depth
            ),
            global_prompt=prompt,
        )

        # Phase 1: Initial design
        logger.info("Phase 1: Requesting initial design from Designer")
        state = await self._designer.create_initial_design(state, prompt)

        # Phase 2: Initial critique
        logger.info("Phase 2: Requesting initial critique from Critic")
        scores = await self._critic.critique(state, prompt)
        self._update_checkpoint(state, scores)
        self._best_score = scores.total_score
        self._best_state = state.model_copy(deep=True)

        logger.info(f"Initial scores: {scores.total_score}/50")
        logger.info(scores.format_summary())

        # Phase 3: Iterative refinement
        while not self._should_terminate(scores):
            self._iteration += 1
            logger.info(
                f"--- Iteration {self._iteration}/{self._config.max_iterations} "
                f"| Score: {scores.total_score}/50 ---"
            )

            # Check for score degradation -> rollback
            if self._should_rollback(scores):
                logger.info("Score degradation detected — rolling back to N-1 checkpoint")
                state = self._rollback()
                if self._checkpoint.current and self._checkpoint.current.scores:
                    scores = self._checkpoint.current.scores
                guidance = self._generate_alternative_guidance(scores)
            else:
                guidance = self._generate_improvement_guidance(scores)

            # Request targeted revision
            state = await self._designer.revise_design(state, scores, guidance)
            scores = await self._critic.critique(state, prompt)
            self._update_checkpoint(state, scores)

            logger.info(f"Iteration {self._iteration} scores: {scores.total_score}/50")
            logger.info(scores.format_summary())

            # Track best
            if scores.total_score > self._best_score:
                self._best_score = scores.total_score
                self._best_state = state.model_copy(deep=True)
                self._stagnation_count = 0
            else:
                self._stagnation_count += 1

        logger.info(
            f"Layout generation complete. Best score: {self._best_score}/50 "
            f"after {self._iteration} iterations"
        )
        return self._best_state or state

    def _should_terminate(self, scores: LayoutCritiqueScores) -> bool:
        if scores.total_score >= self._config.score_threshold:
            logger.info(f"Score threshold met: {scores.total_score}>={self._config.score_threshold}")
            return True
        if self._iteration >= self._config.max_iterations:
            logger.info(f"Max iterations reached: {self._iteration}")
            return True
        if self._stagnation_count >= self._config.stagnation_limit:
            logger.info(f"Stagnation: {self._stagnation_count} iterations without improvement")
            return True
        if all(
            s.grade >= self._config.all_good_enough_threshold
            for s in scores.all_scores
        ):
            logger.info("All categories above good-enough threshold")
            return True
        return False

    def _should_rollback(self, current_scores: LayoutCritiqueScores) -> bool:
        if not self._checkpoint.has_previous() or self._checkpoint.current is None:
            return False
        prev_scores = self._checkpoint.current.scores
        if prev_scores is None:
            return False

        deltas = current_scores.compute_deltas(prev_scores)

        if any(d <= -self._config.single_drop_threshold for d in deltas.values()):
            return True
        if (
            current_scores.total_score
            <= prev_scores.total_score - self._config.total_drop_threshold
        ):
            return True
        return False

    def _rollback(self) -> LayoutState:
        target = self._checkpoint.rollback_target()
        if target is None:
            raise RuntimeError("No previous checkpoint available for rollback")
        return LayoutState.from_checkpoint_dict(target.state_dict)

    def _update_checkpoint(
        self, state: LayoutState, scores: LayoutCritiqueScores
    ) -> None:
        entry = CheckpointEntry(
            state_dict=state.to_checkpoint_dict(),
            scores=scores,
            iteration=self._iteration,
        )
        self._checkpoint.update(entry)

    def _generate_improvement_guidance(
        self, scores: LayoutCritiqueScores
    ) -> str:
        weakest = min(scores.all_scores, key=lambda s: s.grade)
        return (
            f"Focus on improving '{weakest.name}' (currently {weakest.grade}/10). "
            f"Critic feedback: {weakest.comment}"
        )

    def _generate_alternative_guidance(
        self, scores: LayoutCritiqueScores
    ) -> str:
        return (
            "The previous change degraded the layout. The state has been rolled back. "
            "Try a DIFFERENT approach to address the Critic's feedback. "
            "Do NOT repeat the same changes."
        )
