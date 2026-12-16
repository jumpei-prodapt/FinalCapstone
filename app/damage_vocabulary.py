"""The damage stage's vocabulary (ADR-047, ADR-058): the parts, damage types and severity
scale the model answers in. app/damage.py maps a reply onto it, and the comparison with
the estimate (app/damage_estimate.py, ADR-146) matches estimate lines onto its parts.
"""

from __future__ import annotations

from app.schemas import Severity

# The vocabulary the stage answers in. Anything else the model names becomes OTHER.
OTHER = "other"
PARTS = frozenset(
    {
        "front_bumper", "rear_bumper", "bonnet", "boot_lid", "tailgate", "roof", "grille",
        "windscreen", "rear_windscreen", "side_window", "number_plate",
        "front_door_left", "front_door_right", "rear_door_left", "rear_door_right",
        "front_fender_left", "front_fender_right", "quarter_panel_left", "quarter_panel_right",
        "headlamp", "headlamp_left", "headlamp_right", "fog_lamp",
        "tail_lamp", "tail_lamp_left", "tail_lamp_right",
        "side_mirror", "side_mirror_left", "side_mirror_right", "wheel", "tyre", "sill", OTHER,
    }
)  # fmt: skip
DAMAGE_TYPES = frozenset({"dent", "scratch", "crack", "broken", "missing", "deformation", OTHER})
SEVERITY_RANK: dict[Severity, int] = {"unclear": 0, "minor": 1, "moderate": 2, "severe": 3}

__all__ = ["DAMAGE_TYPES", "OTHER", "PARTS", "SEVERITY_RANK"]
