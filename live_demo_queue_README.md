# live_demo_queue — Data Dictionary

70 maintenance requests + 25 Ghost Tasks (95 records total), unified in one
list per Section 7 ("Live trains are represented in the *same* request
list, as Ghost Tasks"). This is the **live-demo / solver-input** dataset —
distinct from `training_dataset.csv/json`, which is only for training the
Duration Prediction model. Nothing here has an `actual_duration_minutes`
label, because in a live demo that value doesn't exist yet — it's what the
Duration Prediction model (or the ±15% rule-based fallback) is supposed to
produce at demo time, not something to hardcode in advance.

Reproducible: Python `random` seed 7 — rerun `generate_demo_queue.py` for
the identical set. (Training set used seed 42; kept different on purpose.)

## Schema

One flat table, `record_type` distinguishes the two kinds of row. Fields
that don't apply to a given `record_type` are blank/null, same pattern as
`safety_risk_manual` etc. in the training set.

| Field | Applies to | Notes |
|---|---|---|
| `record_id` | both | `DEMO-REQ-###` or `DEMO-GHOST-###` |
| `record_type` | both | `maintenance_request` / `ghost_task` |
| `department`, `defect_type` | requests only | |
| `priority_tier` | both | requests get the usual 3 tiers; every Ghost Task is `"Priority-0 (Live Train)"` per Hard Constraint #5 |
| `section_id`, `section_label`, `start_station`, `location_km`, `location_description` | both | same 20-section table as `training_dataset` |
| `route_class`, `traffic_density_gmt` | both | property of the **section**, not the request — real IR classification (Permanent Way Manual Group A–E), shared by every request/train on that section |
| `requires_full_isolation` | requests only | `False` on Ghost Tasks — not a meaningful flag for a train |
| `earliest_start_minute`, `deadline_minute` | both | for requests, the Time Window; for Ghost Tasks the two are **always equal** — a fixed instant, per Hard Constraint #5 |
| `day_of_week_window` | requests | flexible window, width scales by tier, same rule as the training set |
| `is_night_block` | both | requests: random flag; Ghost Tasks: derived from whether the scheduled minute falls 00:00–04:00 |
| `weather`, `crew_size`, `crew_experience`, `machines_required`, `requested_duration_minutes` | requests only | null on Ghost Tasks |
| `corridor_type` | **Ghost Tasks only** | `High-Speed` / `Passenger` / `Goods` — see below. Always null on maintenance requests; it was moved off the request entirely per the corridor-weight fix |
| `train_name` | Ghost Tasks only | flavor text for the Gantt view (e.g. "Vande Bharat Express", "BOXN Coal Rake") |
| `corridor_weight` | Ghost Tasks only | looked up from `corridor_type`: High-Speed/VIP = 1000, Passenger/Express = 500, Goods/Freight = 100 |
| `demo_scenario` | both | see below — not a solver input, just a label for picking talking points during the pitch |

## How `corridor_type` is populated

Never user-entered — it comes from the same place the rest of the Ghost
Task list comes from: the mocked, static COA timetable feed (Section 13).
Generation logic:

- **`SEC-012` and `SEC-014`** (the two highest-GMT, Route-A trunk sections)
  are the synthetic **DFC-analog corridors** — every Ghost Task there is
  forced to `corridor_type = "Goods"`. This is a stand-in for "this stretch
  is dedicated-freight-only," matching the real justification (Eastern DFC
  fully operational since late 2023/early 2024; Western DFC completed and
  marked operational March 31, 2026) — **not** a claim that these two
  synthetic sections sit on the real DFC alignment. Same honesty flag the
  brief already applies to `STRETCH_TOLERANCE_M` and the section lengths.
- **Every other section**: sampled, weighted by the section's `route_class`
  — Route A/B trunk lines skew toward mixed traffic (15% High-Speed / 55%
  Passenger / 30% Goods); Route C/D/E branch lines skew Goods-heavy (0% /
  40% / 60%), since real high-speed and express services don't run on
  low-class branch track.

## Demo scenarios (`demo_scenario` tag)

Hand-built, not random — pull these out specifically when demoing a
feature:

| Tag | Rows | What it shows |
|---|---|---|
| `mega_block_opportunity` | 2 | Civil + Signal, same stretch, neither needs isolation → real `MAX()` saving |
| `isolation_conflict_same_point` | 2 | Electrical(isolation) + Civil at the same point → sequential, Hard Constraint #2 |
| `dfc_corridor_request` | 4 | a request on a DFC-analog section, surrounded only by `Goods` Ghost Tasks — the static-category exception |
| `mixed_traffic_corridor` | 4 | a request on a busy trunk section overlapping High-Speed + Passenger + Goods Ghost Tasks — the per-train `block_penalty` sum in action |
| `emergency_vs_ghost_task_near_miss` | 3 | an Immediate Safety Hazard request whose only free slot brushes a scheduled train — Hard Constraint #5's audit-queue escalation path |
| `night_block_candidate` | 1 | Routine/low-priority — cheap to push into the 00:00–04:00 window for the Night Block bonus |
| `normal` | 79 | ordinary fill, random across sections/departments |
