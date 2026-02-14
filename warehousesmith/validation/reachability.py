"""BFS reachability check ensuring all zones are connected.

Starting from loading docks, every zone must be reachable through
shared edges (>= 3m). This is the warehouse equivalent of SceneSmith's
door connectivity validation.
"""

from __future__ import annotations

from collections import deque

from warehousesmith.models.layout_state import LayoutState
from warehousesmith.models.zone import ZoneType
from warehousesmith.tools.tool_schemas import ValidationCheck, ValidationResult

MIN_SHARED_EDGE_M = 3.0


def check_reachability(state: LayoutState) -> ValidationResult:
    """BFS from loading docks; every zone must be reachable."""
    checks: list[ValidationCheck] = []

    if not state.placed_zones:
        checks.append(
            ValidationCheck(
                name="reachability",
                passed=True,
                message="No zones placed yet",
                severity="info",
            )
        )
        return ValidationResult(all_passed=True, checks=checks)

    # Build adjacency graph
    adjacency: dict[str, set[str]] = {zid: set() for zid in state.placed_zones}
    zone_ids = list(state.placed_zones.keys())
    for i, zid_a in enumerate(zone_ids):
        for zid_b in zone_ids[i + 1 :]:
            shared = state.placed_zones[zid_a].bbox.shared_edge_length(
                state.placed_zones[zid_b].bbox
            )
            if shared >= MIN_SHARED_EDGE_M:
                adjacency[zid_a].add(zid_b)
                adjacency[zid_b].add(zid_a)

    # Find start nodes (loading docks or any zone if no docks)
    start_nodes = [
        zid
        for zid, pz in state.placed_zones.items()
        if pz.spec.zone_type == ZoneType.LOADING_DOCK
    ]
    if not start_nodes:
        start_nodes = [zone_ids[0]]

    # BFS
    visited: set[str] = set()
    queue: deque[str] = deque(start_nodes)
    visited.update(start_nodes)

    while queue:
        current = queue.popleft()
        for neighbor in adjacency.get(current, set()):
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append(neighbor)

    unreachable = set(state.placed_zones.keys()) - visited
    if unreachable:
        checks.append(
            ValidationCheck(
                name="reachability",
                passed=False,
                message=f"Unreachable zones: {sorted(unreachable)}",
                severity="error",
            )
        )
    else:
        checks.append(
            ValidationCheck(
                name="reachability",
                passed=True,
                message="All zones are reachable from loading docks",
                severity="info",
            )
        )

    return ValidationResult(
        all_passed=len(unreachable) == 0, checks=checks
    )
