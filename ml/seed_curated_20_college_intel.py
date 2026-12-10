"""
Seed & synchronize curated multi-source intelligence for all 20 colleges across
`colleges`, `courses`, `college_live_intel`, and `college_source_urls`.
Never touches unrelated tables (`students`, `conversations`, `feedback`, `administrators`).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import db  # noqa: E402

DATA_FILE = ROOT / "data" / "verified_20_college_intel.json"


def seed_curated_20() -> dict:
    db.init_db()
    payload = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    conn = db.get_conn()
    now = db.utc_now()
    updated_intel = 0
    updated_courses = 0
    updated_colleges = 0

    try:
        # Remove any orphaned temporary test college rows (e.g. TEST001)
        for tbl in ("college_live_intel", "college_source_urls", "live_refresh_logs", "source_verifications"):
            conn.execute(f"DELETE FROM {tbl} WHERE college_id NOT IN (SELECT college_id FROM colleges)")

        for cid, col_data in payload.items():
            fees = col_data["fees"]
            hostel = col_data["hostel"]
            internships = col_data["internships"]
            placements = col_data["placements"]
            admissions = col_data["admissions"]
            scholarships = col_data["scholarships"]

            # 1. Sync summary columns in `colleges` cleanly (separate pub/check dates)
            conn.execute(
                """
                UPDATE colleges SET
                    nirf_rank = ?,
                    fee_note = ?,
                    fee_status = ?,
                    hostel_available = ?,
                    hostel_note = ?,
                    hostel_status = ?,
                    placement_note = ?,
                    placement_status = ?,
                    admission_portal_url = CASE WHEN ? != '' THEN ? ELSE admission_portal_url END,
                    source_url = ?,
                    last_checked = ?,
                    last_successful_verification = ?,
                    last_verified = ?,
                    updated_at = ?
                WHERE college_id = ?
                """,
                (
                    col_data.get("nirf_rank", ""),
                    fees["summary"],
                    fees["verification_status"],
                    hostel["hostel_type"],
                    hostel["summary"],
                    hostel["verification_status"],
                    placements["summary"],
                    placements["verification_status"],
                    admissions.get("portal_url", ""),
                    admissions.get("portal_url", ""),
                    col_data["official_website"],
                    now,
                    now[:10],
                    now[:10],
                    now,
                    cid,
                ),
            )
            updated_colleges += 1

            # 2. Enrich `courses` rows for this college so modal table + chatbot Fee Breakdown show real numbers
            fee_map = fees.get("course_tuition_map", {})
            seat_map = admissions.get("course_seats", {})
            co_rows = [db.row_to_dict(r) for r in conn.execute("SELECT * FROM courses WHERE college_id = ?", (cid,)).fetchall()]
            for co in co_rows:
                cname = co["course_name"]
                clevel = co["course_level"]
                dur = co.get("duration") or (
                    "4 Years" if cname == "B.Tech" else ("2 Years" if clevel == "PG" or cname.startswith("M.") or cname in ("MBA", "MCA") else "3 Years")
                )
                tuition = fee_map.get(cname) or co.get("tuition_fee") or fees["summary"][:90]
                seats = seat_map.get(cname) or co.get("seat_intake") or (
                    "Via JoSAA / GATE Seat Matrix" if cname in ("B.Tech", "M.Tech", "M.Sc") else "Per OAMDC Seat Allotment"
                )
                hfee = co.get("hostel_fee") or hostel.get("hostel_fee", "")
                if len(hfee) > 75:
                    hfee = hfee[:72] + "..."
                avg_pkg = co.get("average_package") or placements.get("avg_lpa_num") or placements.get("average_package", "")
                hi_pkg = co.get("highest_package") or placements.get("hi_lpa_num") or placements.get("highest_package", "")
                elig = co.get("eligibility") or admissions["eligibility"]
                adm_proc = co.get("admission_process") or admissions["summary"][:160]
                int_info = internships["summary"][:180]
                conn.execute(
                    """
                    UPDATE courses SET
                        duration = ?,
                        tuition_fee = ?,
                        hostel_fee = ?,
                        seat_intake = ?,
                        average_package = ?,
                        highest_package = ?,
                        placement_year = ?,
                        eligibility = ?,
                        admission_process = ?,
                        entrance_exams = ?,
                        internship_info = ?,
                        academic_year = ?,
                        fee_source_url = ?,
                        placement_source_url = ?,
                        verification_status = ?,
                        last_checked = ?
                    WHERE id = ?
                    """,
                    (
                        dur,
                        str(tuition),
                        hfee,
                        seats,
                        str(avg_pkg),
                        str(hi_pkg),
                        placements["academic_year"],
                        elig,
                        adm_proc,
                        ", ".join(admissions.get("entrance_exams", [])),
                        int_info,
                        fees["academic_year"],
                        fees["source_url"],
                        placements["source_url"],
                        fees["verification_status"],
                        now,
                        co["id"],
                    ),
                )
                updated_courses += 1

            # 3. Seed/Update admission & fee URLs in `college_source_urls`
            for s_cat, s_title, s_url in (
                ("fees", fees["source_title"], fees["source_url"]),
                ("hostel", hostel["source_title"], hostel["source_url"]),
                ("internships", internships["source_title"], internships["source_url"]),
                ("placements", placements["source_title"], placements["source_url"]),
                ("admissions", admissions["source_title"], admissions["source_url"]),
                ("scholarships", scholarships["source_title"], scholarships["source_url"]),
            ):
                if s_url:
                    conn.execute(
                        """
                        INSERT INTO college_source_urls (college_id, category, source_title, source_url, source_type, is_manual, discovered_at)
                        VALUES (?, ?, ?, ?, 'official', 0, ?)
                        ON CONFLICT(college_id, source_url) DO UPDATE SET
                            source_title = excluded.source_title, category = excluded.category
                        """,
                        (cid, s_cat, s_title[:160], s_url, now),
                    )

            # 4. Upsert rich structured `college_live_intel` for fees, hostel, internships, placements, admissions, scholarships
            cat_bundles = {
                "fees": {
                    "val": fees["summary"],
                    "struct": {
                        "academic_year": fees["academic_year"],
                        "course_fee_slabs": fees["course_fee_slabs"],
                        "fee_source_title": fees["source_title"],
                        "admission_url": col_data["admission_url"],
                    },
                    "ay": fees["academic_year"],
                    "title": fees["source_title"],
                    "url": fees["source_url"],
                    "status": fees["verification_status"],
                    "freq": "monthly",
                },
                "hostel": {
                    "val": hostel["summary"],
                    "struct": {
                        "facility_exists": hostel["facility_exists"],
                        "hostel_type": hostel["hostel_type"],
                        "hostel_fee": hostel["hostel_fee"],
                        "mess_details": hostel["mess_details"],
                        "vacancies_status": hostel["vacancies_status"],
                    },
                    "ay": hostel["academic_year"],
                    "title": hostel["source_title"],
                    "url": hostel["source_url"],
                    "status": hostel["verification_status"],
                    "freq": "monthly",
                },
                "internships": {
                    "val": internships["summary"],
                    "struct": {
                        "academic_year": internships["academic_year"],
                        "companies_or_partners": internships["companies_or_partners"],
                        "duration": internships["duration"],
                        "stipend": internships["stipend"],
                        "eligibility": internships["eligibility"],
                    },
                    "ay": internships["academic_year"],
                    "title": internships["source_title"],
                    "url": internships["source_url"],
                    "status": internships["verification_status"],
                    "freq": "weekly",
                },
                "placements": {
                    "val": placements["summary"],
                    "struct": {
                        "academic_year": placements["academic_year"],
                        "highest_package": placements["highest_package"],
                        "average_package": placements["average_package"],
                        "median_package": placements["median_package"],
                        "students_placed": placements["students_placed"],
                        "placement_percentage": placements["placement_percentage"],
                        "top_recruiters": placements["top_recruiters"],
                        "placement_report_url": placements["source_url"],
                    },
                    "ay": placements["academic_year"],
                    "title": placements["source_title"],
                    "url": placements["source_url"],
                    "status": placements["verification_status"],
                    "freq": "weekly",
                },
                "admissions": {
                    "val": admissions["summary"],
                    "struct": {
                        "academic_year": admissions["academic_year"],
                        "portal_name": admissions["source_title"],
                        "portal_url": admissions.get("portal_url") or admissions["source_url"],
                        "admission_url": col_data["admission_url"],
                        "entrance_exams": admissions["entrance_exams"],
                        "eligibility": admissions["eligibility"],
                    },
                    "ay": admissions["academic_year"],
                    "title": admissions["source_title"],
                    "url": admissions["source_url"],
                    "status": admissions["verification_status"],
                    "freq": "daily",
                },
                "scholarships": {
                    "val": scholarships["summary"],
                    "struct": {
                        "academic_year": scholarships["academic_year"],
                        "schemes": scholarships["schemes"],
                    },
                    "ay": scholarships["academic_year"],
                    "title": scholarships["source_title"],
                    "url": scholarships["source_url"],
                    "status": scholarships["verification_status"],
                    "freq": "weekly",
                },
            }

            for cat_key, b in cat_bundles.items():
                stype = "secondary" if b["status"] == "Secondary Source" else "official"
                freshness = "current"
                conn.execute(
                    """
                    INSERT INTO college_live_intel (
                        college_id, course_key, category, extracted_value, structured_json,
                        academic_year, publication_date, source_title, source_url, source_type,
                        last_checked, last_successful_verification, verification_status,
                        data_freshness, extraction_method, confidence_score,
                        approval_status, refresh_frequency, conflict_flag, conflict_details, created_at, updated_at
                    ) VALUES (?, '', ?, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, ?, 'verified_multi_source_research', 0.92, 'approved', ?, 0, '', ?, ?)
                    ON CONFLICT(college_id, category, course_key) DO UPDATE SET
                        extracted_value = excluded.extracted_value,
                        structured_json = excluded.structured_json,
                        academic_year = excluded.academic_year,
                        source_title = excluded.source_title,
                        source_url = excluded.source_url,
                        source_type = excluded.source_type,
                        last_checked = excluded.last_checked,
                        last_successful_verification = excluded.last_successful_verification,
                        verification_status = excluded.verification_status,
                        data_freshness = excluded.data_freshness,
                        extraction_method = excluded.extraction_method,
                        confidence_score = 0.92,
                        conflict_flag = 0,
                        conflict_details = '',
                        updated_at = excluded.updated_at
                    """,
                    (
                        cid,
                        cat_key,
                        b["val"],
                        json.dumps(b["struct"], ensure_ascii=False),
                        b["ay"],
                        b["title"],
                        b["url"],
                        stype,
                        now,
                        now if b["status"] in ("Officially Verified", "Officially Published") else "",
                        b["status"],
                        freshness,
                        b["freq"],
                        now,
                        now,
                    ),
                )
                updated_intel += 1

        conn.commit()
        return {
            "colleges_updated": updated_colleges,
            "courses_updated": updated_courses,
            "live_intel_upserted": updated_intel,
        }
    finally:
        conn.close()


if __name__ == "__main__":
    print(json.dumps(seed_curated_20(), indent=2))
