"""
Survey demo routes — mounted into the main FastAPI app via include_router().
Handles the census analysis, survey results, and respondent form endpoints.
"""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import openpyxl
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from wages_compass.survey_db import SURVEY_DB, get_con, init_db

init_db()

router = APIRouter()
_HERE  = Path(__file__).parent
_DEMO_DATA = _HERE / "data_raw" / "demo"

# ---------------------------------------------------------------------------
# Census data — pre-loaded once at startup for each company
# ---------------------------------------------------------------------------

def _build_comp_lookup(wb):
    ws = wb["Compensation Structure"]
    lookup = {}
    for r in range(2, ws.max_row + 1):
        key = ws.cell(r, 1).value
        mn  = ws.cell(r, 2).value
        mid = ws.cell(r, 3).value
        mx  = ws.cell(r, 4).value
        if key and mid:
            lookup[str(key)] = (mn, mid, mx)
    return lookup


def _load_census(company_num: int) -> dict:
    fname = _DEMO_DATA / f"Company {company_num} Data.xlsx"
    wb    = openpyxl.load_workbook(str(fname), data_only=True)
    lookup = _build_comp_lookup(wb)
    ws = wb["Census"]

    employees = []
    for r in range(2, ws.max_row + 1):
        grade = ws.cell(r, 6).value
        geo   = ws.cell(r, 7).value
        rate  = ws.cell(r, 11).value
        title = ws.cell(r, 3).value
        dept  = ws.cell(r, 4).value
        loc   = ws.cell(r, 5).value
        if not (grade and geo and rate and title):
            continue
        key = f"Grade{grade}Geo{geo}"
        mn, mid, mx = lookup.get(key, (None, None, None))
        if not mid:
            continue
        compa = round(rate / mid, 4)
        status = "below_min" if rate < mn else ("below_mid" if rate < mid else "at_or_above")
        employees.append({
            "title": title, "dept": dept, "location": loc,
            "grade": grade, "geo": geo,
            "rate": rate, "range_min": mn, "range_mid": mid, "range_max": mx,
            "compa": compa, "status": status,
        })

    total = len(employees)
    below_min = sum(1 for e in employees if e["status"] == "below_min")
    below_mid = sum(1 for e in employees if e["status"] == "below_mid")
    avg_compa = round(sum(e["compa"] for e in employees) / total, 3) if total else 0

    # Aggregate by title
    by_title: dict[str, list] = {}
    for e in employees:
        by_title.setdefault(e["title"], []).append(e["compa"])
    title_summary = sorted(
        [{"title": t, "avg_compa": round(sum(v)/len(v), 3), "count": len(v)}
         for t, v in by_title.items()],
        key=lambda x: x["avg_compa"],
    )

    # Aggregate by location
    by_loc: dict[str, list] = {}
    for e in employees:
        by_loc.setdefault(e["location"], []).append(e["compa"])
    loc_summary = sorted(
        [{"location": l, "avg_compa": round(sum(v)/len(v), 3), "count": len(v)}
         for l, v in by_loc.items()],
        key=lambda x: x["avg_compa"],
    )

    # Compa ratio distribution buckets
    buckets = {"<0.80": 0, "0.80–0.90": 0, "0.90–1.00": 0, "1.00–1.10": 0, ">1.10": 0}
    for e in employees:
        c = e["compa"]
        if c < 0.80:       buckets["<0.80"] += 1
        elif c < 0.90:     buckets["0.80–0.90"] += 1
        elif c < 1.00:     buckets["0.90–1.00"] += 1
        elif c <= 1.10:    buckets["1.00–1.10"] += 1
        else:              buckets[">1.10"] += 1

    return {
        "company": company_num,
        "total": total,
        "below_min": below_min,
        "below_mid": below_mid,
        "avg_compa": avg_compa,
        "pct_below_mid": round(below_mid / total * 100, 1) if total else 0,
        "by_title": title_summary,
        "by_location": loc_summary,
        "distribution": buckets,
    }


# Pre-load all three companies at startup so requests are instant
_CENSUS_CACHE: dict[int, dict] = {}
for _n in (1, 2, 3):
    try:
        _CENSUS_CACHE[_n] = _load_census(_n)
    except Exception as _e:
        print(f"Warning: could not pre-load Company {_n} census data: {_e}")


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("/demo", response_class=HTMLResponse)
async def specialist_dashboard():
    return HTMLResponse(content=(_HERE / "survey_dashboard.html").read_text(encoding="utf-8"))


@router.get("/api/demo/census")
async def census_endpoint(company: int = 2):
    data = _CENSUS_CACHE.get(company)
    if not data:
        return JSONResponse({"error": "company not found"}, status_code=404)
    return JSONResponse(content=data)


@router.get("/api/demo/survey-results")
async def survey_results():
    con = get_con()

    # Manager results
    mgr_rows = con.execute(
        "SELECT r.answers FROM responses r "
        "JOIN invitations i ON i.id = r.invitation_id "
        "WHERE i.campaign_id = 'demo-mgr-001'"
    ).fetchall()
    mgr_total = con.execute(
        "SELECT COUNT(*) FROM invitations WHERE campaign_id='demo-mgr-001'"
    ).fetchone()[0]

    # Recruiter results
    rec_rows = con.execute(
        "SELECT r.answers FROM responses r "
        "JOIN invitations i ON i.id = r.invitation_id "
        "WHERE i.campaign_id = 'demo-rec-001'"
    ).fetchall()
    rec_total = con.execute(
        "SELECT COUNT(*) FROM invitations WHERE campaign_id='demo-rec-001'"
    ).fetchone()[0]

    con.close()

    mgr_answers = [json.loads(r["answers"]) for r in mgr_rows]
    rec_answers  = [json.loads(r["answers"]) for r in rec_rows]

    # Aggregate manager data
    role_counts, competitor_counts, benefit_counts = {}, {}, {}
    vacancy_days, pay_scores = [], []
    informal_raises = 0
    pay_map = {"Well below": 1, "Below": 2, "About right": 3, "Above": 4}

    for a in mgr_answers:
        for role in a.get("hardest_roles", []):
            role_counts[role] = role_counts.get(role, 0) + 1
        cn = a.get("competitor_name", "").strip()
        if cn:
            competitor_counts[cn] = competitor_counts.get(cn, 0) + 1
        for b in a.get("benefits_requested", []):
            benefit_counts[b] = benefit_counts.get(b, 0) + 1
        if a.get("vacancy_days"):
            vacancy_days.append(a["vacancy_days"])
        if a.get("pay_competitive") in pay_map:
            pay_scores.append(pay_map[a["pay_competitive"]])
        if a.get("informal_raise") == "yes":
            informal_raises += 1

    # Aggregate recruiter data
    total_offers = sum(a.get("offers_extended", 0) for a in rec_answers)
    total_accepted = sum(a.get("offers_accepted", 0) for a in rec_answers)
    total_declined_pay = sum(a.get("declined_pay", 0) for a in rec_answers)
    total_lost_post = sum(a.get("lost_post_accept", 0) for a in rec_answers)
    rec_competitors: dict[str, int] = {}
    non_salary: dict[str, int] = {}
    ask_gaps = []
    deterred = sum(1 for a in rec_answers if a.get("range_deterring") == "yes")

    for a in rec_answers:
        c = a.get("top_competitor", "").strip()
        if c:
            rec_competitors[c] = rec_competitors.get(c, 0) + 1
        for b in a.get("top_non_salary", []):
            non_salary[b] = non_salary.get(b, 0) + 1
        ask_mid = (a.get("candidate_ask_low", 0) + a.get("candidate_ask_high", 0)) / 2
        post_mid = (a.get("posted_range_low", 0) + a.get("posted_range_high", 0)) / 2
        if ask_mid and post_mid:
            ask_gaps.append(round(ask_mid - post_mid, 2))

    avg_ask_gap = round(sum(ask_gaps) / len(ask_gaps), 2) if ask_gaps else 0

    return JSONResponse(content={
        "manager": {
            "total_invited": mgr_total,
            "total_responded": len(mgr_answers),
            "avg_vacancy_days": round(sum(vacancy_days) / len(vacancy_days)) if vacancy_days else 0,
            "informal_raise_pct": round(informal_raises / len(mgr_answers) * 100) if mgr_answers else 0,
            "hard_to_fill_roles": sorted(role_counts.items(), key=lambda x: -x[1]),
            "competitors": sorted(competitor_counts.items(), key=lambda x: -x[1]),
            "benefits_requested": sorted(benefit_counts.items(), key=lambda x: -x[1]),
            "pay_competitive_avg": round(sum(pay_scores) / len(pay_scores), 2) if pay_scores else 0,
        },
        "recruiter": {
            "total_invited": rec_total,
            "total_responded": len(rec_answers),
            "total_offers": total_offers,
            "total_accepted": total_accepted,
            "accept_rate_pct": round(total_accepted / total_offers * 100) if total_offers else 0,
            "declined_pay": total_declined_pay,
            "lost_post_accept": total_lost_post,
            "avg_ask_gap": avg_ask_gap,
            "competitors": sorted(rec_competitors.items(), key=lambda x: -x[1]),
            "non_salary_priorities": sorted(non_salary.items(), key=lambda x: -x[1]),
            "deterred_by_range_pct": round(deterred / len(rec_answers) * 100) if rec_answers else 0,
        },
    })


@router.get("/api/demo/combined-insights")
async def combined_insights(company: int = 2):
    census = _CENSUS_CACHE.get(company, {})
    if not census:
        return JSONResponse({"insights": []})

    con = get_con()
    mgr_rows = con.execute(
        "SELECT r.answers, res.location FROM responses r "
        "JOIN invitations i ON i.id = r.invitation_id "
        "JOIN respondents res ON res.id = i.respondent_id "
        "WHERE i.campaign_id = 'demo-mgr-001'"
    ).fetchall()
    con.close()

    # Build location → survey answers map
    loc_answers: dict[str, list] = {}
    for row in mgr_rows:
        ans = json.loads(row["answers"])
        loc = row["location"]
        loc_answers.setdefault(loc, []).append(ans)

    # Bottom 5 locations by compa ratio for this company
    bottom_locs = {entry["location"]: entry["avg_compa"]
                   for entry in census.get("by_location", [])[:5]}

    insights = []
    for loc, compa in bottom_locs.items():
        answers_here = loc_answers.get(loc, [])
        if not answers_here:
            continue

        roles = []
        competitors = []
        benefits = []
        vacancy_days = []
        informal_raise = False
        pay_below = False

        for a in answers_here:
            roles.extend(a.get("hardest_roles", []))
            cn = a.get("competitor_name", "").strip()
            if cn:
                competitors.append(cn)
            benefits.extend(a.get("benefits_requested", []))
            if a.get("vacancy_days"):
                vacancy_days.append(a["vacancy_days"])
            if a.get("informal_raise") == "yes":
                informal_raise = True
            if a.get("pay_competitive") in ("Below", "Well below"):
                pay_below = True

        if not roles:
            continue

        # Deduplicate preserving order
        seen = set()
        unique_roles = [r for r in roles if not (r in seen or seen.add(r))]
        unique_comps = list(dict.fromkeys(competitors))
        unique_benefits = list(dict.fromkeys(benefits))

        severity = "high" if compa < 0.990 else "medium"
        avg_days = round(sum(vacancy_days) / len(vacancy_days)) if vacancy_days else None

        body_parts = [
            f"Compa ratio is <strong>{compa:.3f}</strong> — "
            f"{'well below' if compa < 0.985 else 'below'} company average."
        ]
        if unique_roles:
            body_parts.append(
                f"Managers report <strong>{', '.join(unique_roles[:2])}</strong> as the hardest roles to fill."
            )
        if avg_days:
            body_parts.append(f"Average vacancy: <strong>{avg_days} days</strong>.")
        if unique_comps:
            body_parts.append(
                f"Losing employees to <strong>{', '.join(unique_comps)}</strong>."
            )
        if unique_benefits:
            body_parts.append(
                f"Candidates are asking for: <strong>{', '.join(unique_benefits[:3])}</strong>."
            )
        if informal_raise:
            body_parts.append("Managers have had to offer informal pay increases to close candidates.")

        insights.append({
            "severity": severity,
            "location": loc,
            "compa": compa,
            "body": " ".join(body_parts),
        })

    insights.sort(key=lambda x: x["compa"])
    return JSONResponse(content={"insights": insights})


@router.get("/s/{token}", response_class=HTMLResponse)
async def survey_form(token: str):
    con = get_con()
    inv = con.execute(
        "SELECT i.id, i.responded_at, i.campaign_id, res.name, res.location "
        "FROM invitations i JOIN respondents res ON res.id = i.respondent_id "
        "WHERE i.token = ?", (token,)
    ).fetchone()
    con.close()

    if not inv:
        return HTMLResponse("<h2 style='font-family:sans-serif;padding:2rem'>Survey link not found.</h2>", status_code=404)
    if inv["responded_at"]:
        return HTMLResponse(
            "<div style='font-family:sans-serif;padding:3rem;text-align:center'>"
            "<h2>You've already submitted this survey.</h2>"
            "<p>Thank you for your response.</p></div>"
        )

    template = "manager" if inv["campaign_id"] == "demo-mgr-001" else "recruiter"
    html = (_HERE / "survey_form.html").read_text(encoding="utf-8")
    # Inject respondent context for the form to use
    html = html.replace("__RESPONDENT_NAME__", inv["name"] or "")
    html = html.replace("__RESPONDENT_LOCATION__", inv["location"] or "")
    html = html.replace("__SURVEY_TEMPLATE__", template)
    return HTMLResponse(content=html)


@router.post("/s/{token}")
async def submit_survey(token: str, request: Request):
    body = await request.json()
    con = sqlite3.connect(SURVEY_DB)
    inv = con.execute(
        "SELECT id, responded_at FROM invitations WHERE token=?", (token,)
    ).fetchone()
    if not inv:
        con.close()
        return JSONResponse({"error": "invalid token"}, status_code=404)
    if inv[1]:
        con.close()
        return JSONResponse({"error": "already responded"}, status_code=409)
    now = datetime.now(timezone.utc).isoformat()
    con.execute(
        "INSERT INTO responses (invitation_id, submitted_at, answers) VALUES (?,?,?)",
        (inv[0], now, json.dumps(body))
    )
    con.execute("UPDATE invitations SET responded_at=? WHERE token=?", (now, token))
    con.commit()
    con.close()
    return JSONResponse({"ok": True})
