"""Safety constraint validation for warehouse layouts."""

from __future__ import annotations

from warehousesmith.models.layout_state import LayoutState
from warehousesmith.models.zone import ZoneType
from warehousesmith.tools.tool_schemas import ValidationCheck, ValidationResult

HAZMAT_SEPARATION_M = 10.0
MIN_AISLE_WIDTH_M = 3.5
MAX_EGRESS_DISTANCE_M = 60.0


def check_hazmat_separation(state: LayoutState) -> ValidationResult:
    """Hazmat storage must not be adjacent to office/admin or pick/pack zones."""
    checks: list[ValidationCheck] = []

    hazmat_zones = [
        (zid, pz)
        for zid, pz in state.placed_zones.items()
        if pz.spec.zone_type == ZoneType.HAZMAT_STORAGE
    ]

    occupied_types = {ZoneType.OFFICE_ADMIN, ZoneType.PICK_PACK}

    for hz_id, hz_pz in hazmat_zones:
        for zid, pz in state.placed_zones.items():
            if zid == hz_id or pz.spec.zone_type not in occupied_types:
                continue
            # Check edge-to-edge distance (using center-to-center minus half-dimensions)
            dist = hz_pz.bbox.center.manhattan_distance(pz.bbox.center)
            min_sep = (
                (hz_pz.bbox.width + pz.bbox.width) / 2
                + (hz_pz.bbox.depth + pz.bbox.depth) / 2
            ) / 2  # Approximate edge-to-edge
            effective_dist = max(0, dist - min_sep)

            if effective_dist < HAZMAT_SEPARATION_M:
                # Also check if they share an edge (which means 0 separation)
                shared = hz_pz.bbox.shared_edge_length(pz.bbox)
                if shared > 0:
                    checks.append(
                        ValidationCheck(
                            name="hazmat_separation",
                            passed=False,
                            message=(
                                f"Hazmat zone '{hz_id}' is adjacent to "
                                f"'{zid}' ({pz.spec.zone_type.value}). "
                                f"Minimum separation: {HAZMAT_SEPARATION_M}m"
                            ),
                        )
                    )

    if not checks:
        checks.append(
            ValidationCheck(
                name="hazmat_separation",
                passed=True,
                message="Hazmat separation requirements met",
                severity="info",
            )
        )

    return ValidationResult(
        all_passed=all(c.passed for c in checks), checks=checks
    )


def check_minimum_aisle_widths(state: LayoutState) -> ValidationResult:
    """Main aisle zones must be at least 3.5m wide (forklift clearance)."""
    checks: list[ValidationCheck] = []

    for zid, pz in state.placed_zones.items():
        if pz.spec.zone_type != ZoneType.MAIN_AISLE:
            continue
        min_dim = min(pz.bbox.width, pz.bbox.depth)
        if min_dim < MIN_AISLE_WIDTH_M:
            checks.append(
                ValidationCheck(
                    name="aisle_width",
                    passed=False,
                    message=(
                        f"Main aisle '{zid}' narrowest dimension is {min_dim:.1f}m, "
                        f"minimum is {MIN_AISLE_WIDTH_M}m for forklift clearance"
                    ),
                )
            )

    if not checks:
        checks.append(
            ValidationCheck(
                name="aisle_width",
                passed=True,
                message="All main aisles meet minimum width requirements",
                severity="info",
            )
        )

    return ValidationResult(
        all_passed=all(c.passed for c in checks), checks=checks
    )


def check_dock_exterior(state: LayoutState) -> ValidationResult:
    """Loading dock and shipping zones must be on the building perimeter."""
    checks: list[ValidationCheck] = []

    for zid, pz in state.placed_zones.items():
        if pz.spec.zone_type.must_be_exterior and not pz.is_exterior:
            checks.append(
                ValidationCheck(
                    name="dock_exterior",
                    passed=False,
                    message=(
                        f"Zone '{zid}' ({pz.spec.zone_type.value}) must be on "
                        f"the building perimeter but has no exterior edges"
                    ),
                )
            )

    if not checks:
        checks.append(
            ValidationCheck(
                name="dock_exterior",
                passed=True,
                message="All dock/shipping zones are on the building perimeter",
                severity="info",
            )
        )

    return ValidationResult(
        all_passed=all(c.passed for c in checks), checks=checks
    )


def run_all_safety_checks(state: LayoutState) -> list[ValidationResult]:
    """Run all safety checks and return results."""
    return [
        check_hazmat_separation(state),
        check_minimum_aisle_widths(state),
        check_dock_exterior(state),
    ]
