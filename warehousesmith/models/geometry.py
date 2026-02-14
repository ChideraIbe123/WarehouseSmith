"""Axis-aligned geometry primitives for 2D warehouse layout.

Warehouses are rectangular — axis-aligned bounding boxes (AABBs) enable O(1)
overlap checks, trivial column grid snapping, and simple edge enumeration.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class CardinalDirection(str, Enum):
    """Edge directions for slot-based attachment."""

    NORTH = "north"  # +Y edge
    SOUTH = "south"  # -Y edge
    EAST = "east"  # +X edge
    WEST = "west"  # -X edge

    @property
    def opposite(self) -> CardinalDirection:
        return _OPPOSITES[self]


_OPPOSITES = {
    CardinalDirection.NORTH: CardinalDirection.SOUTH,
    CardinalDirection.SOUTH: CardinalDirection.NORTH,
    CardinalDirection.EAST: CardinalDirection.WEST,
    CardinalDirection.WEST: CardinalDirection.EAST,
}


class Point2D(BaseModel):
    """2D point in warehouse coordinate space (meters, origin at SW corner)."""

    x: float = Field(..., description="X coordinate in meters (east-west)")
    y: float = Field(..., description="Y coordinate in meters (north-south)")

    def manhattan_distance(self, other: Point2D) -> float:
        return abs(self.x - other.x) + abs(self.y - other.y)

    def euclidean_distance(self, other: Point2D) -> float:
        return ((self.x - other.x) ** 2 + (self.y - other.y) ** 2) ** 0.5


class BoundingBox2D(BaseModel):
    """Axis-aligned bounding box for a warehouse zone.

    Coordinate convention: origin at bottom-left (SW corner) of the
    overall warehouse footprint. All dimensions in meters.
    """

    x: float = Field(..., description="X position of SW corner")
    y: float = Field(..., description="Y position of SW corner")
    width: float = Field(..., gt=0, description="Extent along X axis (meters)")
    depth: float = Field(..., gt=0, description="Extent along Y axis (meters)")

    @property
    def x_max(self) -> float:
        return self.x + self.width

    @property
    def y_max(self) -> float:
        return self.y + self.depth

    @property
    def area(self) -> float:
        return self.width * self.depth

    @property
    def center(self) -> Point2D:
        return Point2D(x=self.x + self.width / 2, y=self.y + self.depth / 2)

    def overlaps(self, other: BoundingBox2D, tolerance: float = 0.01) -> bool:
        """Check if two AABBs overlap (excluding shared edges within tolerance)."""
        if self.x_max <= other.x + tolerance:
            return False
        if other.x_max <= self.x + tolerance:
            return False
        if self.y_max <= other.y + tolerance:
            return False
        if other.y_max <= self.y + tolerance:
            return False
        return True

    def contains_point(self, point: Point2D) -> bool:
        return self.x <= point.x <= self.x_max and self.y <= point.y <= self.y_max

    def contains_box(self, other: BoundingBox2D) -> bool:
        """Check if this box fully contains another."""
        return (
            self.x <= other.x
            and self.y <= other.y
            and self.x_max >= other.x_max
            and self.y_max >= other.y_max
        )

    def shared_edge_length(
        self, other: BoundingBox2D, tolerance: float = 0.05
    ) -> float:
        """Length of shared edge between two adjacent AABBs.

        Two boxes share an edge when one side of box A is collinear with one
        side of box B and their perpendicular extents overlap.
        """
        shared = 0.0

        # Check east edge of self vs west edge of other
        if abs(self.x_max - other.x) < tolerance:
            overlap_min = max(self.y, other.y)
            overlap_max = min(self.y_max, other.y_max)
            if overlap_max > overlap_min:
                shared = max(shared, overlap_max - overlap_min)

        # Check west edge of self vs east edge of other
        if abs(self.x - other.x_max) < tolerance:
            overlap_min = max(self.y, other.y)
            overlap_max = min(self.y_max, other.y_max)
            if overlap_max > overlap_min:
                shared = max(shared, overlap_max - overlap_min)

        # Check north edge of self vs south edge of other
        if abs(self.y_max - other.y) < tolerance:
            overlap_min = max(self.x, other.x)
            overlap_max = min(self.x_max, other.x_max)
            if overlap_max > overlap_min:
                shared = max(shared, overlap_max - overlap_min)

        # Check south edge of self vs north edge of other
        if abs(self.y - other.y_max) < tolerance:
            overlap_min = max(self.x, other.x)
            overlap_max = min(self.x_max, other.x_max)
            if overlap_max > overlap_min:
                shared = max(shared, overlap_max - overlap_min)

        return shared

    def edges(self, zone_id: str = "") -> list[Edge]:
        """Return all four edges of this bounding box."""
        return [
            Edge(
                start=Point2D(x=self.x, y=self.y_max),
                end=Point2D(x=self.x_max, y=self.y_max),
                direction=CardinalDirection.NORTH,
                zone_id=zone_id,
            ),
            Edge(
                start=Point2D(x=self.x, y=self.y),
                end=Point2D(x=self.x_max, y=self.y),
                direction=CardinalDirection.SOUTH,
                zone_id=zone_id,
            ),
            Edge(
                start=Point2D(x=self.x_max, y=self.y),
                end=Point2D(x=self.x_max, y=self.y_max),
                direction=CardinalDirection.EAST,
                zone_id=zone_id,
            ),
            Edge(
                start=Point2D(x=self.x, y=self.y),
                end=Point2D(x=self.x, y=self.y_max),
                direction=CardinalDirection.WEST,
                zone_id=zone_id,
            ),
        ]

    def snap_to_grid(
        self, grid_spacing_x: float, grid_spacing_y: float
    ) -> BoundingBox2D:
        """Snap corners to nearest column grid intersection.

        Snaps the SW corner to the nearest grid point and adjusts width/depth
        to snap the NE corner to the nearest grid point, preserving minimum
        dimensions.
        """
        def snap(val: float, spacing: float) -> float:
            return round(val / spacing) * spacing

        snapped_x = snap(self.x, grid_spacing_x)
        snapped_y = snap(self.y, grid_spacing_y)
        snapped_x_max = snap(self.x_max, grid_spacing_x)
        snapped_y_max = snap(self.y_max, grid_spacing_y)

        # Ensure minimum 1 grid cell
        if snapped_x_max <= snapped_x:
            snapped_x_max = snapped_x + grid_spacing_x
        if snapped_y_max <= snapped_y:
            snapped_y_max = snapped_y + grid_spacing_y

        return BoundingBox2D(
            x=snapped_x,
            y=snapped_y,
            width=snapped_x_max - snapped_x,
            depth=snapped_y_max - snapped_y,
        )

    def get_edge_direction_to(
        self, other: BoundingBox2D, tolerance: float = 0.05
    ) -> CardinalDirection | None:
        """Determine which edge of self faces other, if they share an edge."""
        if abs(self.x_max - other.x) < tolerance:
            return CardinalDirection.EAST
        if abs(self.x - other.x_max) < tolerance:
            return CardinalDirection.WEST
        if abs(self.y_max - other.y) < tolerance:
            return CardinalDirection.NORTH
        if abs(self.y - other.y_max) < tolerance:
            return CardinalDirection.SOUTH
        return None


class Edge(BaseModel):
    """A directed edge segment along one side of a zone's bounding box."""

    start: Point2D
    end: Point2D
    direction: CardinalDirection
    zone_id: str = Field(default="", description="Zone that owns this edge")

    @property
    def length(self) -> float:
        dx = self.end.x - self.start.x
        dy = self.end.y - self.start.y
        return (dx**2 + dy**2) ** 0.5

    @property
    def midpoint(self) -> Point2D:
        return Point2D(
            x=(self.start.x + self.end.x) / 2,
            y=(self.start.y + self.end.y) / 2,
        )
