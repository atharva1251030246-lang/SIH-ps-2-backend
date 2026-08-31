"""
The Bouncer — pre-solver validation (Hard Constraint #8).

"Before any request reaches the solver, reject anything whose resource
need exceeds total division capacity (e.g. asking for 4 machines when
the division only owns 3). One impossible request can crash or block
the entire solve, so this has to be caught upstream."  — Brief Section 5.8

This module does NOT touch priority scoring, Mega Block logic, or
OR-Tools. It runs once, per request, before any of that — pure
structural + resource sanity checking. Ghost Tasks skip it entirely
(they're injected directly, not user-submitted).
"""
from dataclasses import dataclass, field

# ---------------------------------------------------------------
# PLACEHOLDER division capacities — not sourced from a real IR
# division inventory, same honesty flag as STRETCH_TOLERANCE_M.
# Swap these for real numbers before the demo if anyone on the team
# has them; otherwise state clearly to judges that these are assumed
# operating parameters.
# ---------------------------------------------------------------
DIVISION_MACHINE_CAPACITY = {
    "Civil": 6,
    "Electrical": 5,
    "Signal": 4,
}

VALID_DEPARTMENTS = set(DIVISION_MACHINE_CAPACITY)
VALID_TIERS = {"Immediate Safety Hazard", "Condition-Based", "Routine"}

REQUIRED_FIELDS = [
    "record_id", "department", "priority_tier", "section_id",
    "location_km", "requires_full_isolation", "earliest_start_minute",
    "deadline_minute", "machines_required",
]


@dataclass
class BouncerResult:
    record_id: str
    accepted: bool
    reasons: list = field(default_factory=list)


def validate_request(request: dict, capacities: dict = None) -> BouncerResult:
    """Validate a single maintenance request. Ghost Tasks (record_type ==
    'ghost_task') should never be passed in here — they bypass the Bouncer
    by design (Section 13: static, mocked, injected directly)."""
    capacities = capacities or DIVISION_MACHINE_CAPACITY
    rid = request.get("record_id", "<no id>")
    reasons = []

    if request.get("record_type") == "ghost_task":
        return BouncerResult(rid, True, ["Ghost Task — Bouncer not applicable, passed through"])

    # 1. Structural completeness
    for field_name in REQUIRED_FIELDS:
        val = request.get(field_name, None)
        if val is None or val == "":
            reasons.append(f"missing required field: {field_name}")

    if reasons:  # can't safely typecheck below if fields are missing
        return BouncerResult(rid, False, reasons)

    # 2. Type/range sanity
    department = request["department"]
    if department not in VALID_DEPARTMENTS:
        reasons.append(f"unknown department: {department!r}")

    tier = request["priority_tier"]
    if tier not in VALID_TIERS:
        reasons.append(f"unknown priority_tier: {tier!r}")

    try:
        loc = float(request["location_km"])
        if loc < 0:
            reasons.append(f"location_km cannot be negative: {loc}")
    except (TypeError, ValueError):
        reasons.append(f"location_km not numeric: {request['location_km']!r}")

    try:
        earliest = int(request["earliest_start_minute"])
        deadline = int(request["deadline_minute"])
        if earliest > deadline:
            reasons.append(f"earliest_start_minute ({earliest}) is after deadline_minute ({deadline})")
    except (TypeError, ValueError):
        reasons.append("earliest_start_minute/deadline_minute not numeric")

    # 3. Hard Constraint #8 itself — the actual resource-capacity check
    try:
        machines_needed = int(request["machines_required"])
        cap = capacities.get(department)
        if cap is not None and machines_needed > cap:
            reasons.append(
                f"machines_required ({machines_needed}) exceeds {department} "
                f"division capacity ({cap}) — INFEASIBLE, never reaches solver"
            )
        if machines_needed < 0:
            reasons.append(f"machines_required cannot be negative: {machines_needed}")
    except (TypeError, ValueError):
        reasons.append(f"machines_required not numeric: {request['machines_required']!r}")

    return BouncerResult(rid, len(reasons) == 0, reasons or ["ok"])


def validate_batch(requests: list, capacities: dict = None) -> list:
    return [validate_request(r, capacities) for r in requests]


if __name__ == "__main__":
    import json

    for label, path in [
        ("live_demo_queue", "/home/claude/live_demo_queue.json"),
        ("training_dataset", "/mnt/user-data/uploads/training_dataset.json"),
    ]:
        with open(path) as f:
            data = json.load(f)
        results = validate_batch(data, DIVISION_MACHINE_CAPACITY)
        rejected = [r for r in results if not r.accepted]
        passed_ghost = [r for r in results if "Ghost Task" in (r.reasons[0] if r.reasons else "")]
        print(f"\n=== {label}: {len(data)} records ===")
        print(f"  accepted: {sum(r.accepted for r in results)}")
        print(f"  rejected: {len(rejected)}")
        if rejected:
            print("  rejection reasons (first 10):")
            for r in rejected[:10]:
                print(f"    {r.record_id}: {r.reasons}")
