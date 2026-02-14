"""Derive zone-specific prompts from the global prompt and layout state.

Each zone gets a tailored prompt for downstream agents (Infrastructure,
Inventory) containing its dimensions, type, adjacencies, and flow context.
"""

from __future__ import annotations

from warehousesmith.models.layout_state import LayoutState


class ZonePromptGenerator:
    """Generates per-zone prompts for downstream agents."""

    def generate_zone_prompts(
        self, state: LayoutState, global_prompt: str
    ) -> dict[str, str]:
        """Produce a prompt for each placed zone based on layout context."""
        prompts: dict[str, str] = {}

        for zid, placed in state.placed_zones.items():
            spec = placed.spec
            bbox = placed.bbox

            # Find adjacent zones
            adjacent = state.get_adjacent_zone_ids(zid)
            adj_descriptions = []
            for adj_id in adjacent:
                if adj_id in state.placed_zones:
                    adj_pz = state.placed_zones[adj_id]
                    direction = bbox.get_edge_direction_to(adj_pz.bbox)
                    dir_str = direction.value if direction else "nearby"
                    adj_descriptions.append(
                        f"{adj_id} ({adj_pz.spec.zone_type.value}, {dir_str} edge)"
                    )

            # Find flow connections
            flow_in: list[str] = []
            flow_out: list[str] = []
            for fc in state.get_flow_connections_for(zid):
                if fc.zone_a_id == zid:
                    flow_out.append(f"{fc.zone_b_id} (volume: {fc.flow_volume_per_hour})")
                else:
                    flow_in.append(f"{fc.zone_a_id} (volume: {fc.flow_volume_per_hour})")

            # Build prompt
            lines = [
                f"Zone: {zid}",
                f"Type: {spec.zone_type.value}",
                f"Dimensions: {bbox.width:.1f}m x {bbox.depth:.1f}m",
                f"Ceiling height: {spec.ceiling_height:.1f}m",
                f"Floor load capacity: {spec.floor_load_capacity_kg_m2:.0f} kg/m2",
                f"Position: ({bbox.x:.1f}, {bbox.y:.1f})",
            ]

            if spec.temperature_range_c:
                lines.append(
                    f"Temperature: {spec.temperature_range_c[0]}°C to {spec.temperature_range_c[1]}°C"
                )

            if placed.is_exterior:
                lines.append(
                    f"Exterior edges: {[e.value for e in placed.exterior_edges]}"
                )

            if adj_descriptions:
                lines.append(f"Adjacent zones: {', '.join(adj_descriptions)}")

            if flow_in:
                lines.append(f"Receives from: {', '.join(flow_in)}")
            if flow_out:
                lines.append(f"Sends to: {', '.join(flow_out)}")

            lines.append(
                f"Column grid: {state.column_grid.spacing_x}m x {state.column_grid.spacing_y}m"
            )
            lines.append(f"Grid aligned: {placed.column_grid_aligned}")

            if spec.description:
                lines.append(f"Description: {spec.description}")

            lines.append(f"\nOriginal prompt context: {global_prompt}")

            prompts[zid] = "\n".join(lines)

        return prompts
