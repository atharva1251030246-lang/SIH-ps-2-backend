"""
Live-demo request queue generator — Block Planning project.
Distinct from training_dataset.csv/json (that one is for the Duration
Prediction model). This one is what actually gets loaded into the
Tkinter frontend / OR-Tools solver for the live demo: maintenance
requests + Ghost Tasks (scheduled trains), unified in one list per
Section 7 ("Live trains are represented in the same request list, as
Ghost Tasks").

Reproducible: numpy/random seed 7 (training set used seed 42 — kept
different on purpose so the two files are visibly independent draws).
"""
import csv
import json
import random

random.seed(7)

# ---------------------------------------------------------------
# Section table (pulled from training_dataset.csv for consistency —
# same 20 synthetic sections everyone else's stub data already uses)
# ---------------------------------------------------------------
SECTIONS = [
    ("SEC-001", "Manmad-Nashik", "Manmad", "A", 127.7),
    ("SEC-002", "Nashik-Igatpuri", "Nashik", "A", 102.5),
    ("SEC-003", "Igatpuri-Kalyan", "Igatpuri", "A", 128.6),
    ("SEC-004", "Kalyan-Thane", "Kalyan", "C", 118.9),
    ("SEC-005", "Thane-CSMT", "Thane", "A", 113.3),
    ("SEC-006", "Pune-Lonavala", "Pune", "A", 104.7),
    ("SEC-007", "Lonavala-Karjat", "Lonavala", "A", 102.6),
    ("SEC-008", "Karjat-Kalyan", "Karjat", "B", 87.6),
    ("SEC-009", "Daund-Solapur", "Daund", "B", 71.9),
    ("SEC-010", "Solapur-Gulbarga", "Solapur", "A", 117.4),
    ("SEC-011", "Bhusawal-Jalgaon", "Bhusawal", "A", 125.2),
    ("SEC-012", "Jalgaon-Akola", "Jalgaon", "A", 141.0),
    ("SEC-013", "Akola-Badnera", "Akola", "A", 134.1),
    ("SEC-014", "Badnera-Nagpur", "Badnera", "A", 126.4),
    ("SEC-015", "Nagpur-Wardha", "Nagpur", "A", 123.6),
    ("SEC-016", "Wardha-Chandrapur", "Wardha", "A", 109.7),
    ("SEC-017", "Aurangabad-Jalna", "Aurangabad", "E", 2.5),
    ("SEC-018", "Jalna-Parbhani", "Jalna", "E", 1.6),
    ("SEC-019", "Parbhani-Nanded", "Parbhani", "D", 8.9),
    ("SEC-020", "Nanded-Adilabad", "Nanded", "E", 1.0),
]
SECTION_BY_ID = {s[0]: s for s in SECTIONS}

# Synthetic DFC-analog designation: the two highest-GMT Route-A trunk
# sections stand in for "this stretch is dedicated-freight-only."
# NOT a real DFC alignment claim — same honesty flag the brief already
# applies to STRETCH_TOLERANCE_M and section lengths.
DFC_ANALOG_SECTIONS = {"SEC-012", "SEC-014"}

DEFECT_TYPES = {
    "Signal": ["Cable Route Inspection", "Communication Line Fault", "Cracked Rail",
               "Interlocking System Error", "Point Machine Fault", "Routine Greasing",
               "Routine Signal Testing", "Signal Failure", "Track Circuit Failure"],
    "Electrical": ["Feeder Cable Fault", "Grounding Check", "Insulator Damage",
                   "OHE Tension Drop", "OHE Wire Snap", "Routine Greasing",
                   "Routine OHE Inspection", "Transformer Maintenance"],
    "Civil": ["Ballast Deficiency", "Bridge Girder Inspection", "Cracked Rail",
              "Rail Wear", "Routine Greasing", "Sleeper Replacement",
              "Track Geometry Defect", "Vegetation Clearance"],
}
IMMEDIATE_DEFECTS = {"Cracked Rail", "OHE Wire Snap", "Signal Failure", "Feeder Cable Fault"}
ISOLATION_DEFAULT_TRUE = {"OHE Wire Snap", "OHE Tension Drop", "Transformer Maintenance",
                           "Insulator Damage", "Grounding Check", "Routine OHE Inspection"}

WEATHER = ["Clear", "Clear", "Clear", "Rain", "Fog", "Extreme_Heat", "Storm"]
CREW_EXP = ["Junior", "Mixed", "Senior"]

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
TIER_WINDOW_DAYS = {"Immediate Safety Hazard": 2, "Condition-Based": 3, "Routine": 5}
TIER_DEADLINE_MIN = {"Immediate Safety Hazard": 1440, "Condition-Based": 20160, "Routine": 43200}

TRAIN_NAMES = {
    "High-Speed": ["Vande Bharat Express", "Shatabdi Express"],
    "Passenger": ["Marathwada Express", "Godavari Express", "Nandigram Express",
                  "Panchavati Express", "Devgiri Express", "Tapovan Express",
                  "Passenger Local"],
    "Goods": ["BOXN Coal Rake", "Container Freight Rake", "Cement Rake", "Iron Ore Rake"],
}
CORRIDOR_WEIGHT = {"High-Speed": 1000, "Passenger": 500, "Goods": 100}


def day_window(tier):
    start = random.randint(0, 6)
    width = TIER_WINDOW_DAYS[tier]
    end = (start + width) % 7
    return f"{DAYS[start]}-{DAYS[end]}"


def corridor_mix_for_section(route_class):
    """Weighted corridor_type mix, informed by route_class (busier
    Route-A/B trunk lines carry more passenger/high-speed traffic;
    quieter D/E branch lines skew Goods)."""
    if route_class in ("A", "B"):
        return random.choices(["High-Speed", "Passenger", "Goods"], weights=[15, 55, 30])[0]
    else:
        return random.choices(["High-Speed", "Passenger", "Goods"], weights=[0, 40, 60])[0]


# ---------------------------------------------------------------
# Maintenance requests
# ---------------------------------------------------------------
records = []
req_n = 0

def new_request(section_id, location_km, department=None, defect_type=None,
                 tier=None, demo_scenario="normal", requires_isolation=None,
                 crew_size=None, machines=None):
    global req_n
    req_n += 1
    sec_id, sec_label, start_station, route_class, gmt = SECTION_BY_ID[section_id]
    department = department or random.choice(list(DEFECT_TYPES))
    defect_type = defect_type or random.choice(DEFECT_TYPES[department])
    if tier is None:
        tier = ("Immediate Safety Hazard" if defect_type in IMMEDIATE_DEFECTS
                 else random.choice(["Condition-Based", "Condition-Based", "Routine"]))
    if requires_isolation is None:
        requires_isolation = defect_type in ISOLATION_DEFAULT_TRUE
    crew_size = crew_size or random.randint(1, 8)
    machines = machines if machines is not None else random.randint(0, 3)
    req_duration = random.randint(30, 300)

    rec = {
        "record_id": f"DEMO-REQ-{req_n:03d}",
        "record_type": "maintenance_request",
        "department": department,
        "defect_type": defect_type,
        "priority_tier": tier,
        "section_id": sec_id,
        "section_label": sec_label,
        "start_station": start_station,
        "location_km": round(location_km, 3),
        "location_description": f"{sec_label} -> {round(location_km,3)}km from {start_station}",
        "route_class": route_class,
        "traffic_density_gmt": gmt,
        "requires_full_isolation": requires_isolation,
        "earliest_start_minute": 0,
        "deadline_minute": TIER_DEADLINE_MIN[tier],
        "day_of_week_window": day_window(tier),
        "is_night_block": random.choice([0, 0, 0, 1]),
        "weather": random.choice(WEATHER),
        "crew_size": crew_size,
        "crew_experience": random.choice(CREW_EXP),
        "machines_required": machines,
        "requested_duration_minutes": req_duration,
        "corridor_type": None,
        "train_name": None,
        "corridor_weight": None,
        "demo_scenario": demo_scenario,
    }
    records.append(rec)
    return rec


def new_ghost_task(section_id, location_km, scheduled_minute, corridor_type=None,
                    demo_scenario="normal"):
    global req_n
    req_n += 1
    sec_id, sec_label, start_station, route_class, gmt = SECTION_BY_ID[section_id]
    if corridor_type is None:
        corridor_type = ("Goods" if section_id in DFC_ANALOG_SECTIONS
                          else corridor_mix_for_section(route_class))
    train_name = random.choice(TRAIN_NAMES[corridor_type])
    rec = {
        "record_id": f"DEMO-GHOST-{req_n:03d}",
        "record_type": "ghost_task",
        "department": None,
        "defect_type": None,
        "priority_tier": "Priority-0 (Live Train)",
        "section_id": sec_id,
        "section_label": sec_label,
        "start_station": start_station,
        "location_km": round(location_km, 3),
        "location_description": f"{sec_label} -> {round(location_km,3)}km from {start_station}",
        "route_class": route_class,
        "traffic_density_gmt": gmt,
        "requires_full_isolation": False,
        "earliest_start_minute": scheduled_minute,
        "deadline_minute": scheduled_minute,  # fixed instant — Hard Constraint #5
        "day_of_week_window": DAYS[(scheduled_minute // 1440) % 7],
        "is_night_block": 1 if (scheduled_minute % 1440) < 240 else 0,
        "weather": None,
        "crew_size": None,
        "crew_experience": None,
        "machines_required": None,
        "requested_duration_minutes": None,
        "corridor_type": corridor_type,
        "train_name": train_name,
        "corridor_weight": CORRIDOR_WEIGHT[corridor_type],
        "demo_scenario": demo_scenario,
    }
    records.append(rec)
    return rec

# ---- Hand-built demo scenarios first (so they land at predictable IDs) ----

# 1. Mega Block opportunity: Civil + Signal, same stretch, neither isolation -> MAX() saving
sid, loc = "SEC-006", 24.500
new_request(sid, loc, department="Civil", defect_type="Rail Wear",
            tier="Condition-Based", requires_isolation=False, demo_scenario="mega_block_opportunity")
new_request(sid, loc + 0.120, department="Signal", defect_type="Track Circuit Failure",
            tier="Condition-Based", requires_isolation=False, demo_scenario="mega_block_opportunity")

# 2. Isolation conflict, same point: Electrical(isolation) + Civil -> sequential, Hard Constraint #2
sid, loc = "SEC-013", 41.000
new_request(sid, loc, department="Electrical", defect_type="OHE Wire Snap",
            tier="Immediate Safety Hazard", requires_isolation=True, demo_scenario="isolation_conflict_same_point")
new_request(sid, loc + 0.010, department="Civil", defect_type="Cracked Rail",
            tier="Immediate Safety Hazard", requires_isolation=False, demo_scenario="isolation_conflict_same_point")

# 3. DFC-analog corridor: maintenance request + all-Goods Ghost Tasks around it
sid, loc = "SEC-012", 30.000
new_request(sid, loc, department="Civil", defect_type="Ballast Deficiency",
            tier="Routine", demo_scenario="dfc_corridor_request")
for m in (600, 900, 1200):
    new_ghost_task(sid, loc + random.uniform(-2, 2), m, corridor_type="Goods",
                    demo_scenario="dfc_corridor_request")

# 4. Mixed-traffic corridor: request sharing a busy trunk section with High-Speed + Passenger + Goods
sid, loc = "SEC-003", 18.750
new_request(sid, loc, department="Signal", defect_type="Signal Failure",
            tier="Immediate Safety Hazard", demo_scenario="mixed_traffic_corridor")
new_ghost_task(sid, loc + 0.3, 480, corridor_type="High-Speed", demo_scenario="mixed_traffic_corridor")
new_ghost_task(sid, loc - 0.4, 700, corridor_type="Passenger", demo_scenario="mixed_traffic_corridor")
new_ghost_task(sid, loc + 1.1, 950, corridor_type="Goods", demo_scenario="mixed_traffic_corridor")

# 5. Emergency vs. Ghost Task near-miss: Immediate request whose only gap brushes a scheduled train
sid, loc = "SEC-005", 12.200
new_request(sid, loc, department="Electrical", defect_type="Feeder Cable Fault",
            tier="Immediate Safety Hazard", demo_scenario="emergency_vs_ghost_task_near_miss")
new_ghost_task(sid, loc + 0.05, 60, corridor_type="High-Speed",
               demo_scenario="emergency_vs_ghost_task_near_miss")
new_ghost_task(sid, loc + 0.05, 1380, corridor_type="Passenger",
               demo_scenario="emergency_vs_ghost_task_near_miss")

# 6. Night Block bonus candidate: Routine, low priority, cheap to push to 2am
sid = "SEC-018"
new_request(sid, 9.400, department="Civil", defect_type="Vegetation Clearance",
            tier="Routine", demo_scenario="night_block_candidate")

# ---- Bulk fill: remaining ordinary maintenance requests up to 70 total ----
TARGET_REQUESTS = 70
existing_requests = sum(1 for r in records if r["record_type"] == "maintenance_request")
for _ in range(TARGET_REQUESTS - existing_requests):
    sid = random.choice(SECTIONS)[0]
    loc = round(random.uniform(0.5, 55.0), 3)
    new_request(sid, loc)

# ---- Bulk fill: remaining ordinary Ghost Tasks up to 25 total ----
TARGET_GHOSTS = 25
existing_ghosts = sum(1 for r in records if r["record_type"] == "ghost_task")
for _ in range(TARGET_GHOSTS - existing_ghosts):
    sid = random.choice(SECTIONS)[0]
    loc = round(random.uniform(0.5, 55.0), 3)
    minute = random.randint(0, 10079)  # anywhere in the week
    new_ghost_task(sid, loc, minute)

# Re-sequence record_ids cleanly per type, keep scenario order stable
req_i, ghost_i = 0, 0
for r in records:
    if r["record_type"] == "maintenance_request":
        req_i += 1
        r["record_id"] = f"DEMO-REQ-{req_i:03d}"
    else:
        ghost_i += 1
        r["record_id"] = f"DEMO-GHOST-{ghost_i:03d}"

print(f"Generated {req_i} maintenance requests + {ghost_i} Ghost Tasks = {len(records)} total records")

# ---------------------------------------------------------------
# Write CSV + JSON
# ---------------------------------------------------------------
fieldnames = list(records[0].keys())
with open("/home/claude/live_demo_queue.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=fieldnames)
    w.writeheader()
    for r in records:
        w.writerow(r)

with open("/home/claude/live_demo_queue.json", "w") as f:
    json.dump(records, f, indent=2)

print("Wrote live_demo_queue.csv and live_demo_queue.json")
