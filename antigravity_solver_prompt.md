# Solver Track Build Spec — for Antigravity

**Read this whole file before writing any code. Every numeric constant and
formula below is FINAL — do not substitute your own values for anything
listed here.** If you need a parameter that genuinely isn't listed, stop
and flag it in a comment (`# ASSUMPTION NEEDED:`) instead of picking a
number silently. That's the one rule that matters most in this spec.

## 0. Scope — read this first

This is a **narrowed** task, not "build the whole project." The dataset
generator and the constraints list already exist — don't regenerate
either. Your job is exactly this pipeline, in this order:

1. Priority scoring (v1 rule-based, then v2 AHP)
2. OR-Tools CP-SAT model — hard constraints
3. Soft constraints / objective function
4. A schedule output that the existing Tkinter frontend can render as a Gantt chart

**Pre-solver validation (the Bouncer) is already built and working —
`bouncer.py` is in the repo. Don't rewrite it. Call
`validate_batch(requests, DIVISION_MACHINE_CAPACITY)` from it, drop
anything not `.accepted`, and only pass accepted requests + all Ghost
Tasks (Ghost Tasks skip the Bouncer entirely, per Section 13) into your
own pipeline.**

Team context: this project started as a 5-person SIH hackathon build.
Two of the five (data generator, data-access layer) have since left —
their tracks are done and their output files exist in the repo. What
remains is: this solver track, the Tkinter frontend, and the pitch deck.
This file only covers the solver track.

## 1. Reference files already in the repo — load these for full context

- `Block_Planning_Project_Brief.md` — the full architectural brief (16
  sections). Everything in this spec is extracted from it; if anything
  here seems to conflict with it, the brief wins and this file has a bug.
- `bouncer.py` — pre-solver validation, done, import it.
- `training_dataset.csv` / `.json` + `training_dataset_README.md` — 5000
  synthetic records for the Duration Prediction model (Section 11). Not
  your job unless you're also picking up the ML track.
- `live_demo_queue.csv` / `.json` + `live_demo_queue_README.md` — 70
  maintenance requests + 25 Ghost Tasks, unified in one list, with hand-
  built demo scenarios (`demo_scenario` field) exercising Mega Block,
  isolation conflict, DFC-only corridor, mixed-traffic corridor, and an
  emergency-vs-Ghost-Task near miss. **Use this as your integration test
  data** — every hard constraint and every objective-function term should
  be exercisable against it without modification.

## 2. Schema (Section 7, extended)

One flat record list, `record_type` field distinguishes the two kinds.

```
record_id, record_type ("maintenance_request" | "ghost_task"),
department, defect_type, priority_tier, section_id, section_label,
start_station, location_km, location_description, route_class,
traffic_density_gmt, requires_full_isolation, earliest_start_minute,
deadline_minute, day_of_week_window, is_night_block, weather, crew_size,
crew_experience, machines_required, requested_duration_minutes,
corridor_type, train_name, corridor_weight, demo_scenario
```

Key facts about this schema, already decided — don't relitigate:

- `route_class` (A/B/C/D/E, incl. `D Spl`/`E Spl`) is a property of the
  **section** — Indian Railways' real Permanent Way Manual speed/traffic
  classification. Same value for every request and every Ghost Task on
  that section. Used only for `Route_Criticality` (Section 4 below).
- `corridor_type` (High-Speed / Passenger / Goods) is a property of each
  **Ghost Task** (scheduled train) — never on a maintenance request. This
  is what feeds the corridor penalty (Section 6 below). Two fields that
  look similar; do not conflate them.
- Ghost Tasks always have `earliest_start_minute == deadline_minute` — a
  fixed instant (Hard Constraint #5).

## 3. Priority scoring — v1 rule-based (build first)

```
Total_Urgency_Score = Defect_Priority + Route_Criticality
```

**`Defect_Priority`** — not numerically specified in the brief; use this
table (steep separation between tiers, matches the tier-scaling logic
used everywhere else in the spec):

| `priority_tier` | `Defect_Priority` |
|---|---|
| Immediate Safety Hazard | 100 |
| Condition-Based | 50 |
| Routine | 10 |

**`Route_Criticality`** — not numerically specified in the brief;
combine `route_class` and `traffic_density_gmt` like this:

```
ROUTE_CLASS_BASE = {"A": 40, "B": 30, "C": 20, "D": 10, "E": 5}
# "D Spl" / "E Spl" → use the base letter's score (D, E) + 5
Route_Criticality = ROUTE_CLASS_BASE[base_letter(route_class)]
                     + (5 if route_class.endswith("Spl") else 0)
                     + min(traffic_density_gmt / 10, 20)
```

## 4. Priority scoring — v2 AHP upgrade (build second, if time allows)

```
Priority_Score = 0.5 × Safety_Risk + 0.3 × Route_Criticality + 0.2 × Asset_Degradation
```

Weights are locked exactly as given (0.5/0.3/0.2) — this is the one part
of priority scoring the brief already pins down numerically. `Safety_Risk`
comes from the manual slider (High/Med/Low → map to 1.0/0.6/0.2), and
`Asset_Degradation` from the 1–100% manual slider (÷100 to normalize).
`Route_Criticality` here should be normalized to 0–1 by dividing the
Section 3 formula's output by its max possible value (~65) so it's on the
same scale as the other two terms. Only applies to `defect_type ==
"Other"` requests (the manual-slider path); everything else uses v1.

**Audit trigger (Section 10, locked):** if `Priority_Score > 0.85`, route
to Chief Controller Audit Queue, withhold from solver until approved.

## 5. OR-Tools CP-SAT — Hard Constraints (Section 5, build third)

All eight, exactly as specified, all absolute (never penalties):

1. **Time Window:** `Task_Start ≥ Earliest_Start AND Task_End ≤ Deadline`.
2. **Safety Sequencing:** at `same_point` (see tolerance below), if either
   task has `requires_full_isolation = true`, that task must fully end
   before the other starts. Not a blanket Electrical-before-Civil rule —
   it's the per-task flag.
3. **Resource/Cumulative Limit:** sum of tasks needing a resource (e.g.
   tamping machines) in any hour ≤ division's total owned quantity. Reuse
   `DIVISION_MACHINE_CAPACITY` from `bouncer.py` — don't redefine it:
   `{"Civil": 6, "Electrical": 5, "Signal": 4}` (placeholder, flagged
   there already — keep the flag, don't silently treat it as final).
4. **No Spatial Overlap with live trains.**
5. **Ghost Task protection:** inject every Ghost Task as a Priority-0 task
   consuming 1 unit of Track Capacity, `Earliest_Start == Deadline`.
   Emergency exception: an Immediate Safety Hazard request tries a normal
   free slot within 24h first; only escalates to Chief Controller Audit
   Queue if the only feasible slot requires bumping a Ghost Task.
6. **Machinery Transit Time:** `travel_time = distance_km / machine_speed_kmph`.
   **`machine_speed_kmph` is not specified anywhere in the brief** — use
   `MACHINE_SPEED_KMPH = 30` (typical trolley/tamping-machine transit
   speed) as the placeholder, flagged the same way as
   `STRETCH_TOLERANCE_M`. State this to judges as an assumed operating
   parameter if asked, not a defended figure.
7. **Crew Fatigue:** no single crew scheduled > 8 active block-hours in
   any rolling 24-hour window. Tracked separately from machine limits.
8. **Bouncer** — already done, see Section 1 above. Don't reimplement.

**Location tolerance (Section 4/7, locked):**
```
STRETCH_TOLERANCE_M = 500
same_stretch(A, B) = abs(A.location_km - B.location_km) * 1000 <= STRETCH_TOLERANCE_M
same_point(A, B) = <the tighter case — use ~50m as the same_point threshold,
                     not separately specified in the brief; flag if you
                     tighten/loosen this>
```

**Mega Block / Total_Block_Time logic (Section 4, locked):**
```
if same_point(A, B):
    if A.requires_full_isolation or B.requires_full_isolation:
        Total_Block_Time = Duration_A + Duration_B   # sequential
    else:
        Total_Block_Time = MAX(Duration_A, Duration_B)
elif same_stretch(A, B):
    Total_Block_Time = MAX(Duration_A, Duration_B)
```

## 6. Soft Constraints / Objective Function (Section 6, build fourth)

```
cost(task) = duration × corridor_weight × night_multiplier(start_time)
             + delay_penalty_rate[priority_tier] × hours_waited
```

**Corridor penalty — per-Ghost-Task, not per-request (locked, this is the
fix already made):**
```
corridor_weight = {"High-Speed": 1000, "Passenger": 500, "Goods": 100}
block_penalty = Σ(corridor_weight[gt.corridor_type] for gt in ghost_tasks
                   if gt.time overlaps block_window)
```
Read `corridor_type` off each Ghost Task record directly — it's already
in the schema and already correctly populated in `live_demo_queue.json`
(forced to `Goods` on the two DFC-analog sections `SEC-012`/`SEC-014`,
mixed elsewhere). Don't derive it from anything else.

**Night Block bonus (locked):** `night_multiplier = 0.2` for blocks
00:00–04:00, applied only to the `duration × corridor_weight` term.

**`delay_penalty_rate[priority_tier]`** — not numerically specified in
the brief beyond "steep for Immediate, shallow for Routine," but the
brief's own worked example constrains it: a 2h/weight-500 Emergency must
prefer an 11am slot over a 2am slot despite the 80% night discount. Use:

| `priority_tier` | `delay_penalty_rate` |
|---|---|
| Immediate Safety Hazard | 60 |
| Condition-Based | 15 |
| Routine | 2 |

(Verify against the brief's worked example when you build this: 11am
cost = `2×500×1 + 60×2 = 1120`; 2am cost = `2×500×0.2 + 60×17 = 1220` —
11am wins, as required. If you retune these, re-check that inequality.)

**Overlap Bonus:** reduce cost score when two tasks land at the same
location/time — cap it via the resource limits in Hard Constraint #3 so
the solver can't group infinitely.

**Overrun/Clearance Buffer (locked):** auto-append 15 minutes after every
scheduled block before track capacity is released.

**Objective:** `Minimize Total Track Downtime` — this alone should pull
low-priority tasks into an already-open high-priority window; no
explicit "piggyback" rule needed.

## 7. Output contract (for the Tkinter frontend)

Produce a schedule as a list of `{request_id, section_id, location_km,
scheduled_start_minute, scheduled_end_minute, mega_block_group_id (null
if solo), cost_breakdown: {corridor_penalty, delay_penalty, night_discount_applied}}`.
Also emit an `infeasible` list (request_ids the solver couldn't place, per
Section 10 — this is a feature, not a bug, surface it, don't hide it) and
an `audit_queue` list (Chief Controller escalations from Sections 4/5/10).

## 8. Style, to match `bouncer.py`

Type-hinted, dataclasses for results, every module runnable standalone
(`if __name__ == "__main__":` block that runs against `live_demo_queue.json`
and prints a summary) so each piece is independently testable before
wiring them together. Comment every constant with the brief section
number it came from, and mark every assumed (not-brief-specified) constant
with `# ASSUMPTION:` so it's easy to grep for what still needs real numbers.
