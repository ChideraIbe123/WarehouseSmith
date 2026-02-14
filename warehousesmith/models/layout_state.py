"""Complete warehouse layout state.

Central mutable state object that tools, search engine, validation,
and checkpoints all operate on.
"""

from __future__ import annotations

from pydantic import BaseModel, Field, computed_field

from .adjacency import AdjacencyConstraint, ConnectionStrength, FlowConnection
from .geometry import BoundingBox2D, CardinalDirection, Point2D
from .zone import PlacedZone, ZoneSpec, ZoneType


class ColumnGrid(BaseModel):
    """Structural column grid specification.

    Warehouses have a regular grid of load-bearing columns. Zone boundaries
    should align with grid lines where possible.
    """

    spacing_x: float = Field(
        default=12.0, gt=0, description="Column spacing along X (meters)"
    )
    spacing_y: float = Field(
        default=12.0, gt=0, description="Column spacing along Y (meters)"
    )
    origin: Point2D = Field(default_factory=lambda: Point2D(x=0, y=0))

    def nearest_grid_point(self, point: Point2D) -> Point2D:
        return Point2D(
            x=round((point.x - self.origin.x) / self.spacing_x) * self.spacing_x
            + self.origin.x,
            y=round((point.y - self.origin.y) / self.spacing_y) * self.spacing_y
            + self.origin.y,
        )

    def is_aligned(self, bbox: BoundingBox2D, tolerance: float = 0.5) -> bool:
        """Check if all four corners are within tolerance of grid lines."""
        for px, py in [
            (bbox.x, bbox.y),
            (bbox.x_max, bbox.y),
            (bbox.x, bbox.y_max),
            (bbox.x_max, bbox.y_max),
        ]:
            snapped = self.nearest_grid_point(Point2D(x=px, y=py))
            if abs(px - snapped.x) > tolerance or abs(py - snapped.y) > tolerance:
                return False
        return True


class DockDoor(BaseModel):
    """A truck dock door on an exterior wall."""

    door_id: str
    zone_id: str = Field(..., description="Zone this door belongs to")
    edge: CardinalDirection = Field(..., description="Which exterior wall")
    position_along_edge: float = Field(
        ..., ge=0.0, description="Offset from edge start in meters"
    )
    width: float = Field(default=3.6, gt=0, description="Door width (meters)")
    height: float = Field(default=4.2, gt=0, description="Door height (meters)")
    door_type: str = Field(
        default="roll_up", description="roll_up | sectional | drive_through"
    )


class LayoutState(BaseModel):
    """Complete mutable state of the warehouse layout.

    Serialized for checkpoints and restored on rollback.
    All tools operate on this state.
    """

    building_footprint: BoundingBox2D = Field(
        ..., description="Overall building bounding box"
    )
    column_grid: ColumnGrid = Field(default_factory=ColumnGrid)

    zone_specs: dict[str, ZoneSpec] = Field(
        default_factory=dict, description="All zone specs keyed by zone_id"
    )
    placed_zones: dict[str, PlacedZone] = Field(
        default_factory=dict, description="Positioned zones keyed by zone_id"
    )

    adjacency_constraints: list[AdjacencyConstraint] = Field(default_factory=list)
    flow_connections: list[FlowConnection] = Field(default_factory=list)
    dock_doors: list[DockDoor] = Field(default_factory=list)

    global_prompt: str = Field(default="", description="Original user prompt")
    iteration_count: int = Field(default=0)

    @computed_field
    @property
    def total_zone_area(self) -> float:
        return sum(pz.bbox.area for pz in self.placed_zones.values())

    @computed_field
    @property
    def space_utilization(self) -> float:
        if self.building_footprint.area == 0:
            return 0.0
        return self.total_zone_area / self.building_footprint.area

    def to_checkpoint_dict(self) -> dict:
        return self.model_dump()

    @classmethod
    def from_checkpoint_dict(cls, data: dict) -> LayoutState:
        return cls.model_validate(data)

    def get_unplaced_zones(self) -> list[ZoneSpec]:
        return [
            spec
            for zid, spec in self.zone_specs.items()
            if zid not in self.placed_zones
        ]

    def get_exterior_edges(
        self, bbox: BoundingBox2D, tolerance: float = 0.05
    ) -> list[CardinalDirection]:
        """Determine which edges of a bbox touch the building perimeter."""
        edges: list[CardinalDirection] = []
        fp = self.building_footprint
        if abs(bbox.y_max - fp.y_max) < tolerance:
            edges.append(CardinalDirection.NORTH)
        if abs(bbox.y - fp.y) < tolerance:
            edges.append(CardinalDirection.SOUTH)
        if abs(bbox.x_max - fp.x_max) < tolerance:
            edges.append(CardinalDirection.EAST)
        if abs(bbox.x - fp.x) < tolerance:
            edges.append(CardinalDirection.WEST)
        return edges

    def is_on_exterior(self, bbox: BoundingBox2D, tolerance: float = 0.05) -> bool:
        return len(self.get_exterior_edges(bbox, tolerance)) > 0

    def get_adjacent_zone_ids(
        self, zone_id: str, min_shared_edge: float = 3.0
    ) -> list[str]:
        """Return IDs of zones sharing an edge with the given zone."""
        if zone_id not in self.placed_zones:
            return []
        target = self.placed_zones[zone_id].bbox
        return [
            zid
            for zid, pz in self.placed_zones.items()
            if zid != zone_id
            and target.shared_edge_length(pz.bbox) >= min_shared_edge
        ]

    def get_required_adjacencies_for(self, zone_id: str) -> list[str]:
        """Get zone IDs that zone_id is required to be adjacent to."""
        result: list[str] = []
        for c in self.adjacency_constraints:
            if c.strength != ConnectionStrength.REQUIRED:
                continue
            if c.zone_a_id == zone_id:
                result.append(c.zone_b_id)
            elif c.zone_b_id == zone_id:
                result.append(c.zone_a_id)
        return result

    def get_flow_connections_for(self, zone_id: str) -> list[FlowConnection]:
        """Get flow connections involving this zone."""
        return [
            fc
            for fc in self.flow_connections
            if fc.zone_a_id == zone_id or fc.zone_b_id == zone_id
        ]
