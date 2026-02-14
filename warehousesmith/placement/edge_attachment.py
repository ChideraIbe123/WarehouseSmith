"""Candidate position generation via edge attachment.

When placing a new zone, enumerate exposed edges of placed zones and generate
candidate positions where the new zone snaps to an existing edge.
"""

from __future__ import annotations

from dataclasses import dataclass

from warehousesmith.models.geometry import BoundingBox2D, CardinalDirection, Edge
from warehousesmith.models.layout_state import LayoutState
from warehousesmith.models.zone import ZoneSpec

MIN_SHARED_EDGE_M = 3.0


@dataclass
class AttachmentSlot:
    """A candidate attachment point on an existing zone's edge."""

    anchor_zone_id: str
    anchor_edge: Edge
    direction: CardinalDirection
    anchor_bbox: BoundingBox2D
    is_exterior_slot: bool = False


def enumerate_attachment_slots(
    state: LayoutState,
    new_zone_spec: ZoneSpec,
) -> list[AttachmentSlot]:
    """Find all valid edges where new_zone could attach.

    For exterior-required zones, also generates slots on the building perimeter.
    """
    slots: list[AttachmentSlot] = []

    # Slots on placed zones
    for zid, placed in state.placed_zones.items():
        for edge in placed.bbox.edges(zone_id=zid):
            slots.append(
                AttachmentSlot(
                    anchor_zone_id=zid,
                    anchor_edge=edge,
                    direction=edge.direction,
                    anchor_bbox=placed.bbox,
                )
            )

    # Exterior perimeter slots for zones that must be on the exterior
    if new_zone_spec.zone_type.must_be_exterior or not state.placed_zones:
        fp = state.building_footprint
        for edge in fp.edges(zone_id="__building__"):
            slots.append(
                AttachmentSlot(
                    anchor_zone_id="__building__",
                    anchor_edge=edge,
                    direction=edge.direction,
                    anchor_bbox=fp,
                    is_exterior_slot=True,
                )
            )

    # Prioritize: required adjacencies first, then preferred, then others
    required = set(new_zone_spec.required_adjacencies)
    preferred = set(new_zone_spec.preferred_adjacencies)

    def slot_priority(slot: AttachmentSlot) -> int:
        if slot.anchor_zone_id in required:
            return 0
        if slot.is_exterior_slot and new_zone_spec.zone_type.must_be_exterior:
            return 0
        if slot.anchor_zone_id in preferred:
            return 1
        return 2

    slots.sort(key=slot_priority)
    return slots


def generate_candidate_positions(
    slot: AttachmentSlot,
    new_zone_spec: ZoneSpec,
    state: LayoutState,
    num_samples: int = 11,
) -> list[BoundingBox2D]:
    """Generate candidate bounding boxes for a zone attached to a slot.

    For each slot edge, generate num_samples evenly-spaced positions along
    the valid attachment range. Also tries both orientations (width x depth
    and depth x width).
    """
    candidates: list[BoundingBox2D] = []
    dims_to_try = [(new_zone_spec.width, new_zone_spec.depth)]
    if abs(new_zone_spec.width - new_zone_spec.depth) > 0.01:
        dims_to_try.append((new_zone_spec.depth, new_zone_spec.width))

    for w, d in dims_to_try:
        positions = _generate_positions_for_edge(
            slot, w, d, state, num_samples
        )
        candidates.extend(positions)

    return candidates


def _generate_positions_for_edge(
    slot: AttachmentSlot,
    zone_width: float,
    zone_depth: float,
    state: LayoutState,
    num_samples: int,
) -> list[BoundingBox2D]:
    """Generate positions by snapping zone to a specific edge."""
    positions: list[BoundingBox2D] = []
    edge = slot.anchor_edge
    anchor = slot.anchor_bbox
    direction = slot.direction

    if slot.is_exterior_slot:
        # Snap to the interior side of the building perimeter edge
        return _generate_exterior_positions(
            edge, direction, zone_width, zone_depth, state, num_samples
        )

    # Place new zone on the outward side of the anchor's edge
    if direction == CardinalDirection.NORTH:
        # Anchor's north edge: new zone goes above
        y = anchor.y_max
        x_min = anchor.x - zone_width + MIN_SHARED_EDGE_M
        x_max = anchor.x_max - MIN_SHARED_EDGE_M
        if x_max < x_min:
            return []
        for i in range(num_samples):
            t = i / max(num_samples - 1, 1)
            x = x_min + t * (x_max - x_min)
            positions.append(
                BoundingBox2D(x=x, y=y, width=zone_width, depth=zone_depth)
            )

    elif direction == CardinalDirection.SOUTH:
        # Anchor's south edge: new zone goes below
        y = anchor.y - zone_depth
        x_min = anchor.x - zone_width + MIN_SHARED_EDGE_M
        x_max = anchor.x_max - MIN_SHARED_EDGE_M
        if x_max < x_min:
            return []
        for i in range(num_samples):
            t = i / max(num_samples - 1, 1)
            x = x_min + t * (x_max - x_min)
            positions.append(
                BoundingBox2D(x=x, y=y, width=zone_width, depth=zone_depth)
            )

    elif direction == CardinalDirection.EAST:
        # Anchor's east edge: new zone goes to the right
        x = anchor.x_max
        y_min = anchor.y - zone_depth + MIN_SHARED_EDGE_M
        y_max = anchor.y_max - MIN_SHARED_EDGE_M
        if y_max < y_min:
            return []
        for i in range(num_samples):
            t = i / max(num_samples - 1, 1)
            y = y_min + t * (y_max - y_min)
            positions.append(
                BoundingBox2D(x=x, y=y, width=zone_width, depth=zone_depth)
            )

    elif direction == CardinalDirection.WEST:
        # Anchor's west edge: new zone goes to the left
        x = anchor.x - zone_width
        y_min = anchor.y - zone_depth + MIN_SHARED_EDGE_M
        y_max = anchor.y_max - MIN_SHARED_EDGE_M
        if y_max < y_min:
            return []
        for i in range(num_samples):
            t = i / max(num_samples - 1, 1)
            y = y_min + t * (y_max - y_min)
            positions.append(
                BoundingBox2D(x=x, y=y, width=zone_width, depth=zone_depth)
            )

    return positions


def _generate_exterior_positions(
    edge: Edge,
    direction: CardinalDirection,
    zone_width: float,
    zone_depth: float,
    state: LayoutState,
    num_samples: int,
) -> list[BoundingBox2D]:
    """Generate positions along a building perimeter edge (interior side)."""
    positions: list[BoundingBox2D] = []
    fp = state.building_footprint

    if direction == CardinalDirection.NORTH:
        # Building's north edge: zone goes inside (below the edge)
        y = fp.y_max - zone_depth
        x_min = fp.x
        x_max = fp.x_max - zone_width
        if x_max < x_min:
            return []
        for i in range(num_samples):
            t = i / max(num_samples - 1, 1)
            x = x_min + t * (x_max - x_min)
            positions.append(
                BoundingBox2D(x=x, y=y, width=zone_width, depth=zone_depth)
            )

    elif direction == CardinalDirection.SOUTH:
        # Building's south edge: zone goes inside (above the edge)
        y = fp.y
        x_min = fp.x
        x_max = fp.x_max - zone_width
        if x_max < x_min:
            return []
        for i in range(num_samples):
            t = i / max(num_samples - 1, 1)
            x = x_min + t * (x_max - x_min)
            positions.append(
                BoundingBox2D(x=x, y=y, width=zone_width, depth=zone_depth)
            )

    elif direction == CardinalDirection.EAST:
        # Building's east edge: zone goes inside (to the left)
        x = fp.x_max - zone_width
        y_min = fp.y
        y_max = fp.y_max - zone_depth
        if y_max < y_min:
            return []
        for i in range(num_samples):
            t = i / max(num_samples - 1, 1)
            y = y_min + t * (y_max - y_min)
            positions.append(
                BoundingBox2D(x=x, y=y, width=zone_width, depth=zone_depth)
            )

    elif direction == CardinalDirection.WEST:
        # Building's west edge: zone goes inside (to the right)
        x = fp.x
        y_min = fp.y
        y_max = fp.y_max - zone_depth
        if y_max < y_min:
            return []
        for i in range(num_samples):
            t = i / max(num_samples - 1, 1)
            y = y_min + t * (y_max - y_min)
            positions.append(
                BoundingBox2D(x=x, y=y, width=zone_width, depth=zone_depth)
            )

    return positions
