"""
Seed the survey demo database with realistic manager and recruiter responses
keyed to the actual locations and job titles in the Company test data.

Run from the wages_compass directory:
    python seed_demo.py
"""
import json
import sqlite3
import uuid
from pathlib import Path

from wages_compass.survey_db import SURVEY_DB, init_db

init_db()
con = sqlite3.connect(SURVEY_DB)

MANAGER_CAMPAIGN_ID   = "demo-mgr-001"
RECRUITER_CAMPAIGN_ID = "demo-rec-001"

# Wipe and reseed so this script is safe to re-run
con.executescript("""
    DELETE FROM responses;
    DELETE FROM invitations;
    DELETE FROM respondents;
    DELETE FROM campaigns;
""")

con.execute("INSERT INTO campaigns VALUES (?,?,?,?,?)",
    (MANAGER_CAMPAIGN_ID, "Q3 2026 Manager Survey", "manager", "active", "2026-07-14T09:00:00Z"))
con.execute("INSERT INTO campaigns VALUES (?,?,?,?,?)",
    (RECRUITER_CAMPAIGN_ID, "Q3 2026 Recruiter Survey", "recruiter", "active", "2026-07-14T09:00:00Z"))

# ---------------------------------------------------------------------------
# Manager respondents — focused on Company 2's weakest pay markets
# ---------------------------------------------------------------------------
manager_respondents = [
    ("Rachel Monroe",   "rmonroe@company.com",    "San Diego",     "manager"),
    ("Daniel Torres",   "dtorres@company.com",    "San Diego",     "manager"),
    ("Joyce Kim",       "jkim@company.com",        "San Francisco", "manager"),
    ("Marcus Webb",     "mwebb@company.com",       "Atlanta",       "manager"),
    ("Tamara Singh",    "tsingh@company.com",      "Atlanta",       "manager"),
    ("Carlos Rivera",   "crivera@company.com",     "Denver",        "manager"),
    ("Steph Bouchard",  "sbouchard@company.com",   "Austin",        "manager"),
    ("Nina Okonkwo",    "nokonkwo@company.com",    "Houston",       "manager"),
    ("Brett Larson",    "blarson@company.com",     "New York",      "manager"),
    ("Yvonne Delgado",  "ydelgado@company.com",    "Chicago",       "manager"),
    ("Sam Whitfield",   "swhitfield@company.com",  "Los Angeles",   "manager"),
    ("Diane Chu",       "dchu@company.com",        "Seattle",       "manager"),
]

# Responses for the first 10 managers (last 2 are pending — for live demo)
manager_answers = [
    # San Diego — weakest market for Company 2
    {"hardest_roles": ["Cashier", "Sales Associate I"], "vacancy_days": 48, "lost_to_competitor": "yes",
     "competitor_name": "Target", "benefits_requested": ["Sign-on bonus", "Flexible schedule"],
     "pay_competitive": "Well below", "informal_raise": "yes",
     "open_notes": "We've lost 4 cashiers to the Target 2 miles away in 90 days. They're offering a $500 sign-on and a shift differential we don't have."},
    {"hardest_roles": ["Cashier"], "vacancy_days": 37, "lost_to_competitor": "yes",
     "competitor_name": "Whole Foods", "benefits_requested": ["Flexible schedule", "Transportation assistance"],
     "pay_competitive": "Below", "informal_raise": "yes",
     "open_notes": "Whole Foods opened a new store in Q1. They poach our best cashiers consistently."},
    # San Francisco
    {"hardest_roles": ["Sales Associate I", "Shift Supervisor"], "vacancy_days": 55, "lost_to_competitor": "yes",
     "competitor_name": "Amazon Fresh", "benefits_requested": ["Sign-on bonus", "Childcare assistance"],
     "pay_competitive": "Well below", "informal_raise": "yes",
     "open_notes": "Cost of living is brutal here. Candidates laugh at our posted range and walk."},
    # Atlanta
    {"hardest_roles": ["Cashier", "Sales Associate I"], "vacancy_days": 42, "lost_to_competitor": "yes",
     "competitor_name": "Walmart", "benefits_requested": ["Sign-on bonus", "Flexible schedule"],
     "pay_competitive": "Below", "informal_raise": "no",
     "open_notes": "Walmart's new distribution center started recruiting hard in Q2."},
    {"hardest_roles": ["Inventory Specialist I"], "vacancy_days": 28, "lost_to_competitor": "yes",
     "competitor_name": "Walmart", "benefits_requested": ["Transportation assistance"],
     "pay_competitive": "Below", "informal_raise": "no",
     "open_notes": ""},
    # Denver
    {"hardest_roles": ["Cashier", "Sales Associate II"], "vacancy_days": 61, "lost_to_competitor": "yes",
     "competitor_name": "Amazon Fulfillment", "benefits_requested": ["Sign-on bonus", "Flexible schedule", "Transportation assistance"],
     "pay_competitive": "Well below", "informal_raise": "yes",
     "open_notes": "Amazon's fulfillment center 8 miles away is the top competitor. They offer $2-3/hr more and a hiring bonus. I can't compete on current ranges."},
    # Austin
    {"hardest_roles": ["Inventory Specialist I", "Cashier"], "vacancy_days": 33, "lost_to_competitor": "yes",
     "competitor_name": "Target", "benefits_requested": ["Flexible schedule", "Additional PTO"],
     "pay_competitive": "Below", "informal_raise": "no",
     "open_notes": ""},
    # Houston
    {"hardest_roles": ["Sales Associate II", "Sales Associate I"], "vacancy_days": 26, "lost_to_competitor": "no",
     "competitor_name": "", "benefits_requested": ["Flexible schedule"],
     "pay_competitive": "About right", "informal_raise": "no",
     "open_notes": "Market feels okay here but we're seeing more candidates ask about schedules."},
    # New York
    {"hardest_roles": ["Shift Supervisor"], "vacancy_days": 44, "lost_to_competitor": "yes",
     "competitor_name": "Costco", "benefits_requested": ["Additional PTO", "Health benefits improvement"],
     "pay_competitive": "Below", "informal_raise": "yes",
     "open_notes": "Shift supervisors are being poached by Costco. They offer better benefits packages."},
    # Chicago
    {"hardest_roles": ["Cashier"], "vacancy_days": 19, "lost_to_competitor": "no",
     "competitor_name": "", "benefits_requested": ["Flexible schedule"],
     "pay_competitive": "About right", "informal_raise": "no",
     "open_notes": ""},
    # Los Angeles — pending (no response yet, for live demo)
    # Seattle — pending
]

for i, (name, email, location, role_type) in enumerate(manager_respondents):
    rid = str(uuid.uuid4())
    inv_id = str(uuid.uuid4())
    token = f"mgr-token-{i+1:02d}"
    responded_at = "2026-07-17T14:00:00Z" if i < 10 else None
    con.execute("INSERT INTO respondents VALUES (?,?,?,?,?,?)",
                (rid, MANAGER_CAMPAIGN_ID, name, email, location, role_type))
    con.execute("INSERT INTO invitations VALUES (?,?,?,?,?,?)",
                (inv_id, MANAGER_CAMPAIGN_ID, rid, token, "2026-07-14T09:05:00Z", responded_at))
    if i < 10:
        con.execute("INSERT INTO responses (invitation_id, submitted_at, answers) VALUES (?,?,?)",
                    (inv_id, "2026-07-17T14:00:00Z", json.dumps(manager_answers[i])))

# ---------------------------------------------------------------------------
# Recruiter respondents
# ---------------------------------------------------------------------------
recruiter_respondents = [
    ("Alicia Grant",   "agrant@company.com",   "West Region",    "recruiter"),
    ("Kevin Moore",    "kmoore@company.com",   "Central Region", "recruiter"),
    ("Jasmine Parks",  "jparks@company.com",   "East Region",    "recruiter"),
    ("David Chen",     "dchen@company.com",    "West Region",    "recruiter"),
]

recruiter_answers = [
    {"region": "West Region", "offers_extended": 22, "offers_accepted": 14,
     "declined_pay": 5, "lost_post_accept": 3,
     "candidate_ask_low": 19.50, "candidate_ask_high": 22.00,
     "posted_range_low": 17.00, "posted_range_high": 19.80,
     "top_competitor": "Target", "top_non_salary": ["Flexible schedule", "Sign-on bonus"],
     "range_deterring": "yes"},
    {"region": "Central Region", "offers_extended": 18, "offers_accepted": 13,
     "declined_pay": 3, "lost_post_accept": 1,
     "candidate_ask_low": 20.00, "candidate_ask_high": 22.50,
     "posted_range_low": 19.80, "posted_range_high": 21.80,
     "top_competitor": "Walmart", "top_non_salary": ["Flexible schedule"],
     "range_deterring": "not_sure"},
    {"region": "East Region", "offers_extended": 25, "offers_accepted": 16,
     "declined_pay": 6, "lost_post_accept": 4,
     "candidate_ask_low": 20.50, "candidate_ask_high": 23.00,
     "posted_range_low": 18.90, "posted_range_high": 21.80,
     "top_competitor": "Amazon Flex", "top_non_salary": ["Sign-on bonus", "Transportation assistance"],
     "range_deterring": "yes"},
    # Pending — for live demo
]

for i, (name, email, location, role_type) in enumerate(recruiter_respondents):
    rid = str(uuid.uuid4())
    inv_id = str(uuid.uuid4())
    token = f"rec-token-{i+1:02d}"
    responded_at = "2026-07-17T15:00:00Z" if i < 3 else None
    con.execute("INSERT INTO respondents VALUES (?,?,?,?,?,?)",
                (rid, RECRUITER_CAMPAIGN_ID, name, email, location, role_type))
    con.execute("INSERT INTO invitations VALUES (?,?,?,?,?,?)",
                (inv_id, RECRUITER_CAMPAIGN_ID, rid, token, "2026-07-14T09:05:00Z", responded_at))
    if i < 3:
        con.execute("INSERT INTO responses (invitation_id, submitted_at, answers) VALUES (?,?,?)",
                    (inv_id, "2026-07-17T15:00:00Z", json.dumps(recruiter_answers[i])))

con.commit()
con.close()

print("\nDemo database seeded successfully.")
print("Live demo URLs:")
print("  Specialist dashboard:        http://localhost:8000/demo")
print("  Manager survey form (live):  http://localhost:8000/s/mgr-token-11")
print("  Recruiter survey form (live):http://localhost:8000/s/rec-token-04")
print()
