"""Column grid alignment validation."""

from __future__ import annotations

from warehousesmith.models.layout_state import LayoutState
from warehousesmith.tools.tool_schemas import ValidationCheck, ValidationResult


def check_column_grid_alignment(state: LayoutState) -> ValidationResult:
    """Check how many zones align with the structural column grid."""
    checks: list[ValidationCheck] = []

    if not state.placed_zones:
        return ValidationResult(
            all_passed=True,
            checks=[
                ValidationCheck(
                    name="column_grid",
                    passed=True,
                    message="No zones to check",
                    severity="info",
                )
            ],
        )

    aligned = 0
    misaligned_zones = []

    for zid, pz in state.placed_zones.items():
        if state.column_grid.is_aligned(pz.bbox):
            aligned += 1
        else:
            misaligned_zones.append(zid)

    total = len(state.placed_zones)
    ratio = aligned / total if total > 0 else 1.0

    if ratio >= 0.8:
        checks.append(
            ValidationCheck(
                name="column_grid",
                passed=True,
                message=f"{aligned}/{total} zones aligned with column grid ({ratio:.0%})",
                severity="info",
            )
        )
    else:
        checks.append(
            ValidationCheck(
                name="column_grid",
                passed=False,
                message=(
                    f"Only {aligned}/{total} zones aligned ({ratio:.0%}). "
                    f"Misaligned: {misaligned_zones}"
                ),
                severity="warning",
            )
        )

    return ValidationResult(all_passed=ratio >= 0.8, checks=checks)
