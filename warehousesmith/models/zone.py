"""Warehouse zone type definitions and specifications.

Adapts SceneSmith's RoomSpec for industrial warehouse zones. Zones are
open-plan functional areas — no walls between them — delineated by floor
markings, racking, and equipment.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from .geometry import BoundingBox2D, CardinalDirection


class ZoneType(str, Enum):
    """Warehouse functional zone types.

    Anchor zones have no mandatory adjacency and are placed first.
    Connector zones must touch specific neighbors and are placed after.
    """

    # Anchor zones
    LOADING_DOCK = "loading_dock"
    OFFICE_ADMIN = "office_admin"
    COLD_STORAGE = "cold_storage"
    HAZMAT_STORAGE = "hazmat_storage"

    # Connector zones
    RECEIVING_STAGING = "receiving_staging"
    BULK_STORAGE = "bulk_storage"
    PICK_PACK = "pick_pack"
    SHIPPING_OUTBOUND = "shipping_outbound"
    CROSS_DOCKING = "cross_docking"
    MAIN_AISLE = "main_aisle"

    @property
    def is_anchor(self) -> bool:
        return self in {
            ZoneType.LOADING_DOCK,
            ZoneType.OFFICE_ADMIN,
            ZoneType.COLD_STORAGE,
            ZoneType.HAZMAT_STORAGE,
        }

    @property
    def must_be_exterior(self) -> bool:
        return self in {ZoneType.LOADING_DOCK, ZoneType.SHIPPING_OUTBOUND}

    @property
    def default_ceiling_height_m(self) -> float:
        defaults = {
            ZoneType.LOADING_DOCK: 5.0,
            ZoneType.RECEIVING_STAGING: 6.0,
            ZoneType.BULK_STORAGE: 12.0,
            ZoneType.PICK_PACK: 4.5,
            ZoneType.SHIPPING_OUTBOUND: 5.0,
            ZoneType.CROSS_DOCKING: 6.0,
            ZoneType.COLD_STORAGE: 8.0,
            ZoneType.HAZMAT_STORAGE: 6.0,
            ZoneType.OFFICE_ADMIN: 3.0,
            ZoneType.MAIN_AISLE: 6.0,
        }
        return defaults.get(self, 6.0)


class ZoneSpec(BaseModel):
    """Specification for a single warehouse zone (analogous to SceneSmith RoomSpec)."""

    zone_id: str = Field(..., description="Unique identifier, e.g., 'bulk_storage_1'")
    zone_type: ZoneType
    width: float = Field(..., gt=0, description="X dimension in meters")
    depth: float = Field(..., gt=0, description="Y dimension in meters")
    ceiling_height: float = Field(..., gt=0, description="Clear height in meters")
    floor_load_capacity_kg_m2: float = Field(
        default=5000.0,
        gt=0,
        description="Maximum floor load in kg per square meter",
    )
    temperature_range_c: tuple[float, float] | None = Field(
        default=None,
        description="Required temperature range (min, max) in Celsius, None = ambient",
    )
    description: str = Field(
        default="", description="Natural language description of zone purpose"
    )
    required_adjacencies: list[str] = Field(
        default_factory=list,
        description="Zone IDs that this zone MUST share an edge with",
    )
    preferred_adjacencies: list[str] = Field(
        default_factory=list,
        description="Zone IDs that this zone SHOULD be near (soft constraint)",
    )


class PlacedZone(BaseModel):
    """A zone that has been assigned a position in the layout."""

    spec: ZoneSpec
    bbox: BoundingBox2D
    is_exterior: bool = Field(
        default=False, description="Whether any edge touches the building perimeter"
    )
    exterior_edges: list[CardinalDirection] = Field(
        default_factory=list,
        description="Which edges are on the building perimeter",
    )
    column_grid_aligned: bool = Field(
        default=False,
        description="Whether corners align with the structural column grid",
    )
