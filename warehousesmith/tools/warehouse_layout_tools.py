"""Warehouse layout tools exposed to the Designer agent via Claude tool use.

Each public method becomes a tool in the Claude API tool schema.
Methods mutate the shared LayoutState and return structured results.
"""

from __future__ import annotations

import uuid

from warehousesmith.models.adjacency import (
    AdjacencyConstraint,
    ConnectionStrength,
    FlowConnection,
)
from warehousesmith.models.geometry import BoundingBox2D
from warehousesmith.models.layout_state import ColumnGrid, DockDoor, LayoutState
from warehousesmith.models.zone import PlacedZone, ZoneSpec
from warehousesmith.placement.search import PlacementEngine, SearchConfig
from warehousesmith.tools.ascii_renderer import render_ascii
from warehousesmith.tools.tool_schemas import (
    AdjacencyResult,
    ColumnGridResult,
    DockDoorInput,
    DockDoorResult,
    FlowConnectionInput,
    FlowConnectionResult,
    ResizeZoneResult,
    ValidationCheck,
    ValidationResult,
    ZoneSpecInput,
    ZoneSpecsInput,
    ZoneSpecsResult,
)


class WarehouseLayoutTools:
    """Tool methods callable by the Designer agent.

    Each method validates inputs, mutates LayoutState, triggers placement
    where needed, and returns a structured result.
    """

    def __init__(
        self,
        state: LayoutState,
        placement_engine: PlacementEngine | None = None,
    ) -> None:
        self._state = state
        self._engine = placement_engine or PlacementEngine()

    @property
    def state(self) -> LayoutState:
        return self._state

    # ── Zone Specification ─────────────────────────────────────────────

    def generate_zone_specs(self, specs: ZoneSpecsInput) -> ZoneSpecsResult:
        """Create all warehouse zones and run placement.

        Must be called first. Defines building footprint, all zones,
        and their relationships, then runs the placement engine.
        """
        # Set building footprint
        self._state.building_footprint = BoundingBox2D(
            x=0, y=0, width=specs.building_width, depth=specs.building_depth
        )

        # Register zone specs
        for z in specs.zones:
            ceiling = z.ceiling_height or z.zone_type.default_ceiling_height_m
            floor_load = z.floor_load_capacity_kg_m2 or 5000.0

            zone_spec = ZoneSpec(
                zone_id=z.zone_id,
                zone_type=z.zone_type,
                width=z.width,
                depth=z.depth,
                ceiling_height=ceiling,
                floor_load_capacity_kg_m2=floor_load,
                temperature_range_c=z.temperature_range_c,
                description=z.description,
                required_adjacencies=z.required_adjacencies,
                preferred_adjacencies=z.preferred_adjacencies,
            )
            self._state.zone_specs[z.zone_id] = zone_spec

            # Auto-create adjacency constraints from spec
            for adj_id in z.required_adjacencies:
                self._state.adjacency_constraints.append(
                    AdjacencyConstraint(
                        zone_a_id=z.zone_id,
                        zone_b_id=adj_id,
                        strength=ConnectionStrength.REQUIRED,
                    )
                )
            for adj_id in z.preferred_adjacencies:
                self._state.adjacency_constraints.append(
                    AdjacencyConstraint(
                        zone_a_id=z.zone_id,
                        zone_b_id=adj_id,
                        strength=ConnectionStrength.PREFERRED,
                    )
                )

        # Run placement engine
        result = self._engine.place_all_zones(self._state)

        # Build response
        placed_summaries = []
        for zid, placed in self._state.placed_zones.items():
            placed_summaries.append(
                {
                    "zone_id": zid,
                    "zone_type": placed.spec.zone_type.value,
                    "position": f"({placed.bbox.x:.1f}, {placed.bbox.y:.1f})",
                    "size": f"{placed.bbox.width:.1f}m x {placed.bbox.depth:.1f}m",
                    "is_exterior": placed.is_exterior,
                }
            )

        messages = []
        if not result.success:
            messages.append(
                f"Placement partially failed. {result.zones_placed} zones placed, "
                f"{len(result.zones_failed)} failed: {result.zones_failed}"
            )
        messages.append(f"Search completed in {result.elapsed_seconds:.1f}s")

        ascii_layout = render_ascii(self._state)

        return ZoneSpecsResult(
            success=result.success,
            placed_zones=placed_summaries,
            unplaced_zones=result.zones_failed,
            ascii_layout=ascii_layout,
            messages=messages,
        )

    # ── Zone Modification ──────────────────────────────────────────────

    def resize_zone(
        self, zone_id: str, width: float, depth: float
    ) -> ResizeZoneResult:
        """Resize a zone and re-run placement for affected zones."""
        if zone_id not in self._state.zone_specs:
            return ResizeZoneResult(
                success=False,
                zone_id=zone_id,
                new_width=width,
                new_depth=depth,
                messages=[f"Zone '{zone_id}' not found"],
            )

        spec = self._state.zone_specs[zone_id]
        spec.width = width
        spec.depth = depth

        result = self._engine.rerun_for_zone(self._state, zone_id)

        return ResizeZoneResult(
            success=result.success,
            zone_id=zone_id,
            new_width=width,
            new_depth=depth,
            cascade_replaces=result.zones_failed,
            messages=[f"Re-placement took {result.elapsed_seconds:.1f}s"],
        )

    def remove_zone(self, zone_id: str) -> ValidationResult:
        """Remove a zone and its dock doors and adjacencies."""
        if zone_id not in self._state.zone_specs:
            return ValidationResult(
                all_passed=False,
                checks=[
                    ValidationCheck(
                        name="zone_exists",
                        passed=False,
                        message=f"Zone '{zone_id}' not found",
                    )
                ],
            )

        del self._state.zone_specs[zone_id]
        self._state.placed_zones.pop(zone_id, None)

        # Remove associated dock doors
        self._state.dock_doors = [
            d for d in self._state.dock_doors if d.zone_id != zone_id
        ]

        # Remove associated adjacency constraints
        self._state.adjacency_constraints = [
            c
            for c in self._state.adjacency_constraints
            if c.zone_a_id != zone_id and c.zone_b_id != zone_id
        ]

        # Remove associated flow connections
        self._state.flow_connections = [
            f
            for f in self._state.flow_connections
            if f.zone_a_id != zone_id and f.zone_b_id != zone_id
        ]

        return ValidationResult(
            all_passed=True,
            checks=[
                ValidationCheck(
                    name="zone_removed",
                    passed=True,
                    message=f"Zone '{zone_id}' removed successfully",
                    severity="info",
                )
            ],
        )

    # ── Adjacency Management ──────────────────────────────────────────

    def add_adjacency(
        self,
        zone_a_id: str,
        zone_b_id: str,
        strength: str = "required",
    ) -> AdjacencyResult:
        """Add an adjacency constraint between two zones."""
        try:
            conn_strength = ConnectionStrength(strength)
        except ValueError:
            return AdjacencyResult(
                success=False,
                zone_a_id=zone_a_id,
                zone_b_id=zone_b_id,
                messages=[f"Invalid strength: {strength}"],
            )

        self._state.adjacency_constraints.append(
            AdjacencyConstraint(
                zone_a_id=zone_a_id,
                zone_b_id=zone_b_id,
                strength=conn_strength,
            )
        )

        messages = [f"Adjacency added: {zone_a_id} <-> {zone_b_id} ({strength})"]

        # If both are already placed and constraint not satisfied, re-place
        if (
            conn_strength == ConnectionStrength.REQUIRED
            and zone_a_id in self._state.placed_zones
            and zone_b_id in self._state.placed_zones
        ):
            shared = self._state.placed_zones[zone_a_id].bbox.shared_edge_length(
                self._state.placed_zones[zone_b_id].bbox
            )
            if shared < 3.0:
                messages.append("Zones not currently adjacent — re-placement needed")

        return AdjacencyResult(
            success=True,
            zone_a_id=zone_a_id,
            zone_b_id=zone_b_id,
            messages=messages,
        )

    def remove_adjacency(self, zone_a_id: str, zone_b_id: str) -> AdjacencyResult:
        """Remove adjacency constraints between two zones."""
        before = len(self._state.adjacency_constraints)
        self._state.adjacency_constraints = [
            c
            for c in self._state.adjacency_constraints
            if not (
                (c.zone_a_id == zone_a_id and c.zone_b_id == zone_b_id)
                or (c.zone_a_id == zone_b_id and c.zone_b_id == zone_a_id)
            )
        ]
        removed = before - len(self._state.adjacency_constraints)

        return AdjacencyResult(
            success=True,
            zone_a_id=zone_a_id,
            zone_b_id=zone_b_id,
            messages=[f"Removed {removed} adjacency constraint(s)"],
        )

    def add_flow_connection(
        self, connection: FlowConnectionInput
    ) -> FlowConnectionResult:
        """Define a material flow path between two zones."""
        for zid in [connection.zone_a_id, connection.zone_b_id]:
            if zid not in self._state.zone_specs:
                return FlowConnectionResult(
                    success=False,
                    messages=[f"Zone '{zid}' not found"],
                )

        self._state.flow_connections.append(
            FlowConnection(
                zone_a_id=connection.zone_a_id,
                zone_b_id=connection.zone_b_id,
                direction=connection.direction,
                flow_volume_per_hour=connection.flow_volume_per_hour,
            )
        )

        return FlowConnectionResult(
            success=True,
            messages=[
                f"Flow connection: {connection.zone_a_id} -> {connection.zone_b_id} "
                f"(volume: {connection.flow_volume_per_hour})"
            ],
        )

    # ── Dock Doors ────────────────────────────────────────────────────

    def add_dock_door(self, door: DockDoorInput) -> DockDoorResult:
        """Add a truck dock door to a zone's exterior wall."""
        if door.zone_id not in self._state.placed_zones:
            return DockDoorResult(
                success=False,
                messages=[f"Zone '{door.zone_id}' not placed yet"],
            )

        placed = self._state.placed_zones[door.zone_id]
        if door.edge not in placed.exterior_edges:
            return DockDoorResult(
                success=False,
                messages=[
                    f"Edge '{door.edge.value}' of zone '{door.zone_id}' is not exterior. "
                    f"Exterior edges: {[e.value for e in placed.exterior_edges]}"
                ],
            )

        door_id = f"door_{uuid.uuid4().hex[:8]}"
        self._state.dock_doors.append(
            DockDoor(
                door_id=door_id,
                zone_id=door.zone_id,
                edge=door.edge,
                position_along_edge=door.position_along_edge,
                width=door.width,
                height=door.height,
                door_type=door.door_type,
            )
        )

        return DockDoorResult(
            success=True,
            door_id=door_id,
            messages=[f"Dock door '{door_id}' added to {door.zone_id} ({door.edge.value} wall)"],
        )

    def remove_dock_door(self, door_id: str) -> DockDoorResult:
        """Remove a dock door."""
        before = len(self._state.dock_doors)
        self._state.dock_doors = [
            d for d in self._state.dock_doors if d.door_id != door_id
        ]
        if len(self._state.dock_doors) == before:
            return DockDoorResult(
                success=False,
                door_id=door_id,
                messages=[f"Door '{door_id}' not found"],
            )
        return DockDoorResult(
            success=True,
            door_id=door_id,
            messages=[f"Door '{door_id}' removed"],
        )

    # ── Structural Grid ───────────────────────────────────────────────

    def set_column_grid(
        self, spacing_x: float, spacing_y: float
    ) -> ColumnGridResult:
        """Set the structural column grid spacing."""
        self._state.column_grid = ColumnGrid(spacing_x=spacing_x, spacing_y=spacing_y)

        # Check alignment per zone
        aligned = []
        misaligned = []
        for zid, placed in self._state.placed_zones.items():
            if self._state.column_grid.is_aligned(placed.bbox):
                aligned.append(zid)
                placed.column_grid_aligned = True
            else:
                misaligned.append(zid)
                placed.column_grid_aligned = False

        return ColumnGridResult(
            success=True,
            spacing_x=spacing_x,
            spacing_y=spacing_y,
            aligned_zones=aligned,
            misaligned_zones=misaligned,
        )

    # ── Building Envelope ─────────────────────────────────────────────

    def set_building_footprint(
        self, width: float, depth: float
    ) -> ValidationResult:
        """Set the overall building dimensions."""
        self._state.building_footprint = BoundingBox2D(
            x=0, y=0, width=width, depth=depth
        )
        return ValidationResult(
            all_passed=True,
            checks=[
                ValidationCheck(
                    name="footprint_set",
                    passed=True,
                    message=f"Building footprint set to {width}m x {depth}m",
                    severity="info",
                )
            ],
        )

    # ── Observation ───────────────────────────────────────────────────

    def render_layout_ascii(self) -> str:
        """Generate a text-based top-down view of the current layout."""
        return render_ascii(self._state)

    def get_layout_state(self) -> dict:
        """Return the complete current layout state as a dict."""
        return self._state.model_dump()

    # ── Validation ────────────────────────────────────────────────────

    def validate(self) -> ValidationResult:
        """Run all validation checks on the current layout."""
        from warehousesmith.validation.reachability import check_reachability
        from warehousesmith.validation.safety_compliance import run_all_safety_checks
        from warehousesmith.validation.structural import check_column_grid_alignment

        checks: list[ValidationCheck] = []

        # Reachability
        reach_result = check_reachability(self._state)
        checks.extend(reach_result.checks)

        # Safety
        safety_results = run_all_safety_checks(self._state)
        for sr in safety_results:
            checks.extend(sr.checks)

        # Structural
        grid_result = check_column_grid_alignment(self._state)
        checks.extend(grid_result.checks)

        all_passed = all(
            c.passed for c in checks if c.severity == "error"
        )

        return ValidationResult(all_passed=all_passed, checks=checks)

    # ── Tool Schema Generation ────────────────────────────────────────

    @classmethod
    def get_tool_definitions(cls) -> list[dict]:
        """Generate Claude API tool-use schema definitions."""
        return [
            {
                "name": "generate_zone_specs",
                "description": (
                    "Create all warehouse zones with dimensions, types, and adjacencies. "
                    "Must be called first. Defines building footprint and all zones, "
                    "then runs the placement engine to compute positions."
                ),
                "input_schema": ZoneSpecsInput.model_json_schema(),
            },
            {
                "name": "resize_zone",
                "description": "Resize a zone and re-run placement for affected zones.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "zone_id": {"type": "string", "description": "Zone to resize"},
                        "width": {"type": "number", "description": "New X dimension (meters)"},
                        "depth": {"type": "number", "description": "New Y dimension (meters)"},
                    },
                    "required": ["zone_id", "width", "depth"],
                },
            },
            {
                "name": "remove_zone",
                "description": "Remove a zone and its associated dock doors and adjacencies.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "zone_id": {"type": "string", "description": "Zone to remove"},
                    },
                    "required": ["zone_id"],
                },
            },
            {
                "name": "add_adjacency",
                "description": (
                    "Add an adjacency constraint between two zones. "
                    "Strength: 'required' (must share edge), 'preferred' (should be near), "
                    "'prohibited' (must NOT be adjacent)."
                ),
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "zone_a_id": {"type": "string"},
                        "zone_b_id": {"type": "string"},
                        "strength": {
                            "type": "string",
                            "enum": ["required", "preferred", "prohibited"],
                            "default": "required",
                        },
                    },
                    "required": ["zone_a_id", "zone_b_id"],
                },
            },
            {
                "name": "add_flow_connection",
                "description": (
                    "Define a material flow path between two zones. "
                    "Higher flow_volume_per_hour means the zones should be closer."
                ),
                "input_schema": FlowConnectionInput.model_json_schema(),
            },
            {
                "name": "add_dock_door",
                "description": (
                    "Add a truck dock door to a zone's exterior wall. "
                    "Only allowed on exterior edges."
                ),
                "input_schema": DockDoorInput.model_json_schema(),
            },
            {
                "name": "remove_dock_door",
                "description": "Remove a dock door by ID.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "door_id": {"type": "string", "description": "Door ID to remove"},
                    },
                    "required": ["door_id"],
                },
            },
            {
                "name": "set_column_grid",
                "description": (
                    "Set the structural column grid spacing. "
                    "Typical warehouse grids: 10-14m. Triggers alignment check."
                ),
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "spacing_x": {"type": "number", "description": "X spacing (meters)"},
                        "spacing_y": {"type": "number", "description": "Y spacing (meters)"},
                    },
                    "required": ["spacing_x", "spacing_y"],
                },
            },
            {
                "name": "set_building_footprint",
                "description": "Set the overall building dimensions.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "width": {"type": "number", "description": "Building X dimension (meters)"},
                        "depth": {"type": "number", "description": "Building Y dimension (meters)"},
                    },
                    "required": ["width", "depth"],
                },
            },
            {
                "name": "render_ascii",
                "description": (
                    "Generate a text-based top-down view of the current layout. "
                    "Shows zone boundaries, labels, dock doors, and metrics."
                ),
                "input_schema": {"type": "object", "properties": {}},
            },
            {
                "name": "get_layout_state",
                "description": "Return the complete current layout state as JSON.",
                "input_schema": {"type": "object", "properties": {}},
            },
            {
                "name": "validate",
                "description": (
                    "Run all validation checks: reachability, safety compliance, "
                    "and column grid alignment."
                ),
                "input_schema": {"type": "object", "properties": {}},
            },
        ]

    def dispatch_tool(self, tool_name: str, tool_input: dict) -> dict:
        """Dispatch a tool call from the LLM to the appropriate method.

        Returns the tool result as a JSON-serializable dict.
        """
        try:
            return self._dispatch_tool_inner(tool_name, tool_input)
        except Exception as e:
            return {"error": f"Tool '{tool_name}' failed: {e}. Check your input arguments."}

    def _dispatch_tool_inner(self, tool_name: str, tool_input: dict) -> dict:
        if tool_name == "generate_zone_specs":
            result = self.generate_zone_specs(ZoneSpecsInput.model_validate(tool_input))
            return result.model_dump()
        elif tool_name == "resize_zone":
            result = self.resize_zone(
                zone_id=tool_input["zone_id"],
                width=float(tool_input["width"]),
                depth=float(tool_input["depth"]),
            )
            return result.model_dump()
        elif tool_name == "remove_zone":
            result = self.remove_zone(zone_id=tool_input["zone_id"])
            return result.model_dump()
        elif tool_name == "add_adjacency":
            result = self.add_adjacency(
                zone_a_id=tool_input["zone_a_id"],
                zone_b_id=tool_input["zone_b_id"],
                strength=tool_input.get("strength", "required"),
            )
            return result.model_dump()
        elif tool_name == "remove_adjacency":
            result = self.remove_adjacency(
                zone_a_id=tool_input["zone_a_id"],
                zone_b_id=tool_input["zone_b_id"],
            )
            return result.model_dump()
        elif tool_name == "add_flow_connection":
            inp = FlowConnectionInput.model_validate(tool_input)
            result = self.add_flow_connection(inp)
            return result.model_dump()
        elif tool_name == "add_dock_door":
            inp = DockDoorInput.model_validate(tool_input)
            result = self.add_dock_door(inp)
            return result.model_dump()
        elif tool_name == "remove_dock_door":
            result = self.remove_dock_door(door_id=tool_input["door_id"])
            return result.model_dump()
        elif tool_name == "set_column_grid":
            result = self.set_column_grid(
                spacing_x=float(tool_input["spacing_x"]),
                spacing_y=float(tool_input["spacing_y"]),
            )
            return result.model_dump()
        elif tool_name == "set_building_footprint":
            result = self.set_building_footprint(
                width=float(tool_input["width"]),
                depth=float(tool_input["depth"]),
            )
            return result.model_dump()
        elif tool_name == "render_ascii":
            return {"ascii_layout": self.render_layout_ascii()}
        elif tool_name == "get_layout_state":
            return self.get_layout_state()
        elif tool_name == "validate":
            result = self.validate()
            return result.model_dump()
        else:
            return {"error": f"Unknown tool: {tool_name}"}
