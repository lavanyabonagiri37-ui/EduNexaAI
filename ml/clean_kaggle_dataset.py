"""
Clean, Normalize, Validate, and Deduplicate Uploaded / Kaggle CSV & JSON Educational Datasets.

Detects:
- Missing required college_name or numeric/summary values
- Duplicate rows within the uploaded file
- Duplicate records already existing in SQLite (`historical_college_records`)
- College alias resolution to existing EduNexaAI `college_id` records when applicable
"""

from __future__ import annotations

import csv
import io
import json
import re
from typing import Any, Dict, List, Optional, Tuple


def norm_str(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v or "").strip())


def norm_key(v: Any) -> str:
    return re.sub(r"[^a-z0-9\u0C00-\u0C7F]+", " ", str(v or "").lower()).strip()


def extract_academic_year(row: dict, default_year: str = "2024-25") -> str:
    for key in ("academic_year", "year", "source_year", "placement_year", "session"):
        val = norm_str(row.get(key))
        if val:
            return val
    return default_year


def parse_uploaded_records(raw_text: str, filename: str) -> Tuple[str, List[dict]]:
    text = raw_text.lstrip("\ufeff")
    lower = filename.lower()
    if lower.endswith(".json") or text.lstrip().startswith(("{", "[")):
        data = json.loads(text)
        if isinstance(data, dict):
            for k in ("records", "colleges", "data", "intents", "entries", "rows"):
                if isinstance(data.get(k), list):
                    data = data[k]
                    break
            else:
                data = [data]
        if not isinstance(data, list):
            raise ValueError("JSON root must be an array or an object containing a records/colleges/intents list")
        return "json", [r for r in data if isinstance(r, dict)]

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("CSV file has no header row")
    return "csv", [dict(r) for r in reader if any(norm_str(v) for v in r.values())]


def resolve_college_id(college_name: str, existing_colleges: List[dict]) -> str:
    target = norm_key(college_name)
    if not target:
        return ""
    for c in existing_colleges:
        cname = norm_key(c.get("college_name", ""))
        if cname == target or (len(cname) >= 6 and (cname in target or target in cname)):
            return str(c["college_id"])
    return ""


def clean_and_validate_dataset(
    raw_text: str,
    filename: str,
    existing_colleges: List[dict],
    existing_historical_keys: set,
    default_academic_year: str = "2024-25",
    default_source_name: str = "Uploaded Dataset",
    default_source_url: str = "",
) -> dict:
    fmt, raw_rows = parse_uploaded_records(raw_text, filename)

    valid_rows: List[dict] = []
    duplicate_rows: List[dict] = []
    invalid_rows: List[dict] = []
    seen_batch = set()

    for idx, r in enumerate(raw_rows, start=1):
        # Support Kaggle intents JSON rows if imported cleanly
        if "tag" in r or ("intent" in r and "patterns" in r):
            tag = norm_str(r.get("tag") or r.get("intent"))
            pats = r.get("patterns") if isinstance(r.get("patterns"), list) else []
            if not tag or not pats:
                invalid_rows.append({"row": idx, "reason": "Missing intent tag or patterns array"})
                continue
            valid_rows.append({
                "kind": "intent_pattern",
                "intent": tag,
                "patterns": [norm_str(p) for p in pats if norm_str(p)],
                "college_name": "",
                "academic_year": default_academic_year,
                "category": "intent_training",
            })
            continue

        cname = norm_str(
            r.get("college_name")
            or r.get("institution")
            or r.get("institute_name")
            or r.get("College Name")
            or r.get("college")
            or r.get("name")
        )
        if not cname:
            invalid_rows.append({"row": idx, "reason": "Missing college_name / institution name", "raw": r})
            continue

        year = extract_academic_year(r, default_academic_year)
        course = norm_str(r.get("course_name") or r.get("course") or r.get("program") or r.get("Course") or "UG / General")
        tuition = norm_str(r.get("tuition_fee") or r.get("fees") or r.get("tuition_fee_annual_inr_synthetic") or r.get("Fees"))
        hostel = norm_str(r.get("hostel_fee") or r.get("hostel_fee_annual_inr_synthetic") or r.get("hostel"))
        avg_pkg = norm_str(r.get("average_package") or r.get("average_package_lpa") or r.get("median_salary_lpa_synthetic") or r.get("Average Package"))
        highest_pkg = norm_str(r.get("highest_package") or r.get("highest_package_lpa") or r.get("highest_salary_lpa_synthetic"))
        place_rate = norm_str(r.get("placement_rate") or r.get("placement_stats") or r.get("placement_rate_percent_synthetic"))
        internship = norm_str(r.get("internship_info") or r.get("internships") or r.get("internship_opportunities_synthetic"))
        elig = norm_str(r.get("eligibility") or r.get("admission_eligibility") or r.get("cutoff_info"))
        exam = norm_str(r.get("entrance_exam") or r.get("entrance_exams") or r.get("exam"))
        nirf_rank = norm_str(r.get("nirf_rank") or r.get("rank") or r.get("NIRF Rank"))
        src_name = norm_str(r.get("source_name")) or default_source_name
        src_url = norm_str(r.get("source_url") or r.get("website") or r.get("official_website")) or default_source_url

        summary_parts = []
        if tuition:
            summary_parts.append(f"Tuition: {tuition}")
        if hostel:
            summary_parts.append(f"Hostel: {hostel}")
        if avg_pkg:
            summary_parts.append(f"Avg/Median Pkg: {avg_pkg} LPA")
        if place_rate:
            summary_parts.append(f"Placement Rate: {place_rate}")
        if internship:
            summary_parts.append(f"Internships: {internship}")
        if elig:
            summary_parts.append(f"Eligibility: {elig}")
        if nirf_rank:
            summary_parts.append(f"NIRF Rank: {nirf_rank}")

        if not summary_parts:
            summary = norm_str(r.get("record_summary") or r.get("summary") or r.get("fee_note") or r.get("placement_note"))
            if not summary:
                invalid_rows.append({"row": idx, "reason": f"College '{cname}' has no fee, placement, admission, or summary metrics"})
                continue
        else:
            summary = " | ".join(summary_parts)

        category = norm_str(r.get("category"))
        if not category:
            if tuition or hostel:
                category = "fees_and_hostel"
            elif avg_pkg or place_rate or nirf_rank or internship:
                category = "placements_and_nirf"
            else:
                category = "admissions_and_eligibility"

        dedup_key = (norm_key(cname), norm_key(year), norm_key(category), norm_key(src_name))
        if dedup_key in seen_batch:
            duplicate_rows.append({"row": idx, "college_name": cname, "academic_year": year, "reason": "Duplicate row within uploaded file"})
            continue
        if dedup_key in existing_historical_keys:
            duplicate_rows.append({"row": idx, "college_name": cname, "academic_year": year, "reason": "Already exists in SQLite historical database"})
            continue
        seen_batch.add(dedup_key)

        cid = norm_str(r.get("college_id")) or resolve_college_id(cname, existing_colleges)
        valid_rows.append({
            "kind": "college_historical",
            "college_id": cid,
            "college_name": cname,
            "academic_year": year,
            "course_name": course,
            "category": category,
            "record_summary": summary,
            "tuition_fee": tuition,
            "hostel_fee": hostel,
            "placement_rate": place_rate,
            "average_package_lpa": avg_pkg,
            "highest_package_lpa": highest_pkg,
            "internship_info": internship,
            "eligibility": elig,
            "entrance_exam": exam,
            "nirf_rank": nirf_rank,
            "source_name": src_name,
            "source_url": src_url,
            "dedup_key": dedup_key,
        })

    return {
        "file_format": fmt,
        "total_rows": len(raw_rows),
        "valid_count": len(valid_rows),
        "duplicate_count": len(duplicate_rows),
        "invalid_count": len(invalid_rows),
        "valid_rows": valid_rows,
        "duplicate_rows": duplicate_rows[:25],
        "invalid_rows": invalid_rows[:25],
    }
