"""
Merge Cleaned Education / Kaggle Datasets into EduNexaAI Persistent SQLite Database.

Respects duplicate prevention, academic-year tagging, source-tier attribution
(official vs kaggle_supporting), approval workflow, and dataset import logs.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "ml"))

import db  # noqa: E402
from clean_kaggle_dataset import clean_and_validate_dataset, norm_key  # noqa: E402
from download_kaggle_dataset import KAGGLE_TAG_MAP  # noqa: E402

INTENT_CORPUS_PATH = ROOT / "data" / "intent_training_dataset.json"


def _existing_keys(conn) -> set:
    rows = conn.execute("SELECT college_name, academic_year, category, source_name FROM historical_college_records").fetchall()
    return {(norm_key(r["college_name"]), norm_key(r["academic_year"]), norm_key(r["category"]), norm_key(r["source_name"])) for r in rows}


def preview_dataset_file(
    raw_text: str,
    filename: str,
    academic_year: str = "2024-25",
    source_name: str = "Uploaded Dataset",
    source_url: str = "",
) -> dict:
    conn = db.get_conn()
    try:
        colleges = [db.row_to_dict(r) for r in conn.execute("SELECT college_id, college_name FROM colleges").fetchall()]
        existing_keys = _existing_keys(conn)
        cleaned = clean_and_validate_dataset(
            raw_text,
            filename,
            colleges,
            existing_keys,
            default_academic_year=academic_year,
            default_source_name=source_name,
            default_source_url=source_url,
        )
        return {
            "file_format": cleaned["file_format"],
            "total_rows": cleaned["total_rows"],
            "valid_count": cleaned["valid_count"],
            "duplicate_count": cleaned["duplicate_count"],
            "invalid_count": cleaned["invalid_count"],
            "preview_rows": cleaned["valid_rows"][:12],
            "duplicate_rows": cleaned["duplicate_rows"],
            "invalid_rows": cleaned["invalid_rows"],
        }
    finally:
        conn.close()


def merge_dataset_to_db(
    raw_text: str,
    filename: str,
    dataset_name: str,
    source_name: str,
    source_url: str = "",
    source_tier: str = "kaggle_supporting",
    academic_year: str = "2024-25",
    imported_by: str = "admin@edunexa.ai",
    auto_approve: bool = False,
) -> dict:
    conn = db.get_conn()
    now = db.utc_now()
    today = datetime.now(timezone.utc).date().isoformat()
    approval_status = "approved" if (auto_approve or source_tier in ("official", "government_nirf")) else "pending_review"

    try:
        colleges = [db.row_to_dict(r) for r in conn.execute("SELECT college_id, college_name FROM colleges").fetchall()]
        existing_keys = _existing_keys(conn)
        cleaned = clean_and_validate_dataset(
            raw_text,
            filename,
            colleges,
            existing_keys,
            default_academic_year=academic_year,
            default_source_name=source_name,
            default_source_url=source_url,
        )

        cur = conn.execute(
            """
            INSERT INTO educational_datasets (
                dataset_name, file_name, file_format, source_name, source_url, source_tier,
                total_rows, valid_rows, duplicate_rows, imported_rows, approved_rows, status,
                imported_by, dataset_updated_at, imported_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?)
            """,
            (
                dataset_name or filename,
                filename,
                cleaned["file_format"],
                source_name,
                source_url,
                source_tier,
                cleaned["total_rows"],
                cleaned["valid_count"],
                cleaned["duplicate_count"],
                "approved" if approval_status == "approved" else "pending_review",
                imported_by,
                today,
                now,
            ),
        )
        dataset_id = cur.lastrowid

        imported_count = 0
        intent_patterns_added = 0
        intent_doc = None
        if any(r["kind"] == "intent_pattern" for r in cleaned["valid_rows"]) and INTENT_CORPUS_PATH.exists():
            intent_doc = json.loads(INTENT_CORPUS_PATH.read_text(encoding="utf-8"))

        for row in cleaned["valid_rows"]:
            if row["kind"] == "intent_pattern" and intent_doc is not None:
                mapped_intent = KAGGLE_TAG_MAP.get(row["intent"].lower(), row["intent"].lower())
                for blk in intent_doc.get("intents", []):
                    if blk.get("intent") == mapped_intent:
                        existing_p = set(blk.get("patterns", []))
                        for p in row["patterns"]:
                            if p not in existing_p:
                                blk.setdefault("patterns", []).append(p)
                                existing_p.add(p)
                                intent_patterns_added += 1
                                imported_count += 1
                continue

            ver_status = "Historical Official" if source_tier in ("official", "government_nirf") else "Supporting Dataset (Kaggle)"
            conn.execute(
                """
                INSERT INTO historical_college_records (
                    dataset_id, college_id, college_name, academic_year, category,
                    record_summary, numeric_value, unit, details_json,
                    source_name, source_url, source_tier, last_verified, verification_status,
                    approval_status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dataset_id,
                    row["college_id"],
                    row["college_name"],
                    row["academic_year"],
                    row["category"],
                    row["record_summary"],
                    row["tuition_fee"] or row["average_package_lpa"] or "",
                    "INR" if row["tuition_fee"] else ("LPA" if row["average_package_lpa"] else ""),
                    json.dumps({k: v for k, v in row.items() if k != "dedup_key"}, ensure_ascii=False),
                    row["source_name"],
                    row["source_url"],
                    source_tier,
                    today,
                    ver_status,
                    approval_status,
                    now,
                ),
            )

            if row["tuition_fee"] or row["hostel_fee"]:
                conn.execute(
                    """
                    INSERT INTO historical_fees (
                        dataset_id, college_id, college_name, academic_year, course_name,
                        tuition_fee, hostel_fee, fee_note, source_name, source_url,
                        last_verified, is_historical, approval_status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                    """,
                    (
                        dataset_id,
                        row["college_id"],
                        row["college_name"],
                        row["academic_year"],
                        row["course_name"],
                        row["tuition_fee"],
                        row["hostel_fee"],
                        row["record_summary"],
                        row["source_name"],
                        row["source_url"],
                        today,
                        approval_status,
                        now,
                    ),
                )

            if row["average_package_lpa"] or row["highest_package_lpa"] or row["placement_rate"] or row["internship_info"] or row["nirf_rank"]:
                conn.execute(
                    """
                    INSERT INTO historical_placements (
                        dataset_id, college_id, college_name, academic_year, course_name,
                        placement_rate, average_package_lpa, highest_package_lpa,
                        internship_info, nirf_rank, source_name, source_url,
                        last_verified, is_historical, approval_status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                    """,
                    (
                        dataset_id,
                        row["college_id"],
                        row["college_name"],
                        row["academic_year"],
                        row["course_name"],
                        row["placement_rate"],
                        row["average_package_lpa"],
                        row["highest_package_lpa"],
                        row["internship_info"],
                        row["nirf_rank"],
                        row["source_name"],
                        row["source_url"],
                        today,
                        approval_status,
                        now,
                    ),
                )

            if row["eligibility"] or row["entrance_exam"]:
                conn.execute(
                    """
                    INSERT INTO admission_records (
                        dataset_id, college_id, college_name, academic_year, course_name,
                        eligibility, entrance_exam, portal_url, source_name,
                        last_verified, approval_status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        dataset_id,
                        row["college_id"],
                        row["college_name"],
                        row["academic_year"],
                        row["course_name"],
                        row["eligibility"],
                        row["entrance_exam"],
                        row["source_url"],
                        row["source_name"],
                        today,
                        approval_status,
                        now,
                    ),
                )
            imported_count += 1

        if intent_doc is not None and intent_patterns_added > 0:
            INTENT_CORPUS_PATH.write_text(json.dumps(intent_doc, indent=2, ensure_ascii=False), encoding="utf-8")

        approved_cnt = imported_count if approval_status == "approved" else 0
        conn.execute(
            "UPDATE educational_datasets SET imported_rows = ?, approved_rows = ? WHERE id = ?",
            (imported_count, approved_cnt, dataset_id),
        )
        conn.execute(
            "INSERT INTO dataset_import_logs (dataset_id, admin_email, action, details, created_at) VALUES (?, ?, 'IMPORT_DATASET', ?, ?)",
            (
                dataset_id,
                imported_by,
                f"Imported {imported_count} valid rows ({cleaned['duplicate_count']} duplicates skipped, {cleaned['invalid_count']} invalid rows) from {filename}",
                now,
            ),
        )
        conn.commit()
        return {
            "imported": True,
            "dataset_id": dataset_id,
            "imported_rows": imported_count,
            "duplicate_rows_skipped": cleaned["duplicate_count"],
            "invalid_rows_skipped": cleaned["invalid_count"],
            "intent_patterns_added": intent_patterns_added,
            "approval_status": approval_status,
        }
    finally:
        conn.close()
