"""Critic scoring models adapted from SceneSmith's CritiqueWithScores.

Five warehouse-specific dimensions, each 0-10. Max total = 50.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class CategoryScore(BaseModel):
    """A single scored dimension with justification."""

    name: str
    grade: int = Field(
        ..., ge=0, le=10, description="Score from 0 (worst) to 10 (best)"
    )
    comment: str = Field(default="", description="Written justification for the grade")


class LayoutCritiqueScores(BaseModel):
    """Complete critique output from the Critic agent."""

    spatial_flow: CategoryScore = Field(
        ...,
        description="How well zone arrangement supports linear material flow",
    )
    space_efficiency: CategoryScore = Field(
        ...,
        description="Effective utilization of building footprint",
    )
    safety_compliance: CategoryScore = Field(
        ...,
        description="Fire egress, hazmat separation, aisle widths",
    )
    operational_logic: CategoryScore = Field(
        ...,
        description="Logical process sequence from receiving to shipping",
    )
    prompt_fidelity: CategoryScore = Field(
        ...,
        description="How faithfully the layout matches the user's prompt",
    )

    @property
    def total_score(self) -> int:
        return sum(s.grade for s in self.all_scores)

    @property
    def all_scores(self) -> list[CategoryScore]:
        return [
            self.spatial_flow,
            self.space_efficiency,
            self.safety_compliance,
            self.operational_logic,
            self.prompt_fidelity,
        ]

    def compute_deltas(self, previous: LayoutCritiqueScores) -> dict[str, int]:
        """Per-category score changes from previous iteration."""
        return {
            curr.name: curr.grade - prev.grade
            for curr, prev in zip(self.all_scores, previous.all_scores)
        }

    def format_summary(
        self, previous: LayoutCritiqueScores | None = None
    ) -> str:
        """Human-readable scoring summary with optional deltas."""
        lines = [f"Total: {self.total_score}/50"]
        for score in self.all_scores:
            line = f"  {score.name}: {score.grade}/10"
            if previous:
                deltas = self.compute_deltas(previous)
                delta = deltas.get(score.name, 0)
                if delta > 0:
                    line += f" (+{delta})"
                elif delta < 0:
                    line += f" ({delta})"
            if score.comment:
                line += f" - {score.comment}"
            lines.append(line)
        return "\n".join(lines)
