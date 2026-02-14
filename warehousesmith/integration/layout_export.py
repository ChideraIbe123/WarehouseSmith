"""Export layout state for downstream agents and external tools."""

from __future__ import annotations

import json

from warehousesmith.integration.zone_prompt_generator import ZonePromptGenerator
from warehousesmith.models.layout_state import LayoutState
from warehousesmith.tools.ascii_renderer import render_ascii


class LayoutExporter:
    """Export layout state in various formats."""

    def __init__(self) -> None:
        self._prompt_generator = ZonePromptGenerator()

    def to_json(self, state: LayoutState) -> str:
        """Full JSON serialization of layout state."""
        return json.dumps(state.model_dump(), indent=2, default=str)

    def to_summary(self, state: LayoutState) -> str:
        """Human-readable summary with key metrics."""
        fp = state.building_footprint
        lines = [
            f"Warehouse Layout Summary",
            f"{'=' * 40}",
            f"Building: {fp.width:.0f}m x {fp.depth:.0f}m ({fp.area:.0f} m2)",
            f"Column grid: {state.column_grid.spacing_x}m x {state.column_grid.spacing_y}m",
            f"Zones: {len(state.placed_zones)}/{len(state.zone_specs)} placed",
            f"Space utilization: {state.space_utilization:.1%}",
            f"Dock doors: {len(state.dock_doors)}",
            f"Flow connections: {len(state.flow_connections)}",
            "",
            "Zones:",
        ]

        for zid, pz in state.placed_zones.items():
            lines.append(
                f"  {zid}: {pz.spec.zone_type.value} "
                f"({pz.bbox.width:.0f}x{pz.bbox.depth:.0f}m, "
                f"ceiling {pz.spec.ceiling_height:.0f}m)"
                + (" [exterior]" if pz.is_exterior else "")
            )

        lines.append("")
        lines.append(render_ascii(state))

        return "\n".join(lines)

    def to_downstream_payload(self, state: LayoutState) -> dict:
        """Structured payload for Infrastructure and Inventory agents."""
        zone_prompts = self._prompt_generator.generate_zone_prompts(
            state, state.global_prompt
        )

        zone_geometries = {}
        for zid, pz in state.placed_zones.items():
            zone_geometries[zid] = {
                "x": pz.bbox.x,
                "y": pz.bbox.y,
                "width": pz.bbox.width,
                "depth": pz.bbox.depth,
                "ceiling_height": pz.spec.ceiling_height,
                "floor_load_capacity_kg_m2": pz.spec.floor_load_capacity_kg_m2,
                "zone_type": pz.spec.zone_type.value,
                "is_exterior": pz.is_exterior,
            }

        flow_graph = []
        for fc in state.flow_connections:
            flow_graph.append(
                {
                    "from": fc.zone_a_id,
                    "to": fc.zone_b_id,
                    "direction": fc.direction.value,
                    "volume": fc.flow_volume_per_hour,
                }
            )

        dock_doors = []
        for door in state.dock_doors:
            dock_doors.append(
                {
                    "door_id": door.door_id,
                    "zone_id": door.zone_id,
                    "edge": door.edge.value,
                    "position": door.position_along_edge,
                    "width": door.width,
                    "height": door.height,
                    "type": door.door_type,
                }
            )

        return {
            "zone_prompts": zone_prompts,
            "zone_geometries": zone_geometries,
            "column_grid": {
                "spacing_x": state.column_grid.spacing_x,
                "spacing_y": state.column_grid.spacing_y,
            },
            "flow_graph": flow_graph,
            "dock_doors": dock_doors,
            "building_footprint": {
                "width": state.building_footprint.width,
                "depth": state.building_footprint.depth,
            },
        }
