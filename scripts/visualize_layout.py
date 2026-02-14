"""Visualize a WarehouseSmith layout from JSON output."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

# Zone type -> color mapping
ZONE_COLORS = {
    "loading_dock": "#E74C3C",       # Red
    "receiving_staging": "#E67E22",   # Orange
    "bulk_storage": "#3498DB",        # Blue
    "pick_pack": "#2ECC71",           # Green
    "shipping_outbound": "#9B59B6",   # Purple
    "cross_docking": "#1ABC9C",       # Teal
    "main_aisle": "#F1C40F",          # Yellow
    "office_admin": "#95A5A6",        # Gray
    "cold_storage": "#5DADE2",        # Light blue
    "hazmat_storage": "#E74C3C",      # Dark red
}


def visualize(layout_path: str, output_path: str | None = None) -> None:
    data = json.loads(Path(layout_path).read_text())

    fp = data["building_footprint"]
    bw, bd = fp["width"], fp["depth"]

    fig, ax = plt.subplots(1, 1, figsize=(14, 10))
    ax.set_xlim(-2, bw + 2)
    ax.set_ylim(-2, bd + 2)
    ax.set_aspect("equal")
    ax.set_title(
        f"WarehouseSmith Layout — {bw:.0f}m × {bd:.0f}m",
        fontsize=16,
        fontweight="bold",
        pad=15,
    )
    ax.set_xlabel("Width (meters)")
    ax.set_ylabel("Depth (meters)")

    # Draw building outline
    building = mpatches.Rectangle(
        (0, 0), bw, bd,
        linewidth=2.5, edgecolor="black", facecolor="#F8F9FA", zorder=0,
    )
    ax.add_patch(building)

    # Draw column grid
    grid = data.get("column_grid", {})
    gx = grid.get("spacing_x", 12)
    gy = grid.get("spacing_y", 12)
    x = gx
    while x < bw:
        ax.axvline(x, color="#DDD", linewidth=0.5, linestyle="--", zorder=1)
        x += gx
    y = gy
    while y < bd:
        ax.axhline(y, color="#DDD", linewidth=0.5, linestyle="--", zorder=1)
        y += gy

    # Draw zones
    legend_handles = {}
    for zone_id, placed in data.get("placed_zones", {}).items():
        bbox = placed["bbox"]
        zone_type = placed["spec"]["zone_type"]
        color = ZONE_COLORS.get(zone_type, "#BDC3C7")

        rect = FancyBboxPatch(
            (bbox["x"], bbox["y"]),
            bbox["width"],
            bbox["depth"],
            boxstyle="round,pad=0.3",
            linewidth=1.5,
            edgecolor="black",
            facecolor=color,
            alpha=0.7,
            zorder=2,
        )
        ax.add_patch(rect)

        # Zone label
        cx = bbox["x"] + bbox["width"] / 2
        cy = bbox["y"] + bbox["depth"] / 2
        label = zone_id.replace("_", "\n")
        fontsize = max(6, min(9, int(bbox["width"] / 3)))
        ax.text(
            cx, cy, label,
            ha="center", va="center",
            fontsize=fontsize, fontweight="bold",
            color="white",
            zorder=3,
            bbox=dict(boxstyle="round,pad=0.2", facecolor="black", alpha=0.4),
        )

        # Dimensions
        dim_text = f"{bbox['width']:.0f}×{bbox['depth']:.0f}m"
        ax.text(
            cx, cy - bbox["depth"] / 2 + 2, dim_text,
            ha="center", va="bottom",
            fontsize=6, color="white", alpha=0.9,
            zorder=3,
        )

        # Legend entry (one per zone type)
        if zone_type not in legend_handles:
            legend_handles[zone_type] = mpatches.Patch(
                facecolor=color, edgecolor="black", alpha=0.7,
                label=zone_type.replace("_", " ").title(),
            )

    # Draw dock doors
    for door in data.get("dock_doors", []):
        dzid = door["zone_id"]
        if dzid not in data.get("placed_zones", {}):
            continue
        pz = data["placed_zones"][dzid]
        bb = pz["bbox"]
        edge = door["edge"]
        pos = door["position_along_edge"]
        dw = door.get("width", 3.6)

        if edge == "north":
            dx, dy = bb["x"] + pos, bb["y"] + bb["depth"]
            w, h = dw, 1.5
        elif edge == "south":
            dx, dy = bb["x"] + pos, bb["y"] - 1.5
            w, h = dw, 1.5
        elif edge == "east":
            dx, dy = bb["x"] + bb["width"], bb["y"] + pos
            w, h = 1.5, dw
        else:
            dx, dy = bb["x"] - 1.5, bb["y"] + pos
            w, h = 1.5, dw

        door_rect = mpatches.Rectangle(
            (dx, dy), w, h,
            linewidth=1, edgecolor="darkred", facecolor="#C0392B",
            alpha=0.9, zorder=4,
        )
        ax.add_patch(door_rect)
        ax.text(
            dx + w / 2, dy + h / 2, "D",
            ha="center", va="center", fontsize=7,
            fontweight="bold", color="white", zorder=5,
        )

    # Legend
    ax.legend(
        handles=list(legend_handles.values()),
        loc="upper right",
        fontsize=8,
        framealpha=0.9,
    )

    # Stats annotation
    utilization = data.get("space_utilization", 0)
    total_zones = len(data.get("zone_specs", {}))
    placed = len(data.get("placed_zones", {}))
    stats = (
        f"Space utilization: {utilization:.0%}\n"
        f"Zones: {placed}/{total_zones}\n"
        f"Grid: {gx}m × {gy}m"
    )
    ax.text(
        bw - 1, -1, stats,
        ha="right", va="top", fontsize=8,
        bbox=dict(boxstyle="round", facecolor="wheat", alpha=0.8),
    )

    plt.tight_layout()

    if output_path:
        out = Path(output_path)
        plt.savefig(out, dpi=150, bbox_inches="tight")
        print(f"Saved to: {out}")
    else:
        out = Path(layout_path).with_suffix(".png")
        plt.savefig(out, dpi=150, bbox_inches="tight")
        print(f"Saved to: {out}")

    print(f"Open it with: open {out}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Visualize a WarehouseSmith layout")
    parser.add_argument("layout_json", help="Path to layout JSON file")
    parser.add_argument("-o", "--output", help="Output image path (default: same name as input with .png)")
    args = parser.parse_args()
    visualize(args.layout_json, args.output)


if __name__ == "__main__":
    main()
