"""Best-first backtracking search for zone placement.

Core algorithm adapted from SceneSmith's room placement search:
1. Order zones topologically (anchors first, then connectors)
2. For each zone: enumerate slots, generate candidates, score, try best-first
3. Backtrack if recursion fails
4. Return best layout found within timeout
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from warehousesmith.models.geometry import BoundingBox2D, CardinalDirection
from warehousesmith.models.layout_state import LayoutState
from warehousesmith.models.zone import PlacedZone, ZoneSpec
from warehousesmith.placement.collision import has_overlap, is_within_footprint
from warehousesmith.placement.edge_attachment import (
    enumerate_attachment_slots,
    generate_candidate_positions,
)
from warehousesmith.placement.scoring import (
    ScoringWeights,
    score_global_layout,
    score_local_placement,
)
from warehousesmith.placement.zone_ordering import compute_zone_ordering


@dataclass
class SearchConfig:
    """Configuration for the placement search."""

    timeout_seconds: float = 30.0
    max_candidates_per_slot: int = 11
    min_shared_edge_m: float = 3.0
    scoring_weights: ScoringWeights = field(default_factory=ScoringWeights)


@dataclass
class SearchResult:
    """Outcome of a placement search."""

    success: bool
    state: LayoutState
    global_score: float
    zones_placed: int
    zones_failed: list[str]
    elapsed_seconds: float


class PlacementEngine:
    """Best-first backtracking search engine for warehouse zone placement."""

    def __init__(self, config: SearchConfig | None = None) -> None:
        self._config = config or SearchConfig()

    def place_all_zones(self, state: LayoutState) -> SearchResult:
        """Run best-first backtracking search to place all unplaced zones."""
        start_time = time.monotonic()

        unplaced = state.get_unplaced_zones()
        if not unplaced:
            return SearchResult(
                success=True,
                state=state,
                global_score=score_global_layout(state, self._config.scoring_weights),
                zones_placed=0,
                zones_failed=[],
                elapsed_seconds=0.0,
            )

        ordering = compute_zone_ordering(
            unplaced, state.adjacency_constraints
        )

        best_result = SearchResult(
            success=False,
            state=state.model_copy(deep=True),
            global_score=0.0,
            zones_placed=0,
            zones_failed=[s.zone_id for s in unplaced],
            elapsed_seconds=0.0,
        )

        result = self._search_recursive(
            state=state,
            ordering=ordering,
            index=0,
            start_time=start_time,
            best_result=best_result,
        )

        elapsed = time.monotonic() - start_time
        final = result if result is not None else best_result
        final.elapsed_seconds = elapsed

        # Copy best result's placed_zones back into the original state
        # (search backtracks the original, so it ends up empty)
        state.placed_zones = dict(final.state.placed_zones)

        return final

    def _search_recursive(
        self,
        state: LayoutState,
        ordering: list[str],
        index: int,
        start_time: float,
        best_result: SearchResult | None,
    ) -> SearchResult | None:
        """Recursive best-first search with backtracking."""
        # Base case: all zones placed
        if index >= len(ordering):
            global_score = score_global_layout(state, self._config.scoring_weights)
            placed_count = len(state.placed_zones)
            result = SearchResult(
                success=True,
                state=state.model_copy(deep=True),
                global_score=global_score,
                zones_placed=placed_count,
                zones_failed=[],
                elapsed_seconds=0.0,
            )
            if best_result is None or global_score > best_result.global_score:
                return result
            return best_result

        # Timeout check
        if time.monotonic() - start_time > self._config.timeout_seconds:
            return best_result

        zone_id = ordering[index]
        if zone_id not in state.zone_specs:
            # Zone was removed; skip
            return self._search_recursive(
                state, ordering, index + 1, start_time, best_result
            )

        zone_spec = state.zone_specs[zone_id]

        # Generate and score all candidates
        slots = enumerate_attachment_slots(state, zone_spec)
        scored_candidates: list[tuple[float, BoundingBox2D]] = []

        for slot in slots:
            candidates = generate_candidate_positions(
                slot, zone_spec, state, self._config.max_candidates_per_slot
            )
            for candidate in candidates:
                score = score_local_placement(
                    candidate, zone_spec, state, self._config.scoring_weights
                )
                if score > 0:
                    scored_candidates.append((score, candidate))

        # Sort best-first
        scored_candidates.sort(key=lambda x: x[0], reverse=True)

        # Deduplicate very close candidates
        unique_candidates: list[tuple[float, BoundingBox2D]] = []
        for score, bbox in scored_candidates:
            is_dup = False
            for _, existing in unique_candidates:
                if (
                    abs(bbox.x - existing.x) < 0.1
                    and abs(bbox.y - existing.y) < 0.1
                    and abs(bbox.width - existing.width) < 0.1
                    and abs(bbox.depth - existing.depth) < 0.1
                ):
                    is_dup = True
                    break
            if not is_dup:
                unique_candidates.append((score, bbox))

        # Try each candidate
        for score, candidate_bbox in unique_candidates:
            if time.monotonic() - start_time > self._config.timeout_seconds:
                break

            # Place zone
            exterior_edges = state.get_exterior_edges(candidate_bbox)
            placed = PlacedZone(
                spec=zone_spec,
                bbox=candidate_bbox,
                is_exterior=len(exterior_edges) > 0,
                exterior_edges=exterior_edges,
                column_grid_aligned=state.column_grid.is_aligned(candidate_bbox),
            )
            state.placed_zones[zone_id] = placed

            # Recurse
            result = self._search_recursive(
                state, ordering, index + 1, start_time, best_result
            )

            if result is not None:
                if best_result is None or result.global_score > best_result.global_score:
                    best_result = result
                # If we found a good-enough solution, stop searching
                if result.success and result.global_score > 250:
                    return best_result

            # Backtrack
            del state.placed_zones[zone_id]

        return best_result

    def rerun_for_zone(self, state: LayoutState, zone_id: str) -> SearchResult:
        """Re-place a single zone (after resize or adjacency change).

        Removes the zone and any zones that depend on it, then re-runs search.
        """
        # Find cascade: zones whose required adjacencies include this zone
        to_replace = {zone_id}
        changed = True
        while changed:
            changed = False
            for zid, spec in state.zone_specs.items():
                if zid in to_replace:
                    continue
                if any(r in to_replace for r in spec.required_adjacencies):
                    to_replace.add(zid)
                    changed = True

        # Remove them from placed_zones
        for zid in to_replace:
            state.placed_zones.pop(zid, None)

        return self.place_all_zones(state)
