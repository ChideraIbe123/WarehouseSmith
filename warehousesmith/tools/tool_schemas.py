"""Pydantic models for tool inputs and outputs.

Used to validate LLM-generated tool arguments and auto-generate
JSON Schema for Claude API tool definitions.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from warehousesmith.models.adjacency import FlowDirection
from warehousesmith.models.geometry import CardinalDirection
from warehousesmith.models.zone import ZoneType


# ── Tool Inputs ──────────────────────────────────────────────────────


class ZoneSpecInput(BaseModel):
    """A single zone spec within the generate_zone_specs call."""

    zone_id: str = Field(..., description="Unique zone identifier, e.g., 'bulk_storage_1'")
    zone_type: ZoneType = Field(..., description="Functional zone type")
    width: float = Field(..., gt=0, description="X dimension in meters")
    depth: float = Field(..., gt=0, description="Y dimension in meters")
    ceiling_height: float | None = Field(
        default=None, description="Clear height in meters (uses zone type default if omitted)"
    )
    floor_load_capacity_kg_m2: float | None = Field(
        default=None, description="Max floor load kg/m2 (default 5000)"
    )
    temperature_range_c: tuple[float, float] | None = Field(
        default=None, description="Required temp range (min, max) Celsius"
    )
    description: str = Field(default="", description="Zone purpose description")
    required_adjacencies: list[str] = Field(
        default_factory=list, description="Zone IDs that MUST share an edge"
    )
    preferred_adjacencies: list[str] = Field(
        default_factory=list, description="Zone IDs that SHOULD be near"
    )


class ZoneSpecsInput(BaseModel):
    """Input for generate_zone_specs tool."""

    building_width: float = Field(
        ..., gt=0, description="Total building X dimension (meters)"
    )
    building_depth: float = Field(
        ..., gt=0, description="Total building Y dimension (meters)"
    )
    zones: list[ZoneSpecInput] = Field(
        ..., min_length=1, description="List of zone specifications"
    )


class DockDoorInput(BaseModel):
    """Input for add_dock_door tool."""

    zone_id: str = Field(..., description="Zone this door belongs to")
    edge: CardinalDirection = Field(..., description="Exterior wall edge")
    position_along_edge: float = Field(
        ..., ge=0, description="Offset from edge start in meters"
    )
    width: float = Field(default=3.6, gt=0, description="Door width (meters)")
    height: float = Field(default=4.2, gt=0, description="Door height (meters)")
    door_type: str = Field(default="roll_up", description="roll_up | sectional | drive_through")


class FlowConnectionInput(BaseModel):
    """Input for add_flow_connection tool."""

    zone_a_id: str = Field(..., description="Source zone ID")
    zone_b_id: str = Field(..., description="Destination zone ID")
    direction: FlowDirection = Field(default=FlowDirection.A_TO_B)
    flow_volume_per_hour: float = Field(
        default=1.0, gt=0, description="Relative throughput weight"
    )


# ── Tool Outputs ─────────────────────────────────────────────────────


class ValidationCheck(BaseModel):
    """A single validation check result."""

    name: str
    passed: bool
    message: str
    severity: str = Field(default="error", description="error | warning | info")


class ValidationResult(BaseModel):
    """Output from validate tool."""

    all_passed: bool
    checks: list[ValidationCheck] = Field(default_factory=list)


class ZoneSpecsResult(BaseModel):
    """Output from generate_zone_specs tool."""

    success: bool
    placed_zones: list[dict] = Field(default_factory=list)
    unplaced_zones: list[str] = Field(default_factory=list)
    ascii_layout: str = ""
    messages: list[str] = Field(default_factory=list)


class ResizeZoneResult(BaseModel):
    """Output from resize_zone tool."""

    success: bool
    zone_id: str
    new_width: float
    new_depth: float
    cascade_replaces: list[str] = Field(default_factory=list)
    messages: list[str] = Field(default_factory=list)


class AdjacencyResult(BaseModel):
    """Output from add_adjacency / remove_adjacency tools."""

    success: bool
    zone_a_id: str
    zone_b_id: str
    messages: list[str] = Field(default_factory=list)


class DockDoorResult(BaseModel):
    """Output from add_dock_door / remove_dock_door tools."""

    success: bool
    door_id: str = ""
    messages: list[str] = Field(default_factory=list)


class ColumnGridResult(BaseModel):
    """Output from set_column_grid tool."""

    success: bool
    spacing_x: float
    spacing_y: float
    aligned_zones: list[str] = Field(default_factory=list)
    misaligned_zones: list[str] = Field(default_factory=list)


class FlowConnectionResult(BaseModel):
    """Output from add_flow_connection tool."""

    success: bool
    messages: list[str] = Field(default_factory=list)
