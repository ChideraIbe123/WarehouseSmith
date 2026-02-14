"""Adjacency and flow connection models.

Warehouse zones have hard adjacency (must share an edge), soft preferred
adjacency (should be close), prohibited adjacency (must NOT be adjacent),
and directional material flow connections.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class ConnectionStrength(str, Enum):
    REQUIRED = "required"
    PREFERRED = "preferred"
    PROHIBITED = "prohibited"


class AdjacencyConstraint(BaseModel):
    """Constraint between two zones regarding their spatial relationship."""

    zone_a_id: str
    zone_b_id: str
    strength: ConnectionStrength
    reason: str = Field(default="", description="Why this constraint exists")


class FlowDirection(str, Enum):
    A_TO_B = "a_to_b"
    B_TO_A = "b_to_a"
    BIDIRECTIONAL = "bidirectional"


class FlowConnection(BaseModel):
    """Material flow path between two zones. Used for linear flow scoring.

    flow_volume_per_hour is a relative weight — higher values mean the
    travel distance between these zones matters more in scoring.
    """

    zone_a_id: str
    zone_b_id: str
    direction: FlowDirection = FlowDirection.A_TO_B
    flow_volume_per_hour: float = Field(
        default=1.0,
        gt=0,
        description="Relative throughput weight (higher = more important to minimize distance)",
    )
