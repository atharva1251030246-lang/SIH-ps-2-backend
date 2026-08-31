# AI-Powered Automatic Block Planning — Full Project Brief

**Purpose of this document:** This is a complete, self-contained brief on the project. Anyone on the team can paste this whole file into any AI assistant (Claude, ChatGPT, etc.) and that AI will have the full context — the problem, every architectural decision made, why each decision was made over the alternatives, and exactly what's being built for the demo. No prior conversation history is needed to understand or extend anything in here.

---

## 0. Quick Context

- **Competition:** Smart India Hackathon (SIH)
- **Problem Statement:** AI-Powered Automatic Block Planning to Maximize Asset Availability for Train Operations on Indian Railways
- **What we're building:** A prototype (not production software) that shows the *system design* working end-to-end on synthetic data — a scheduler that plans railway maintenance windows across departments smartly instead of the current siloed, manual process.

---

## 1. The Problem We're Solving

Indian Railways' fixed infrastructure — track (Engineering/Civil), overhead electric power (Traction Distribution/Electrical), and Signal & Telecommunication — is maintained by three separate departments. Each department requests its own maintenance "blocks" (a window where trains are stopped or power is cut so work can happen safely) through a system called BDMS, but the three departments plan **independently**, with no cross-department visibility. The direct consequence: the same stretch of track can get shut down on three separate days for three separate departments, when the work could often have happened in one shared window.

Two key definitions:
- **Traffic Block** — a window where trains are stopped so Civil can safely repair rails.
- **Power Block** — a window where the 25kV overhead line (OHE) is shut off so Electrical/TRD can work safely; this also stops any electric train.

**The core conflict:** Operations wants 100% track uptime; Maintenance needs planned downtime to prevent failures. It's a zero-sum fight over "track availability (time)." The system has to arbitrate this fairly and provably, not just optimize blindly — freight moves the most revenue, but passenger delay generates the most public/political backlash, and the system has to weigh these differently rather than treating them as equal.

This directly maps to the PS's three "Expected Solution" points: (1) integrating with corridor/block availability data, (2) using AI/ML to prioritize maintenance by criticality/urgency/impact, and (3) optimizing block scheduling. See Section 14 for exactly how our architecture satisfies each of these.

---

## 2. System Architecture: The "Two-Brain" Model

This is the central design decision everything else hangs off of.

- **Brain 1 — AI/ML predictive layer.** Runs *before* scheduling. Its job is to figure out what's urgent and how long things will actually take, using learned models on historical/sensor data.
- **Brain 2 — OR/constraint solver.** Does the *actual* scheduling. This is Google OR-Tools (CP-SAT), a mathematical optimization engine — never a neural net.

**Rule: ML predicts, Operations Research schedules.** ML is never allowed to directly generate the timetable or override the solver. The reasoning: a scheduling decision has to be deterministic and provably safe (you can't ship a maintenance schedule that "probably" doesn't put a train through an active work zone), so the actual assignment of blocks to time slots is 100% mathematical optimization, not probabilistic. We deliberately call this an "Operations Research Optimization Engine" rather than "Generative AI" when presenting to judges — it's more accurate and more credible to anyone with an ops-research background.

---

## 3. Priority & Urgency Scoring

**Why this is hard:** if you let people self-report urgency on a generic 1–10 scale, everything becomes an "Emergency" — humans will game any subjective label. Urgency needs to be domain-grounded, not a slider people can max out.

**Data model requirement:** every request carries a **Time Window** (earliest start + deadline), never a single fixed date — this is what gives the solver room to actually optimize instead of just following a checklist.

**v1 — rule-based mapping (what we're building for the MVP):**
- Priority categories are physically grounded, not arbitrary numbers:
  - **Immediate Safety Hazard** — fix within 24 hours
  - **Condition-Based / Deteriorating** — 7–14 day deadline
  - **Routine / Cyclic** — 30-day flexible window
- Each department (Civil / Signal / Electrical) has a dropdown of defect types, and each defect type maps to a fixed priority category.
- Track/route criticality is scored *separately* from defect type, using `Route_Class` (A/B/C/D speed classification) and `Traffic_Density_GMT` (Gross Million Tonnes) — this is what breaks ties when two different tracks both file a "Priority 1" request.
- `Total_Urgency_Score = Defect_Priority + Route_Criticality`

**v2 upgrade (no historical data needed, still deterministic):**
- AHP-style weighted heuristic: `Priority_Score = W1×Safety_Risk + W2×Route_Criticality + W3×Asset_Degradation`, with example weights 0.5 / 0.3 / 0.2, producing a continuous 0.0–1.0 score instead of a discrete bucket.
- Inputs must be constrained (sliders/dropdowns), never free text: Traffic Density (GMT), Asset Degradation Level (1–100%), Safety Hazard Risk (High/Med/Low).

**Important:** the rule-based lookup and the AHP formula are both computationally cheap (near-instant) and are **not** the system's performance bottleneck — and neither of them is "AI." They're hand-specified logic. This matters for Section 11 below, because the PS explicitly requires a *learned* model somewhere in the prioritization path, and neither of these satisfies that on their own.

---

## 4. Scheduling Engine & "Mega Block" Logic

The scheduling engine is Google OR-Tools, specifically the **CP-SAT solver** — the industry standard for this class of problem. We are not hand-rolling a scheduler with nested if-statements, and we are not using deep learning here — scheduling has to be deterministic and provably safe.

**The core efficiency idea — "Mega Block" / "Shadow Block":** instead of scheduling each department's requests sequentially, schedule multiple departments' requests to *overlap* in the same time/location window.

- **Location matching uses a tolerance, not exact equality** — two real-world chainages will basically never match exactly. `same_stretch(A, B) = abs(A.location_km − B.location_km) * 1000 ≤ STRETCH_TOLERANCE_M` (default 500m — a working parameter, not a cited regulation; no verified RDSO figure for worksite spacing was found, so be ready to state this as an assumed operating parameter, not a defended standard, if a judge asks). `same_point(A, B)` is the tighter case — effectively the same working spot within that stretch.
- **Total_Block_Time depends on whether the pair must be sequenced, not just on location:**
  ```
  if same_point(A, B):
      if A.requires_full_isolation or B.requires_full_isolation:
          Total_Block_Time = Duration_A + Duration_B   # sequential — Hard Constraint #2
      else:
          Total_Block_Time = MAX(Duration_A, Duration_B)
  elif same_stretch(A, B):
      Total_Block_Time = MAX(Duration_A, Duration_B)
  ```
  `requires_full_isolation` is a flag on the task/defect type — defaults `true` for any Electrical task touching live OHE, unless a specific defect type is explicitly marked safe. It is **not** a blanket "Electrical + Civil always sequence" rule. Two isolation-required tasks at the exact same point stay sequential (e.g. Civil 4h + Electrical 3h at the same spot = 7h, not 4h) — the saving there is one consolidated block event instead of two separate BDMS requests/days, not shorter downtime. Tasks at the same stretch but different points, or that don't require isolation even at the same point, get the real MAX() saving.
- **Worked example (independent pair, genuine time saving):** two separate-day blocks = 4h + 2h = 6h total downtime. The same two tasks scheduled to overlap on the same stretch, neither requiring isolation = MAX(4,2) = 4h total downtime. That 2-hour saving, multiplied across a week of requests, is the entire value proposition of the system.
- A lower-priority task can piggyback for free inside a higher-priority task's already-approved downtime window.
- The solver gets an "Overlap Bonus" — a scoring boost for grouping overlapping geographic requests together — but it must **not** be allowed to group tasks infinitely into one giant block; real-world resource limits (machines, crew) cap how much can actually be grouped.
- The **Objective Function is simply "Minimize Total Track Downtime."** This alone is sufficient to naturally pull low-priority tasks into an already-open high-priority window — we don't need an explicit "put B on Day 1" rule; it falls out of the optimization.

---

## 5. Hard Constraints (must never be broken)

These are constraints the solver treats as absolute — violating any one of these produces an invalid/unsafe schedule, so they're modeled as hard constraints in CP-SAT, not penalties.

1. **Time Window:** `Task_Start ≥ Earliest_Start` AND `Task_End ≤ Deadline`.
2. **Safety Sequencing:** at the exact same working point (`same_point`), if either task has `requires_full_isolation = true` (default for any Electrical task touching live OHE), that task must *fully end* before the other starts — you can't have workers on the track while there's any ambiguity about power isolation. This is a per-task-type flag, not a blanket "Electrical before Civil" rule: an Electrical task explicitly marked safe (no live-wire risk) can run alongside Civil at the same point.
3. **Resource / Cumulative Limit:** the sum of tasks needing a given resource (e.g. tamping machines) in any given hour ≤ the total quantity the division actually owns.
4. **No Spatial Overlap with live trains:** no train can be scheduled on a section during an active block on that section.
5. **Live Train Protection ("Ghost Tasks"):** scheduled trains are injected into the model as Priority-0 tasks with `Earliest_Start == Deadline` (i.e. a fixed instant), consuming 1 unit of "Track Capacity." This makes it *mathematically impossible* for the solver to schedule maintenance over a train, using the same resource-capacity rule that already stops two maintenance tasks from double-booking one machine (Hard Constraint #3) — no separate "check against the timetable" logic needed. **Emergency exception:** the solver still tries to fit Immediate Safety Hazard requests into a normal free slot within their 24h deadline first. It only escalates to the Chief Controller Audit Queue (Section 10) if the *only* feasible slot would require bumping a Ghost Task — holding a live train is a human decision, never one the solver makes unilaterally.
6. **Machinery Transit Time:** a machine can't teleport between distant KM markers — the next task's start time must account for travel time = distance ÷ machine speed.
7. **Crew Fatigue / Human Resource limit:** no single crew may be scheduled for more than 8 active block-hours within any rolling 24-hour window. This is tracked separately from machine limits.
8. **Pre-Solver Validation ("the Bouncer"):** before any request reaches the solver, reject anything whose resource need exceeds total division capacity (e.g. asking for 4 machines when the division only owns 3). One impossible request can crash or block the entire solve, so this has to be caught upstream.

---

## 6. Soft Constraints (the Objective Function)

These are the things the solver *optimizes for*, expressed as penalties/bonuses in the cost function rather than hard rules.

- **Maximize Overlap:** reduce the cost score whenever two tasks land at the same location/time.
- **Minimize Delay Penalty:** a penalty that grows the longer a task is delayed past its earliest start, **scaled by priority tier**: `delay_penalty_rate[priority_tier] × hours_waited` — steep for Immediate Safety Hazard, shallow for Routine. It has to scale by tier, not just apply to low-priority work, because this is the term that stops the Night Block bonus below from parking an emergency at 2am purely to collect a discount.
- **Corridor Penalty Weights — calculated per affected train, not per static request category.** Real track sections carry mixed traffic (a Vande Bharat, a Marathwada Express, and a coal rake can all share the same stretch), so the weight lives on each individual scheduled train (Ghost Task), not as a fixed label on the maintenance request itself: `block_penalty = Σ(corridor_weight[train.type] for train in ghost_tasks if train.time overlaps block_window)`. Weights: High-Speed/VIP = **1000**, Standard Passenger/Express = **500**, Goods/Freight = **100**. *(Exception: the Eastern and Western Dedicated Freight Corridors are real, separate freight-only infrastructure — Eastern DFC has been fully operational since February 2024, and the Western DFC was completed and marked operational on March 31, 2026 — so a static "Goods" category is actually accurate on those two specific lines. Everywhere else on the network, mixed traffic is the norm and the per-train calculation applies.)*
- **"Night Block" bonus:** an 80% penalty reduction (`night_multiplier = 0.2`) applied **only** to the `duration × corridor_weight` term for blocks scheduled 00:00–04:00 — it does not touch the delay-penalty term above. Combined objective: `cost(task) = duration × corridor_weight × night_multiplier(start_time) + delay_penalty_rate[priority_tier] × hours_waited`.
  **Worked example — why the delay term has to scale by tier:** a 2h, weight-500 Emergency reported at 9am has a free 11am slot and a free 2am slot, both inside its 24h deadline. 11am costs `2×500×1 + steep_rate×2`; 2am costs `2×500×0.2 + steep_rate×17`. With a steep enough emergency rate, the 17-hour wait swamps the discount and 11am wins. Run the same two slots for a Routine task with a shallow rate and 2am still wins, correctly. Exact rate constants need tuning once real requests run through it, but without both terms present, nothing stops the night discount from outranking urgency regardless of priority.
- **Overrun / Clearance Buffer:** auto-append ~15 minutes after every scheduled block before track capacity is considered released, to absorb real-world overruns before the next train arrives.

---

## 7. Data Model / Schema

**v2 finalized mandatory fields** (this is the schema every module — data generator, data layer, solver, frontend — must agree on):

- `request_id`
- `department`
- `location_km` (exact chainage, e.g. `42.350` — needed for the transit-time math in Section 5 and for every location-tolerance comparison)
- `section_label` (human-readable, e.g. "Manmad–Nashik section") — UI/Gantt display only, never used in solver math; a raw KM number means nothing to a judge glancing at the screen
- `requires_full_isolation` (bool, on the task/defect type) — defaults `true` for any Electrical task touching live OHE, unless a specific defect type is explicitly marked safe; drives the Safety Sequencing / Mega Block logic in Sections 4 and 5
- `duration_minutes`
- `time_window` — `[earliest_start_minute, deadline_minute]`, relative to week start
- `machines_required`
- `earliest_start_day` / `deadline_day` (or the minute-based equivalent above)

`corridor_type` (High-Speed / Passenger / Goods) lives on each **Ghost Task** (scheduled train), not on the maintenance request — see the per-train corridor-weight calculation in Section 6.

**Location tolerance parameter:** `STRETCH_TOLERANCE_M = 500` (default) — used everywhere "same location" is checked (`same_stretch()`, Section 4). A working parameter for the prototype, not a cited regulation.

Live trains are represented in the *same* request list, as "Ghost Tasks" (see Hard Constraint #5).

---

## 8. Tech Stack (final, and why)

- **Backend: Python** — required for Google OR-Tools and the ML libraries; Node.js isn't suitable for this kind of heavy optimization math.
- **Solver: Google OR-Tools, CP-SAT** — industry standard; deliberately not a hand-rolled scheduling algorithm.
- **Scoring layer:** rule-based mapping and/or the AHP weighted heuristic — not a trained neural net (see Section 3).
- **Frontend: Tkinter desktop app** — switched from an original React + Gantt-chart-library plan, for build speed and built-in offline capability.
- **Data layer: static JSON mock files** simulating TMS/SMMS/TDMS/COA — switched from an original PostgreSQL plan (MongoDB was also briefly considered); both were dropped for time. **There is no real database in this build.** Any "database connection" task should be understood as building the load/query/write layer over these JSON files, not standing up an actual DB.
- **Performance note:** the central OR-Tools solver can handle heavy computation (tens of thousands of constraints) without server-load issues — the real bottleneck is the solver's search itself, not the scoring layer, whether that layer is rule-based or a small trained model.
- **Low-network handling:** the offline-capable Tkinter thick client lets engineers draft/queue requests offline and sync once connectivity returns.

---

## 9. MVP Scope

**Must include:**
- Synthetic data generator (50–100 requests across the 3 departments)
- A working OR-Tools solver producing Mega Blocks
- A request-submission form
- A Gantt-chart schedule view
- A "scorecard" comparing manual vs. AI-optimized downtime hours

**Must exclude:**
- Live train tracking / COA API integration (faking live data would break demo reliability — see Section 13)
- Mobile apps
- Complex login/auth — hardcode 3 fixed roles instead: Civil Admin, Electrical Admin, Chief Controller
- Simulating live train movement — assume a fixed available track window instead, to avoid overcomplicating the constraint model

**If ML time-constrained:** fall back to a rule-based "predictive baseline" (±15% variance on requested duration) instead of a trained model, and put the saved time into the OR-Tools solver itself. The solver working end-to-end matters more than the ML layer existing.

---

## 10. Edge Cases & Human-Factor Handling

- **Early completion:** a worker taps a "Release Block" toggle (Active → Completed) to update the live dashboard — this must **not** trigger automatic re-optimization of the whole week's schedule; that's too operationally risky to do live.
- **Unlisted maintenance type:** an "Other (Specify)" option on the defect dropdown. Selecting it exposes the manual AHP sliders (Degradation, Safety Risk, Traffic Density) instead of the fixed rule-based lookup.
- **Anti-gaming for "Other":** defaults to Priority 3 (Routine) unless the user explicitly checks "Request Chief Controller Emergency Escalation" — which routes it to a manual-approval Audit Queue instead of straight to the solver.
- **v2 audit trigger:** if a manual-override AHP score exceeds **0.85**, it's automatically routed to the Chief Controller Audit view and withheld from the solver until approved.
- **Resource conflict** (e.g. 4 machines needed, only 3 exist): the solver uses a Cumulative Constraint to stagger multiple Priority-1 tasks across different hours within their deadline, instead of double-booking.
- **If physically impossible even after staggering:** the solver returns status `INFEASIBLE` — this is treated as a **feature**, not a bug. The UI highlights unschedulable tasks in red and prompts a manual "borrow from adjacent division" alert.
- **Worker safety near live wires:** solved either through spatial separation (different points within the same stretch, beyond `STRETCH_TOLERANCE_M`) or sequence dependency (`requires_full_isolation` forces the isolation step to fully complete before the other task starts at the same point) — see Hard Constraint #2.
- **Emergency vs. a live train:** an Immediate Safety Hazard request tries a normal free slot within its 24h deadline first; it only reaches the Chief Controller Audit Queue if bumping a scheduled train (a Ghost Task) is the only feasible option — see Hard Constraint #5.

---

## 11. AI/ML Layer — Where "AI-Powered" Actually Gets Satisfied

This section exists because of a real gap: the pipeline described in Sections 3–6 (rule-based mapping + AHP + OR-Tools) is entirely deterministic — **none of it is actual machine learning.** The PS explicitly requires AI/ML for prioritization (Expected Solution point 2), so at least one genuinely learned model has to sit upstream of the solver. Framing: **"ML predicts, Operations Research schedules"** — ML must never replace or override the solver itself (Section 2).

Four components, in build-priority order:

1. **Duration Prediction** (build this first — fastest, most demo-friendly)
   - Regression model (`RandomForestRegressor` / `XGBoost`) predicting actual repair duration from department, defect_type, section_id, route_class, day_of_week, crew_size, and a synthetic weather flag.
   - Trained on ~500–1000 synthetic historical records, with randomized category-dependent noise added on top of the requested duration as the label.
   - Output feeds directly into the `duration_minutes` field before the request reaches OR-Tools — gives a demo-friendly "requested vs. predicted" comparison.

2. **Predictive Maintenance / Anomaly Detection** (add next if time allows)
   - `IsolationForest` on synthetic sensor streams (vibration, rail temperature, OHE tension) to auto-generate high-priority requests *before* a human files one.
   - Trained on a synthetic normal baseline plus injected anomalies (spikes/drifts) for a handful of "failing" assets.
   - Anomaly-triggered requests are auto-created in the JSON pipeline with a provisional priority score — this is "Brain 1 Option B" from the original architecture concept, actually implemented rather than hand-waved.

3. **NLP Classifier for the "Other" bucket** (pitch-deck talking point if behind schedule)
   - TF-IDF + `LogisticRegression` on free-text defect descriptions, estimating severity instead of trusting a self-reported slider.
   - Trained on a few dozen labeled synthetic descriptions per severity tier.
   - Output is compared against the human's manual slider claim; a large mismatch routes the request into the Chief Controller Audit Queue — model-backed anti-gaming instead of an arbitrary threshold.

4. **Feedback retraining loop** (roadmap/pitch talking point only, not built for MVP)
   - The existing Actual-vs-Planned-Variance feedback loop periodically retrains the Duration Prediction model.

**Important framing point for judges:** the AHP's fixed weights (0.5/0.3/0.2) and the OR-Tools solver itself must **never** be described as "AI" — both are hand-specified/deterministic, not learned. Only the four components above are genuinely ML.

---

## 12. Remaining Useful Life (RUL) Forecasting — stretch extension

This extends Anomaly Detection into a forward-looking prediction: Anomaly Detection reactively asks "is this reading abnormal right now"; RUL asks "when will this asset cross the failure threshold."

- **Approach 1 (simpler):** linear/polynomial regression on a synthetic declining degradation trend (rail wear, wire tension, insulation resistance), extrapolated to the failure-threshold crossing date.
- **Approach 2 (more rigorous):** survival analysis using the `lifelines` library — Cox proportional hazards or a Weibull model — producing a probability distribution (e.g. "70% chance of failure within 14 days") instead of a falsely precise single date.
- RUL output maps directly onto the existing `time_window` field, auto-submitted as a Condition-Based priority request *weeks* before a human would notice anything.
- This is what actually justifies the PS's "weekly and monthly" planning horizons — reactive anomaly detection alone only ever produces short-notice emergencies.

---

## 13. Train Timetable (COA) — Scope Boundary

**Decision:** the system does **not** reschedule or edit live trains. Live COA/train-tracking integration stays excluded from MVP scope — rewriting the train timetable is a separate, much larger optimization problem, outside this project's scope.

- "COA verification" means: the RUL-predicted window is checked against **static, mocked COA timetable data** to confirm a genuine gap exists. The timetable itself is never modified.
- If no gap exists in the predicted window, the system flags a conflict for Chief Controller manual review — same pattern as `INFEASIBLE` handling (Section 10).

**Locked pitch framing:** "AI forecasts when maintenance will be needed, weeks in advance, so the request reaches the solver before it's an emergency — the train timetable itself is read-only input, never something we modify."

**Roadmap idea, not built:** on double-track sections, trains could in principle be diverted onto the parallel track during a block, with train types interleaved (e.g. high-speed, then passenger, then high-speed) to cap the worst-case wait for any one category instead of always favoring one type. This only applies where a second track physically exists — on single-track sections the line simply has to be blocked, there's no alternative. Good pitch/vision material — it shows real understanding that double-track sections aren't bottlenecked the same way single-track ones are — but it's a live train-rerouting problem layered on an already-large scope, so it stays a talking point, not code.

---

## 14. How This Maps Back to the Problem Statement

- **PS Expected Solution point 1** (integration with corridor/block availability) and **point 3** (optimizing block scheduling) — satisfied by the overall data model → priority scoring → OR-Tools scheduling pipeline (Sections 3–7).
- **PS Expected Solution point 2** (AI/ML algorithms for prioritization based on criticality/urgency/impact) — this was a real gap in the deterministic-only version of the pipeline, since neither a static rule-based mapping nor a fixed-weight AHP formula counts as "learned from data." It's closed by Section 11: the priority-scoring layer has a genuinely trained model feeding into it.
- **Conclusion:** the overall architecture (data integration → priority scoring → OR-Tools scheduling → weekly/monthly output) is structurally correct against the PS. The only gap was the priority-scoring layer needing a trained model swapped in — which Section 11 now provides.

---

## 15. Handling Conditions the System Has Never Seen

This addresses a real failure mode: any model trained on historical data will still produce *some* output for an input it's never seen — and it won't inherently know it's guessing.

- **Rule-based logic stays the sole authority over the safety tier** (Emergency / Condition-Based / Routine). ML must never override this classification.
- **ML only refines within a tier** — duration estimate, a finer urgency score, early-trigger detection — it never decides the safety tier itself.
- **Novelty/uncertainty detection:** check whether incoming feature values fall outside the model's training range, or use the model's own confidence/probability output, to flag when a prediction shouldn't be trusted.
- **Low-confidence or out-of-range ML predictions fall back** to the conservative rule-based default instead of being trusted, and route into the same Chief Controller Audit Queue already used for manual-override and "Other" cases.
- **Final safety principle:** rule-based logic is the floor that never breaks; ML sits on top of it and is ignored whenever it's outside its depth.
- **Speed check (this was explicitly questioned and verified, not assumed):** a rule-based lookup is sub-millisecond; a small trained tabular model (RandomForest/XGBoost) is also sub-millisecond to low-single-digit milliseconds at this request volume (50–100/week) — not a meaningful difference. The real computational bottleneck remains the OR-Tools solver's search, regardless of whether the scoring layer is rule-based or a small trained model. **"Rule-based is faster" is therefore not a valid reason to avoid ML here** — the real reason to keep rule-based logic anywhere is safety-tier determinism, not speed.

---

## 16. Current Build Status & Team Plan

**Team:** 5 people, single-day build sprint, coordinating via GitHub.

| Person | Track | Depends on |
|---|---|---|
| Pavan | Synthetic data generator (50–100 requests + Ghost Tasks, on the Section 7 schema) | Nothing — starts immediately |
| Parth | Data-access layer over the JSON files (load/query/write) — **not** a real DB, see Section 8 | Nothing to start; real dataset from Pavan swapped in once ready |
| *(you)* | Coding constraints: Bouncer validation → priority scoring → OR-Tools model (hard constraints) → soft constraints/objective function | Nothing to start (build against stub data); this is the critical path everyone else depends on |
| Kunal | Frontend — 3 Tkinter tabs: New Request Entry, Chief Controller Audit Queue, Master Schedule Gantt View | Nothing to start (build against dummy data); blocked only at the end on wiring the Gantt view + scorecard to real solver output |
| Arya | Pitch deck, using this document as source material | Nothing — fully independent |

**Sequence:** lock the schema and set up the GitHub repo together first (~20–30 min) before anyone branches off. Four tracks then run in parallel against stub/dummy data. Two sync points during the day: one to swap in real data once Pavan and Parth finish, one to wire the finished solver into the frontend. ML is explicitly out of scope for today's build — the ±15% rule-based fallback (Section 9) is what's actually in the MVP; Sections 11–13 (ML, RUL, COA) are architecture that's *designed* and *pitched*, not code that has to ship today.
