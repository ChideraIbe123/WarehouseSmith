"""Topological sorting of zones for placement order.

Anchors are placed first (Loading Docks on exterior walls), then connectors
in dependency order. Within each tier, larger zones are placed first.
"""

from __future__ import annotations

from warehousesmith.models.adjacency import AdjacencyConstraint, ConnectionStrength
from warehousesmith.models.zone import ZoneSpec


def compute_zone_ordering(
    zone_specs: list[ZoneSpec],
    adjacency_constraints: list[AdjacencyConstraint],
) -> list[str]:
    """Return zone IDs in optimal placement order.

    Tiers:
      0: Anchors that must be on exterior walls (Loading Docks)
      1: Other anchors (Office, Cold Storage, Hazmat)
      2: Connectors with at least one required neighbor in a lower tier
      3: Connectors whose dependencies are all in the same or higher tier

    Within each tier, sort by area descending (larger zones first).
    """
    specs_by_id = {s.zone_id: s for s in zone_specs}

    # Build required adjacency graph
    required_neighbors: dict[str, set[str]] = {s.zone_id: set() for s in zone_specs}
    for c in adjacency_constraints:
        if c.strength == ConnectionStrength.REQUIRED:
            if c.zone_a_id in required_neighbors:
                required_neighbors[c.zone_a_id].add(c.zone_b_id)
            if c.zone_b_id in required_neighbors:
                required_neighbors[c.zone_b_id].add(c.zone_a_id)

    # Also include spec-level required adjacencies
    for spec in zone_specs:
        for adj_id in spec.required_adjacencies:
            required_neighbors[spec.zone_id].add(adj_id)
            if adj_id in required_neighbors:
                required_neighbors[adj_id].add(spec.zone_id)

    # Assign tiers
    tiers: dict[str, int] = {}
    for spec in zone_specs:
        if spec.zone_type.is_anchor and spec.zone_type.must_be_exterior:
            tiers[spec.zone_id] = 0
        elif spec.zone_type.is_anchor:
            tiers[spec.zone_id] = 1

    # Iteratively assign connector tiers
    changed = True
    while changed:
        changed = False
        for spec in zone_specs:
            if spec.zone_id in tiers:
                continue
            neighbors = required_neighbors[spec.zone_id]
            if not neighbors:
                # No required adjacencies — treat as tier 2
                tiers[spec.zone_id] = 2
                changed = True
            elif any(n in tiers for n in neighbors):
                # At least one neighbor already tiered
                tiers[spec.zone_id] = 2
                changed = True

    # Any remaining untiered zones go to tier 3
    for spec in zone_specs:
        if spec.zone_id not in tiers:
            tiers[spec.zone_id] = 3

    # Sort: by tier ascending, then by area descending within tier
    return sorted(
        [s.zone_id for s in zone_specs],
        key=lambda zid: (tiers[zid], -(specs_by_id[zid].width * specs_by_id[zid].depth)),
    )
