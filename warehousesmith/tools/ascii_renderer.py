"""Text-based top-down view of the warehouse layout.

Renders zones as labeled rectangles within the building footprint.
Used by Designer and Critic agents to observe the current state.
"""

from __future__ import annotations

from warehousesmith.models.layout_state import LayoutState

# Characters per meter (controls resolution)
CHARS_PER_METER_X = 1.0
CHARS_PER_METER_Y = 0.5  # Terminal chars are taller than wide


def render_ascii(state: LayoutState, max_width: int = 120, max_height: int = 60) -> str:
    """Generate a text-based top-down view of the current layout."""
    fp = state.building_footprint
    if fp.width <= 0 or fp.depth <= 0:
        return "(empty layout)"

    # Compute scale to fit within max dimensions
    scale_x = min(CHARS_PER_METER_X, (max_width - 2) / fp.width)
    scale_y = min(CHARS_PER_METER_Y, (max_height - 2) / fp.depth)

    grid_w = int(fp.width * scale_x) + 2  # +2 for border
    grid_h = int(fp.depth * scale_y) + 2

    # Initialize grid with spaces
    grid: list[list[str]] = [[" " for _ in range(grid_w)] for _ in range(grid_h)]

    # Draw building border
    for x in range(grid_w):
        grid[0][x] = "-"
        grid[grid_h - 1][x] = "-"
    for y in range(grid_h):
        grid[y][0] = "|"
        grid[y][grid_w - 1] = "|"
    grid[0][0] = "+"
    grid[0][grid_w - 1] = "+"
    grid[grid_h - 1][0] = "+"
    grid[grid_h - 1][grid_w - 1] = "+"

    # Draw zones
    for zid, placed in state.placed_zones.items():
        bbox = placed.bbox
        # Convert world coords to grid coords
        x1 = int((bbox.x - fp.x) * scale_x) + 1
        y1 = int((bbox.y - fp.y) * scale_y) + 1
        x2 = int((bbox.x_max - fp.x) * scale_x) + 1
        y2 = int((bbox.y_max - fp.y) * scale_y) + 1

        x1 = max(1, min(x1, grid_w - 2))
        x2 = max(1, min(x2, grid_w - 2))
        y1 = max(1, min(y1, grid_h - 2))
        y2 = max(1, min(y2, grid_h - 2))

        # Draw zone border
        for x in range(x1, x2 + 1):
            if 0 <= grid_h - 1 - y1 < grid_h:
                grid[grid_h - 1 - y1][x] = "."
            if 0 <= grid_h - 1 - y2 < grid_h:
                grid[grid_h - 1 - y2][x] = "."
        for y in range(y1, y2 + 1):
            row = grid_h - 1 - y
            if 0 <= row < grid_h:
                grid[row][x1] = "."
                grid[row][x2] = "."

        # Place label in center
        label = _short_label(zid)
        center_x = (x1 + x2) // 2
        center_y = grid_h - 1 - (y1 + y2) // 2
        if 0 <= center_y < grid_h:
            start = max(1, center_x - len(label) // 2)
            for i, ch in enumerate(label):
                col = start + i
                if 0 < col < grid_w - 1:
                    grid[center_y][col] = ch

    # Draw dock doors
    for door in state.dock_doors:
        if door.zone_id not in state.placed_zones:
            continue
        placed = state.placed_zones[door.zone_id]
        bbox = placed.bbox
        # Mark door position with 'D'
        if door.edge == "north":
            dy = grid_h - 1 - (int((bbox.y_max - fp.y) * scale_y) + 1)
            dx = int((bbox.x - fp.x + door.position_along_edge) * scale_x) + 1
        elif door.edge == "south":
            dy = grid_h - 1 - (int((bbox.y - fp.y) * scale_y) + 1)
            dx = int((bbox.x - fp.x + door.position_along_edge) * scale_x) + 1
        elif door.edge == "east":
            dx = int((bbox.x_max - fp.x) * scale_x) + 1
            dy = grid_h - 1 - (int((bbox.y - fp.y + door.position_along_edge) * scale_y) + 1)
        else:
            dx = int((bbox.x - fp.x) * scale_x) + 1
            dy = grid_h - 1 - (int((bbox.y - fp.y + door.position_along_edge) * scale_y) + 1)

        if 0 <= dy < grid_h and 0 < dx < grid_w - 1:
            grid[dy][dx] = "D"

    # Render to string
    lines = ["".join(row) for row in grid]

    # Add legend
    lines.append("")
    lines.append("Legend:")
    for zid, placed in state.placed_zones.items():
        label = _short_label(zid)
        bbox = placed.bbox
        lines.append(
            f"  {label:>12s} = {zid} "
            f"({bbox.width:.0f}x{bbox.depth:.0f}m at ({bbox.x:.0f},{bbox.y:.0f}))"
        )
    if state.dock_doors:
        lines.append("  D = Dock Door")

    # Metrics
    lines.append("")
    lines.append(f"Building: {fp.width:.0f}m x {fp.depth:.0f}m")
    lines.append(f"Space utilization: {state.space_utilization:.0%}")
    lines.append(f"Zones placed: {len(state.placed_zones)}/{len(state.zone_specs)}")

    return "\n".join(lines)


def _short_label(zone_id: str) -> str:
    """Create a short label from a zone ID for display."""
    parts = zone_id.replace("_", " ").split()
    if len(parts) <= 1:
        return zone_id[:8].upper()
    # Take first letter of each word, plus trailing number
    label = ""
    for p in parts:
        if p.isdigit():
            label += p
        else:
            label += p[0].upper()
    return label
