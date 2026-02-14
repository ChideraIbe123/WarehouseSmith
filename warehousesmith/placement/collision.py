"""AABB overlap detection and containment checks for zone placement."""

from __future__ import annotations

from warehousesmith.models.geometry import BoundingBox2D


def has_overlap(
    candidate: BoundingBox2D,
    placed_boxes: list[BoundingBox2D],
    tolerance: float = 0.01,
) -> bool:
    """Check if candidate overlaps any placed box."""
    return any(candidate.overlaps(box, tolerance) for box in placed_boxes)


def is_within_footprint(
    candidate: BoundingBox2D,
    footprint: BoundingBox2D,
    tolerance: float = 0.01,
) -> bool:
    """Check if candidate is fully within the building footprint."""
    return (
        candidate.x >= footprint.x - tolerance
        and candidate.y >= footprint.y - tolerance
        and candidate.x_max <= footprint.x_max + tolerance
        and candidate.y_max <= footprint.y_max + tolerance
    )
