"""Placement scoring functions.

Replaces SceneSmith's compactness metric with linear flow scoring.
Warehouses optimize for minimum forklift travel distance along the
process flow (receiving -> storage -> picking -> shipping).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from warehousesmith.models.adjacency import ConnectionStrength, FlowConnection
from warehousesmith.models.geometry import BoundingBox2D
from warehousesmith.models.layout_state import LayoutState
from warehousesmith.models.zone import ZoneSpec


@dataclass
class ScoringWeights:
    """Configurable weights for the scoring function components."""

    base_score: float = 100.0
    required_adjacency_bonus: float = 50.0
    reverse_adjacency_bonus: float = 75.0
    preferred_adjacency_bonus: float = 25.0
    exterior_compliance_bonus: float = 40.0
    flow_distance_penalty_per_m: float = 1.5
    column_grid_alignment_bonus: float = 15.0
    prohibited_adjacency_penalty: float = -10000.0


def score_local_placement(
    candidate_bbox: BoundingBox2D,
    zone_spec: ZoneSpec,
    state: LayoutState,
    weights: ScoringWeights | None = None,
) -> float:
    """Score a single candidate position for a zone.

    Returns 0 for invalid placements (overlaps or out of bounds).
    """
    if weights is None:
        weights = ScoringWeights()

    from warehousesmith.placement.collision import has_overlap, is_within_footprint

    # Hard constraint: must be within building
    if not is_within_footprint(candidate_bbox, state.building_footprint):
        return 0.0

    # Hard constraint: no overlaps
    placed_boxes = [pz.bbox for pz in state.placed_zones.values()]
    if has_overlap(candidate_bbox, placed_boxes):
        return 0.0

    score = weights.base_score

    # Required adjacency bonus
    for req_id in zone_spec.required_adjacencies:
        if req_id in state.placed_zones:
            shared = candidate_bbox.shared_edge_length(
                state.placed_zones[req_id].bbox
            )
            if shared >= 3.0:
                score += weights.required_adjacency_bonus

    # Also check AdjacencyConstraint objects
    for constraint in state.adjacency_constraints:
        other_id = None
        if constraint.zone_a_id == zone_spec.zone_id:
            other_id = constraint.zone_b_id
        elif constraint.zone_b_id == zone_spec.zone_id:
            other_id = constraint.zone_a_id
        else:
            continue

        if other_id not in state.placed_zones:
            continue

        shared = candidate_bbox.shared_edge_length(
            state.placed_zones[other_id].bbox
        )

        if constraint.strength == ConnectionStrength.REQUIRED and shared >= 3.0:
            score += weights.required_adjacency_bonus
        elif constraint.strength == ConnectionStrength.PREFERRED and shared >= 3.0:
            score += weights.preferred_adjacency_bonus
        elif constraint.strength == ConnectionStrength.PROHIBITED and shared >= 0.01:
            return 0.0  # Hard constraint violation

    # Reverse adjacency bonus: placed zones that require this zone
    for zid, placed in state.placed_zones.items():
        if zone_spec.zone_id in placed.spec.required_adjacencies:
            shared = candidate_bbox.shared_edge_length(placed.bbox)
            if shared >= 3.0:
                score += weights.reverse_adjacency_bonus

    # Exterior compliance bonus
    if zone_spec.zone_type.must_be_exterior:
        if state.is_on_exterior(candidate_bbox):
            score += weights.exterior_compliance_bonus
        else:
            # Exterior-required zone not on exterior — strong penalty
            score -= weights.exterior_compliance_bonus * 2

    # Flow-weighted distance penalty (Manhattan)
    candidate_center = candidate_bbox.center
    for fc in state.flow_connections:
        other_id = None
        if fc.zone_a_id == zone_spec.zone_id:
            other_id = fc.zone_b_id
        elif fc.zone_b_id == zone_spec.zone_id:
            other_id = fc.zone_a_id
        else:
            continue

        if other_id in state.placed_zones:
            other_center = state.placed_zones[other_id].bbox.center
            dist = candidate_center.manhattan_distance(other_center)
            score -= weights.flow_distance_penalty_per_m * fc.flow_volume_per_hour * dist

    # Column grid alignment bonus
    if state.column_grid.is_aligned(candidate_bbox):
        score += weights.column_grid_alignment_bonus

    return max(score, 0.01)  # Return small positive to distinguish from invalid


def score_global_layout(
    state: LayoutState, weights: ScoringWeights | None = None
) -> float:
    """Score the complete layout after all zones are placed.

    Components:
      1. Flow Efficiency (0-100)
      2. Space Utilization (0-100)
      3. Adjacency Satisfaction (0-100)
      4. Grid Alignment (0-50)
    """
    if weights is None:
        weights = ScoringWeights()

    score = 0.0

    # 1. Flow efficiency: inverse weighted distance
    if state.flow_connections:
        flow_score = 0.0
        max_possible = 0.0
        for fc in state.flow_connections:
            max_possible += fc.flow_volume_per_hour * 100.0
            if fc.zone_a_id in state.placed_zones and fc.zone_b_id in state.placed_zones:
                a_center = state.placed_zones[fc.zone_a_id].bbox.center
                b_center = state.placed_zones[fc.zone_b_id].bbox.center
                dist = a_center.manhattan_distance(b_center)
                # Closer is better: score = volume * max(0, 100 - dist)
                flow_score += fc.flow_volume_per_hour * max(0, 100.0 - dist)
        if max_possible > 0:
            score += (flow_score / max_possible) * 100.0

    # 2. Space utilization
    score += state.space_utilization * 100.0

    # 3. Adjacency satisfaction
    total_required = 0
    satisfied = 0
    for spec in state.zone_specs.values():
        for req_id in spec.required_adjacencies:
            total_required += 1
            if spec.zone_id in state.placed_zones and req_id in state.placed_zones:
                shared = state.placed_zones[spec.zone_id].bbox.shared_edge_length(
                    state.placed_zones[req_id].bbox
                )
                if shared >= 3.0:
                    satisfied += 1
    if total_required > 0:
        score += (satisfied / total_required) * 100.0
    else:
        score += 100.0  # No constraints = perfect

    # 4. Grid alignment
    aligned_count = sum(
        1
        for pz in state.placed_zones.values()
        if state.column_grid.is_aligned(pz.bbox)
    )
    total = len(state.placed_zones) or 1
    score += (aligned_count / total) * 50.0

    return score
