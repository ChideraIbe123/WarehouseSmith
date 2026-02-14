"""Checkpoint management for rollback.

Dual-checkpoint pattern from SceneSmith: maintains N-1 and N states so the
orchestrator can revert to the state before score degradation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .scoring import LayoutCritiqueScores


@dataclass
class CheckpointEntry:
    """A single checkpoint snapshot."""

    state_dict: dict[str, Any]
    scores: LayoutCritiqueScores | None = None
    iteration: int = 0
    description: str = ""


@dataclass
class CheckpointState:
    """Dual-checkpoint manager (N-1 and N).

    When the current checkpoint shows score degradation, we revert to the
    previous checkpoint (the state BEFORE degradation).
    """

    previous: CheckpointEntry | None = None
    current: CheckpointEntry | None = None

    def update(self, entry: CheckpointEntry) -> None:
        """Advance: current becomes previous, new entry becomes current."""
        self.previous = self.current
        self.current = entry

    def rollback_target(self) -> CheckpointEntry | None:
        """Return the checkpoint to restore (N-1)."""
        return self.previous

    def has_previous(self) -> bool:
        return self.previous is not None
