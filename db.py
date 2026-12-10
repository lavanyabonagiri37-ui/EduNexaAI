"""
Persistent SQLite Database Layer for EduNexaAI (data/edunexa.db).
Manages colleges, courses, student accounts, conversations, feedback,
chatbot knowledge base, and administrator activity logs.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "edunexa.db"
CSV_PATH = DATA_DIR / "college_course_dataset.csv"
META_SEED_PATH = DATA_DIR / "verified_colleges_seed.json"
KAGGLE_SOURCES_PATH = DATA_DIR / "kaggle_sources.json"
EDU_KB_PATH = DATA_DIR / "education_knowledge_base.json"
LEGACY_FEEDBACK_PATH = DATA_DIR / "feedback_store.json"
LEGACY_LOGS_PATH = DATA_DIR / "query_logs.json"

STANDARD_STATUSES = (
    "Officially Verified",
    "Officially Published",
    "Secondary Source",
    "Historical",
    "Needs Review",
    "Not Found",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_conn() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    conn = get_conn()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS colleges (
                college_id TEXT PRIMARY KEY,
                college_name TEXT NOT NULL,
                college_type TEXT NOT NULL DEFAULT 'Degree',
                affiliation TEXT DEFAULT '',
                established_year TEXT DEFAULT '',
                official_website TEXT DEFAULT '',
                description TEXT DEFAULT '',
                logo_url TEXT DEFAULT '',
                initials TEXT DEFAULT '',
                accent TEXT DEFAULT '#F14666',
                state TEXT DEFAULT '',
                district TEXT DEFAULT '',
                city_place TEXT DEFAULT '',
                address TEXT DEFAULT '',
                latitude REAL,
                longitude REAL,
                coord_precision TEXT DEFAULT 'Officially Published',
                admission_portal_name TEXT DEFAULT '',
                admission_portal_url TEXT DEFAULT '',
                fee_note TEXT DEFAULT '',
                fee_status TEXT DEFAULT 'Not Found',
                hostel_available TEXT DEFAULT 'Facility details not confirmed on accessible official pages',
                hostel_note TEXT DEFAULT '',
                hostel_status TEXT DEFAULT 'Not Found',
                placement_note TEXT DEFAULT '',
                placement_status TEXT DEFAULT 'Not Found',
                nirf_rank TEXT DEFAULT '',
                source_name TEXT DEFAULT '',
                source_url TEXT DEFAULT '',
                last_verified TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS courses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                college_id TEXT NOT NULL,
                course_level TEXT NOT NULL DEFAULT 'UG',
                course_name TEXT NOT NULL,
                specialization TEXT DEFAULT '',
                degree_programme TEXT DEFAULT '',
                duration TEXT DEFAULT '',
                admission_process TEXT DEFAULT '',
                eligibility TEXT DEFAULT '',
                entrance_exams TEXT DEFAULT '',
                seat_intake TEXT DEFAULT '',
                tuition_fee TEXT DEFAULT '',
                hostel_fee TEXT DEFAULT '',
                mess_fee TEXT DEFAULT '',
                other_charges TEXT DEFAULT '',
                academic_year TEXT DEFAULT '',
                fee_source_url TEXT DEFAULT '',
                placement_stats TEXT DEFAULT '',
                average_package TEXT DEFAULT '',
                highest_package TEXT DEFAULT '',
                placement_year TEXT DEFAULT '',
                internship_info TEXT DEFAULT '',
                placement_source_url TEXT DEFAULT '',
                verification_status TEXT DEFAULT 'Officially Published',
                source_url TEXT DEFAULT '',
                source_year TEXT DEFAULT '',
                FOREIGN KEY (college_id) REFERENCES colleges(college_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS students (
                email TEXT PRIMARY KEY,
                full_name TEXT DEFAULT '',
                password_salt TEXT DEFAULT '',
                password_hash TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'active',
                registered_at TEXT NOT NULL,
                last_login_at TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                student_email TEXT DEFAULT 'guest',
                question TEXT NOT NULL,
                response_text TEXT DEFAULT '',
                intent TEXT DEFAULT 'unknown',
                confidence REAL DEFAULT 0.0,
                is_education_related INTEGER DEFAULT 1,
                is_unanswered INTEGER DEFAULT 0,
                feedback_status TEXT DEFAULT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS feedback (
                id TEXT PRIMARY KEY,
                conversation_id TEXT DEFAULT '',
                message_id TEXT DEFAULT '',
                user_email TEXT DEFAULT 'guest',
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                intent TEXT DEFAULT 'unknown',
                confidence REAL DEFAULT 0.0,
                status TEXT NOT NULL CHECK(status IN ('up', 'down')),
                is_unanswered INTEGER DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS reported_responses (
                id TEXT PRIMARY KEY,
                conversation_id TEXT DEFAULT '',
                message_id TEXT DEFAULT '',
                user_email TEXT DEFAULT 'guest',
                question TEXT DEFAULT '',
                answer TEXT NOT NULL,
                intent TEXT DEFAULT 'unknown',
                reason TEXT DEFAULT 'Inaccurate or unhelpful response',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS administrators (
                email TEXT PRIMARY KEY,
                full_name TEXT NOT NULL DEFAULT 'EduNexaAI Administrator',
                password_salt TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'admin',
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                last_login_at TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS knowledge_base (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question_pattern TEXT NOT NULL,
                intent TEXT NOT NULL DEFAULT 'general_student_questions',
                answer_en TEXT NOT NULL,
                answer_te TEXT DEFAULT '',
                source_url TEXT DEFAULT '',
                verification_status TEXT DEFAULT 'Officially Verified',
                created_by TEXT DEFAULT 'admin@edunexa.ai',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS admin_activity_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                admin_email TEXT NOT NULL,
                action TEXT NOT NULL,
                target_type TEXT DEFAULT '',
                target_id TEXT DEFAULT '',
                details TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS dataset_sources (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                slug TEXT DEFAULT '',
                url TEXT DEFAULT '',
                source_tier TEXT NOT NULL DEFAULT 'kaggle_supporting',
                license TEXT DEFAULT '',
                last_updated TEXT DEFAULT '',
                usability_rating REAL DEFAULT 0.0,
                total_bytes INTEGER DEFAULT 0,
                ap_relevance TEXT DEFAULT '',
                quality_evaluation TEXT DEFAULT '',
                download_status TEXT DEFAULT 'requires_kaggle_credentials',
                records_imported INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS educational_datasets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dataset_name TEXT NOT NULL,
                file_name TEXT DEFAULT '',
                file_format TEXT DEFAULT 'csv',
                source_name TEXT DEFAULT '',
                source_url TEXT DEFAULT '',
                source_tier TEXT DEFAULT 'kaggle_supporting',
                total_rows INTEGER DEFAULT 0,
                valid_rows INTEGER DEFAULT 0,
                duplicate_rows INTEGER DEFAULT 0,
                imported_rows INTEGER DEFAULT 0,
                approved_rows INTEGER DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'pending_review',
                imported_by TEXT DEFAULT 'admin@edunexa.ai',
                dataset_updated_at TEXT DEFAULT '',
                imported_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS historical_college_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dataset_id INTEGER,
                college_id TEXT DEFAULT '',
                college_name TEXT NOT NULL,
                academic_year TEXT NOT NULL,
                category TEXT NOT NULL,
                record_summary TEXT NOT NULL,
                numeric_value TEXT DEFAULT '',
                unit TEXT DEFAULT '',
                details_json TEXT DEFAULT '{}',
                source_name TEXT NOT NULL,
                source_url TEXT DEFAULT '',
                source_tier TEXT DEFAULT 'official',
                last_verified TEXT NOT NULL,
                verification_status TEXT NOT NULL DEFAULT 'Historical Official',
                approval_status TEXT NOT NULL DEFAULT 'approved',
                created_at TEXT NOT NULL,
                FOREIGN KEY (dataset_id) REFERENCES educational_datasets(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS historical_fees (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dataset_id INTEGER,
                college_id TEXT DEFAULT '',
                college_name TEXT NOT NULL,
                academic_year TEXT NOT NULL,
                course_name TEXT DEFAULT 'UG / General',
                tuition_fee TEXT DEFAULT '',
                hostel_fee TEXT DEFAULT '',
                mess_fee TEXT DEFAULT '',
                fee_note TEXT DEFAULT '',
                source_name TEXT NOT NULL,
                source_url TEXT DEFAULT '',
                last_verified TEXT NOT NULL,
                is_historical INTEGER DEFAULT 1,
                approval_status TEXT NOT NULL DEFAULT 'approved',
                created_at TEXT NOT NULL,
                FOREIGN KEY (dataset_id) REFERENCES educational_datasets(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS historical_placements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dataset_id INTEGER,
                college_id TEXT DEFAULT '',
                college_name TEXT NOT NULL,
                academic_year TEXT NOT NULL,
                course_name TEXT DEFAULT 'UG',
                placement_rate TEXT DEFAULT '',
                average_package_lpa TEXT DEFAULT '',
                median_package_lpa TEXT DEFAULT '',
                highest_package_lpa TEXT DEFAULT '',
                internship_info TEXT DEFAULT '',
                top_recruiters TEXT DEFAULT '',
                nirf_rank TEXT DEFAULT '',
                source_name TEXT NOT NULL,
                source_url TEXT DEFAULT '',
                last_verified TEXT NOT NULL,
                is_historical INTEGER DEFAULT 1,
                approval_status TEXT NOT NULL DEFAULT 'approved',
                created_at TEXT NOT NULL,
                FOREIGN KEY (dataset_id) REFERENCES educational_datasets(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS admission_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dataset_id INTEGER,
                college_id TEXT DEFAULT '',
                college_name TEXT NOT NULL,
                academic_year TEXT NOT NULL,
                course_name TEXT DEFAULT '',
                eligibility TEXT DEFAULT '',
                entrance_exam TEXT DEFAULT '',
                admission_process TEXT DEFAULT '',
                cutoff_info TEXT DEFAULT '',
                portal_url TEXT DEFAULT '',
                source_name TEXT NOT NULL,
                last_verified TEXT NOT NULL,
                approval_status TEXT NOT NULL DEFAULT 'approved',
                created_at TEXT NOT NULL,
                FOREIGN KEY (dataset_id) REFERENCES educational_datasets(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS source_verifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                college_id TEXT DEFAULT '',
                college_name TEXT NOT NULL,
                category TEXT NOT NULL,
                verified_year TEXT NOT NULL,
                source_name TEXT NOT NULL,
                source_url TEXT DEFAULT '',
                verification_status TEXT NOT NULL,
                checked_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS dataset_import_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dataset_id INTEGER,
                admin_email TEXT NOT NULL,
                action TEXT NOT NULL,
                details TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS college_live_intel (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                college_id TEXT NOT NULL,
                course_id INTEGER DEFAULT NULL,
                course_key TEXT NOT NULL DEFAULT '',
                category TEXT NOT NULL,
                extracted_value TEXT NOT NULL DEFAULT '',
                structured_json TEXT DEFAULT '{}',
                academic_year TEXT DEFAULT '',
                publication_date TEXT DEFAULT '',
                source_title TEXT DEFAULT '',
                source_url TEXT DEFAULT '',
                source_type TEXT NOT NULL DEFAULT 'official',
                last_checked TEXT NOT NULL DEFAULT '',
                last_successful_verification TEXT DEFAULT '',
                verification_status TEXT NOT NULL DEFAULT 'Not Found',
                data_freshness TEXT NOT NULL DEFAULT 'pending',
                extraction_method TEXT DEFAULT '',
                previous_value TEXT DEFAULT '',
                previous_academic_year TEXT DEFAULT '',
                previous_source_url TEXT DEFAULT '',
                confidence_score REAL DEFAULT 0.0,
                approval_status TEXT NOT NULL DEFAULT 'approved',
                refresh_frequency TEXT NOT NULL DEFAULT 'weekly',
                conflict_flag INTEGER NOT NULL DEFAULT 0,
                conflict_details TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(college_id, category, course_key)
            );

            CREATE TABLE IF NOT EXISTS college_source_urls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                college_id TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'general',
                source_title TEXT DEFAULT '',
                source_url TEXT NOT NULL,
                source_type TEXT NOT NULL DEFAULT 'official',
                is_manual INTEGER NOT NULL DEFAULT 0,
                last_status_code INTEGER DEFAULT 0,
                last_checked TEXT DEFAULT '',
                last_modified TEXT DEFAULT '',
                discovered_at TEXT NOT NULL,
                UNIQUE(college_id, source_url)
            );

            CREATE TABLE IF NOT EXISTS live_refresh_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                college_id TEXT DEFAULT '',
                college_name TEXT DEFAULT '',
                category TEXT DEFAULT 'all',
                source_url TEXT DEFAULT '',
                http_status INTEGER DEFAULT 0,
                result_status TEXT NOT NULL DEFAULT 'success',
                records_updated INTEGER DEFAULT 0,
                changes_detected INTEGER DEFAULT 0,
                conflicts_found INTEGER DEFAULT 0,
                error_detail TEXT DEFAULT '',
                checked_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS live_refresh_schedules (
                category TEXT PRIMARY KEY,
                frequency TEXT NOT NULL DEFAULT 'weekly',
                enabled INTEGER NOT NULL DEFAULT 1,
                last_run_at TEXT DEFAULT '',
                next_run_at TEXT DEFAULT '',
                updated_by TEXT DEFAULT 'system',
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS training_candidates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                feedback_id TEXT DEFAULT '',
                query_text TEXT NOT NULL,
                predicted_intent TEXT DEFAULT '',
                suggested_intent TEXT NOT NULL,
                confidence REAL DEFAULT 0.0,
                language TEXT DEFAULT 'en',
                source TEXT NOT NULL DEFAULT 'feedback',
                approval_status TEXT NOT NULL DEFAULT 'pending',
                reviewed_by TEXT DEFAULT '',
                reviewed_at TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS model_versions (
                version_id TEXT PRIMARY KEY,
                algorithm TEXT NOT NULL,
                dataset_version TEXT DEFAULT '',
                total_samples INTEGER DEFAULT 0,
                held_out_accuracy REAL DEFAULT 0.0,
                held_out_macro_f1 REAL DEFAULT 0.0,
                cv_macro_f1 REAL DEFAULT 0.0,
                artifact_dir TEXT DEFAULT '',
                is_active INTEGER NOT NULL DEFAULT 0,
                notes TEXT DEFAULT '',
                trained_at TEXT NOT NULL
            );
            """
        )
        conn.commit()
        ensure_migrations(conn)
        seed_if_empty(conn)
        seed_default_admin(conn)
        seed_historical_records(conn)
    finally:
        conn.close()


def ensure_migrations(conn: sqlite3.Connection) -> None:
    """Safely migrate existing SQLite databases without losing data."""
    def has_col(table: str, col: str) -> bool:
        cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        return col in cols

    if not has_col("courses", "duration"):
        conn.execute("ALTER TABLE courses ADD COLUMN duration TEXT DEFAULT ''")
    if not has_col("courses", "total_fee"):
        conn.execute("ALTER TABLE courses ADD COLUMN total_fee TEXT DEFAULT ''")
    if not has_col("courses", "admission_fee"):
        conn.execute("ALTER TABLE courses ADD COLUMN admission_fee TEXT DEFAULT ''")
    if not has_col("courses", "exam_fee"):
        conn.execute("ALTER TABLE courses ADD COLUMN exam_fee TEXT DEFAULT ''")
    if not has_col("courses", "category_fees"):
        conn.execute("ALTER TABLE courses ADD COLUMN category_fees TEXT DEFAULT ''")
    if not has_col("courses", "scholarship_info"):
        conn.execute("ALTER TABLE courses ADD COLUMN scholarship_info TEXT DEFAULT ''")
    if not has_col("courses", "academic_year"):
        conn.execute("ALTER TABLE courses ADD COLUMN academic_year TEXT DEFAULT ''")
    if not has_col("courses", "publication_date"):
        conn.execute("ALTER TABLE courses ADD COLUMN publication_date TEXT DEFAULT ''")
    if not has_col("courses", "last_checked"):
        conn.execute("ALTER TABLE courses ADD COLUMN last_checked TEXT DEFAULT ''")

    if not has_col("colleges", "last_checked"):
        conn.execute("ALTER TABLE colleges ADD COLUMN last_checked TEXT DEFAULT ''")
    if not has_col("colleges", "last_successful_verification"):
        conn.execute("ALTER TABLE colleges ADD COLUMN last_successful_verification TEXT DEFAULT ''")
    if not has_col("colleges", "publication_date"):
        conn.execute("ALTER TABLE colleges ADD COLUMN publication_date TEXT DEFAULT ''")

    if not has_col("feedback", "message_id"):
        conn.execute("ALTER TABLE feedback ADD COLUMN message_id TEXT DEFAULT ''")
    if not has_col("feedback", "updated_at"):
        conn.execute("ALTER TABLE feedback ADD COLUMN updated_at TEXT DEFAULT ''")
    if not has_col("college_live_intel", "reviewed_by"):
        conn.execute("ALTER TABLE college_live_intel ADD COLUMN reviewed_by TEXT DEFAULT ''")

    # Normalize legacy verification statuses so "Not Yet Verified" never pairs with a fake verification date
    for col_field in ("fee_status", "hostel_status", "placement_status"):
        conn.execute(f"UPDATE colleges SET {col_field} = 'Not Found' WHERE {col_field} = 'Not Yet Verified'")
        conn.execute(f"UPDATE colleges SET {col_field} = 'Officially Published' WHERE {col_field} = 'Source Available'")
    conn.execute("UPDATE colleges SET last_verified = '' WHERE fee_status = 'Not Found' AND hostel_status = 'Not Found' AND placement_status = 'Not Found'")
    conn.execute("UPDATE courses SET verification_status = 'Not Found' WHERE verification_status = 'Not Yet Verified'")
    conn.execute("UPDATE courses SET verification_status = 'Officially Published' WHERE verification_status = 'Source Available'")
    conn.execute("UPDATE knowledge_base SET verification_status = 'Officially Published' WHERE verification_status = 'Source Available'")
    conn.execute("UPDATE source_verifications SET verification_status = 'Not Found' WHERE verification_status = 'Not Yet Verified'")

    now = utc_now()
    default_schedules = [
        ("notifications", "daily"),
        ("admissions", "daily"),
        ("internships", "weekly"),
        ("scholarships", "weekly"),
        ("placements", "weekly"),
        ("fees", "monthly"),
        ("hostel", "monthly"),
        ("infrastructure", "monthly"),
    ]
    for cat, freq in default_schedules:
        conn.execute(
            """
            INSERT OR IGNORE INTO live_refresh_schedules (category, frequency, enabled, updated_by, updated_at)
            VALUES (?, ?, 1, 'system', ?)
            """,
            (cat, freq, now),
        )

    # Seed baseline source URLs for every college
    for r in conn.execute("SELECT college_id, official_website, admission_portal_name, admission_portal_url, source_url FROM colleges").fetchall():
        cid = r["college_id"]
        if r["official_website"]:
            conn.execute(
                "INSERT OR IGNORE INTO college_source_urls (college_id, category, source_title, source_url, source_type, discovered_at) VALUES (?, 'general', 'Official College Website', ?, 'official', ?)",
                (cid, r["official_website"], now),
            )
        if r["admission_portal_url"]:
            conn.execute(
                "INSERT OR IGNORE INTO college_source_urls (college_id, category, source_title, source_url, source_type, discovered_at) VALUES (?, 'admissions', ?, ?, 'official_portal', ?)",
                (cid, r["admission_portal_name"] or "Official Admission Portal", r["admission_portal_url"], now),
            )

    conn.execute("CREATE INDEX IF NOT EXISTS idx_courses_college ON courses(college_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_conv_student_created ON conversations(student_email, created_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_feedback_msg_user ON feedback(message_id, user_email)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_feedback_conv_user ON feedback(conversation_id, user_email)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_logs_created ON admin_activity_logs(created_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_hist_col ON historical_college_records(college_id, academic_year, category, approval_status)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_hist_fees_col ON historical_fees(college_id, academic_year, approval_status)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_hist_place_col ON historical_placements(college_id, academic_year, approval_status)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_adm_col ON admission_records(college_id, academic_year, approval_status)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_live_intel_col ON college_live_intel(college_id, category, verification_status)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_live_src_col ON college_source_urls(college_id, category)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_live_logs_run ON live_refresh_logs(run_id, college_id, checked_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_train_cand_status ON training_candidates(approval_status)")
    conn.commit()


def seed_historical_records(conn: sqlite3.Connection) -> None:
    """Seed evaluated Kaggle dataset catalog and verified 2024-25 historical records if empty."""
    now = utc_now()
    if conn.execute("SELECT COUNT(*) FROM dataset_sources").fetchone()[0] == 0 and KAGGLE_SOURCES_PATH.exists():
        cat = json.loads(KAGGLE_SOURCES_PATH.read_text(encoding="utf-8"))
        for d in cat.get("datasets", []):
            conn.execute(
                """
                INSERT OR IGNORE INTO dataset_sources (
                    id, name, slug, url, source_tier, license, last_updated, usability_rating,
                    total_bytes, ap_relevance, quality_evaluation, download_status, records_imported, created_at
                ) VALUES (?, ?, ?, ?, 'kaggle_supporting', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    d.get("id", d.get("slug")),
                    d.get("title", ""),
                    d.get("slug", ""),
                    d.get("url", ""),
                    d.get("license", ""),
                    d.get("last_updated", ""),
                    float(d.get("usability_rating") or 0.0),
                    int(d.get("total_bytes") or 0),
                    d.get("ap_relevance", ""),
                    d.get("quality_evaluation", ""),
                    d.get("download_status", "requires_kaggle_credentials"),
                    int(d.get("records_imported") or 0),
                    now,
                ),
            )

    if conn.execute("SELECT COUNT(*) FROM historical_college_records").fetchone()[0] == 0 and EDU_KB_PATH.exists():
        kb = json.loads(EDU_KB_PATH.read_text(encoding="utf-8"))
        entries = kb.get("college_historical_records", [])
        if entries:
            cur = conn.execute(
                """
                INSERT INTO educational_datasets (
                    dataset_name, file_name, file_format, source_name, source_url, source_tier,
                    total_rows, valid_rows, duplicate_rows, imported_rows, approved_rows,
                    status, imported_by, dataset_updated_at, imported_at
                ) VALUES (?, ?, 'json', ?, ?, 'official', ?, ?, 0, ?, ?, 'approved', 'system@edunexa.ai', ?, ?)
                """,
                (
                    "Verified Institutional & NIRF Historical Dataset (2024-25)",
                    "data/education_knowledge_base.json",
                    "Official College Portals & NIRF",
                    "https://www.nirfindia.org/",
                    len(entries),
                    len(entries) * 3,
                    len(entries) * 3,
                    len(entries) * 3,
                    kb.get("last_verified", "2026-12-08"),
                    now,
                ),
            )
            ds_id = cur.lastrowid
            for rec in entries:
                cid = rec.get("college_id", "")
                cname = rec.get("college_name", "")
                yr = rec.get("academic_year", "2024-25")
                src_name = rec.get("source_name", "Official Institution & NIRF")
                src_url = rec.get("source_url", "")
                ver_status = rec.get("verification_status", "Historical Official")
                last_ver = rec.get("last_verified", "2026-12-08")

                fees = rec.get("fees") or {}
                if fees:
                    fee_summary = "; ".join(x for x in (fees.get("tuition_fee"), fees.get("hostel_fee"), fees.get("fee_note")) if x)
                    conn.execute(
                        """
                        INSERT INTO historical_fees (
                            dataset_id, college_id, college_name, academic_year, course_name,
                            tuition_fee, hostel_fee, fee_note, source_name, source_url,
                            last_verified, is_historical, approval_status, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'approved', ?)
                        """,
                        (ds_id, cid, cname, yr, fees.get("course_name", "UG"), fees.get("tuition_fee", ""), fees.get("hostel_fee", ""), fees.get("fee_note", ""), src_name, src_url, last_ver, now),
                    )
                    conn.execute(
                        """
                        INSERT INTO historical_college_records (
                            dataset_id, college_id, college_name, academic_year, category,
                            record_summary, numeric_value, details_json, source_name, source_url,
                            source_tier, last_verified, verification_status, approval_status, created_at
                        ) VALUES (?, ?, ?, ?, 'fees_and_hostel', ?, ?, ?, ?, ?, 'official', ?, ?, 'approved', ?)
                        """,
                        (ds_id, cid, cname, yr, fee_summary, fees.get("tuition_fee", ""), json.dumps(fees, ensure_ascii=False), src_name, src_url, last_ver, ver_status, now),
                    )
                    conn.execute(
                        "INSERT INTO source_verifications (college_id, college_name, category, verified_year, source_name, source_url, verification_status, checked_at) VALUES (?, ?, 'fees', ?, ?, ?, ?, ?)",
                        (cid, cname, yr, src_name, src_url, ver_status, last_ver),
                    )

                pl = rec.get("placements") or {}
                if pl:
                    pl_parts = []
                    if pl.get("median_package_lpa"):
                        pl_parts.append(f"NIRF Median: ₹{pl['median_package_lpa']} LPA")
                    elif pl.get("average_package_lpa"):
                        pl_parts.append(f"Avg Package: ₹{pl['average_package_lpa']} LPA")
                    if pl.get("top_recruiters"):
                        pl_parts.append(f"Recruiters: {pl['top_recruiters']}")
                    if pl.get("nirf_rank"):
                        pl_parts.append(pl["nirf_rank"])
                    if pl.get("internship_info"):
                        pl_parts.append(f"Internships: {pl['internship_info']}")
                    pl_summary = " | ".join(pl_parts)
                    conn.execute(
                        """
                        INSERT INTO historical_placements (
                            dataset_id, college_id, college_name, academic_year, course_name,
                            average_package_lpa, median_package_lpa, internship_info, top_recruiters, nirf_rank,
                            source_name, source_url, last_verified, is_historical, approval_status, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'approved', ?)
                        """,
                        (ds_id, cid, cname, yr, pl.get("course_name", "UG"), pl.get("average_package_lpa", ""), pl.get("median_package_lpa", ""), pl.get("internship_info", ""), pl.get("top_recruiters", ""), pl.get("nirf_rank", ""), src_name, src_url, last_ver, now),
                    )
                    conn.execute(
                        """
                        INSERT INTO historical_college_records (
                            dataset_id, college_id, college_name, academic_year, category,
                            record_summary, numeric_value, unit, details_json, source_name, source_url,
                            source_tier, last_verified, verification_status, approval_status, created_at
                        ) VALUES (?, ?, ?, ?, 'placements_and_nirf', ?, ?, 'LPA', ?, ?, ?, 'official', ?, ?, 'approved', ?)
                        """,
                        (ds_id, cid, cname, yr, pl_summary, pl.get("median_package_lpa") or pl.get("average_package_lpa") or "", json.dumps(pl, ensure_ascii=False), src_name, src_url, last_ver, ver_status, now),
                    )

                adm = rec.get("admissions") or {}
                if adm:
                    adm_summary = f"Eligibility: {adm.get('eligibility', '')} | Exam: {adm.get('entrance_exam', '')} | Process: {adm.get('admission_process', '')}"
                    conn.execute(
                        """
                        INSERT INTO admission_records (
                            dataset_id, college_id, college_name, academic_year, course_name,
                            eligibility, entrance_exam, admission_process, portal_url, source_name,
                            last_verified, approval_status, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'approved', ?)
                        """,
                        (ds_id, cid, cname, yr, adm.get("course_name", ""), adm.get("eligibility", ""), adm.get("entrance_exam", ""), adm.get("admission_process", ""), adm.get("portal_url", src_url), src_name, last_ver, now),
                    )
                    conn.execute(
                        """
                        INSERT INTO historical_college_records (
                            dataset_id, college_id, college_name, academic_year, category,
                            record_summary, details_json, source_name, source_url,
                            source_tier, last_verified, verification_status, approval_status, created_at
                        ) VALUES (?, ?, ?, ?, 'admissions_and_eligibility', ?, ?, ?, ?, 'official', ?, ?, 'approved', ?)
                        """,
                        (ds_id, cid, cname, yr, adm_summary, json.dumps(adm, ensure_ascii=False), src_name, adm.get("portal_url", src_url), last_ver, ver_status, now),
                    )

            conn.execute(
                "INSERT INTO dataset_import_logs (dataset_id, admin_email, action, details, created_at) VALUES (?, 'system@edunexa.ai', 'SEED_HISTORICAL', ?, ?)",
                (ds_id, f"Seeded {len(entries)} verified 2024-25 college historical profiles across fees, placements, and admissions.", now),
            )

    conn.commit()


def hash_pbkdf2(password: str, salt_hex: Optional[str] = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120000)
    return salt.hex(), dk.hex()


def seed_default_admin(conn: sqlite3.Connection) -> None:
    admin_email = os.environ.get("EDUNEXA_ADMIN_EMAIL", "admin@edunexa.ai").strip().lower()
    admin_password = os.environ.get("EDUNEXA_ADMIN_PASSWORD", "EduNexaAdmin@2026")
    existing = conn.execute("SELECT email FROM administrators WHERE email = ?", (admin_email,)).fetchone()
    salt_hex, hash_hex = hash_pbkdf2(admin_password)
    now = utc_now()
    if not existing:
        conn.execute(
            """
            INSERT INTO administrators (email, full_name, password_salt, password_hash, role, is_active, created_at, last_login_at)
            VALUES (?, 'EduNexaAI Administrator', ?, ?, 'admin', 1, ?, '')
            """,
            (admin_email, salt_hex, hash_hex, now),
        )
        conn.commit()
    elif os.environ.get("EDUNEXA_ADMIN_PASSWORD"):
        # Sync explicit env password override so env-based config always matches DB
        conn.execute(
            "UPDATE administrators SET password_salt = ?, password_hash = ?, is_active = 1 WHERE email = ?",
            (salt_hex, hash_hex, admin_email),
        )
        conn.commit()


def seed_if_empty(conn: sqlite3.Connection) -> None:
    count = conn.execute("SELECT COUNT(*) FROM colleges").fetchone()[0]
    if count == 0 and CSV_PATH.exists():
        meta_map: Dict[str, Any] = {}
        if META_SEED_PATH.exists():
            meta_map = json.loads(META_SEED_PATH.read_text(encoding="utf-8"))

        with CSV_PATH.open("r", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))

        now = utc_now()
        seen_colleges = set()
        for r in rows:
            cid = (r.get("college_id") or "").strip()
            if not cid:
                continue
            if cid not in seen_colleges:
                seen_colleges.add(cid)
                m = meta_map.get(cid, {})
                coords = m.get("coords") or [None, None]
                initials = m.get("initials") or "".join(w[0] for w in r["college_name"].split()[:2]).upper()
                conn.execute(
                    """
                    INSERT INTO colleges (
                        college_id, college_name, college_type, affiliation, established_year,
                        official_website, description, logo_url, initials, accent,
                        state, district, city_place, address, latitude, longitude, coord_precision,
                        admission_portal_name, admission_portal_url, fee_note, fee_status,
                        hostel_available, hostel_note, hostel_status, placement_note, placement_status,
                        nirf_rank, source_name, source_url, last_verified, status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
                    """,
                    (
                        cid,
                        r.get("college_name", ""),
                        r.get("college_type", "Degree"),
                        m.get("affiliation", ""),
                        m.get("established_year", ""),
                        r.get("official_website") or m.get("verifiedWebsite", ""),
                        m.get("description", ""),
                        "",
                        initials,
                        m.get("accent", "#F14666"),
                        r.get("state", ""),
                        r.get("district", ""),
                        r.get("city_place", ""),
                        m.get("address", f"{r.get('city_place', '')}, {r.get('district', '')}, {r.get('state', '')}"),
                        coords[0] if len(coords) >= 2 else None,
                        coords[1] if len(coords) >= 2 else None,
                        m.get("coordPrecision", "Source Available"),
                        m.get("admissionPortalName", ""),
                        m.get("admissionPortalUrl", ""),
                        m.get("feeNote", ""),
                        "Officially Published" if m.get("feeStatus") == "Source Available" else (m.get("feeStatus") or "Not Found"),
                        r.get("hostel_available") if r.get("hostel_available") and "Contact the college" not in r.get("hostel_available", "") else "Official verification pending",
                        m.get("hostelNote", "") if "Contact the college" not in m.get("hostelNote", "") else "",
                        "Officially Published" if m.get("hostelStatus") == "Source Available" else ("Not Found" if m.get("hostelStatus", "Not Yet Verified") == "Not Yet Verified" else m.get("hostelStatus")),
                        m.get("placementNote", ""),
                        "Officially Published" if m.get("placementStatus") == "Source Available" else ("Not Found" if m.get("placementStatus", "Not Yet Verified") == "Not Yet Verified" else m.get("placementStatus")),
                        m.get("nirfRank", ""),
                        m.get("sourceName", ""),
                        r.get("source_url") or m.get("sourceUrl", ""),
                        m.get("lastVerified", "") if m.get("feeStatus") == "Officially Verified" else "",
                        now,
                        now,
                    ),
                )

            conn.execute(
                """
                INSERT INTO courses (
                    college_id, course_level, course_name, specialization, degree_programme,
                    admission_process, eligibility, entrance_exams, seat_intake,
                    tuition_fee, hostel_fee, mess_fee, other_charges, academic_year, fee_source_url,
                    placement_stats, average_package, highest_package, placement_year,
                    internship_info, placement_source_url, verification_status, source_url, source_year
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cid,
                    r.get("course_level", "UG"),
                    r.get("course_name", ""),
                    r.get("specialization", ""),
                    r.get("course_level", "UG"),
                    r.get("admission_process", ""),
                    r.get("eligibility", ""),
                    "",
                    r.get("admission_seats_synthetic", ""),
                    r.get("tuition_fee_annual_inr_synthetic", ""),
                    r.get("hostel_fee_annual_inr_synthetic", ""),
                    r.get("mess_fee_annual_inr_synthetic", ""),
                    r.get("other_academic_fee_annual_inr_synthetic", ""),
                    r.get("source_year", "2026"),
                    r.get("source_url", ""),
                    r.get("placement_rate_percent_synthetic", ""),
                    r.get("median_salary_lpa_synthetic", ""),
                    r.get("highest_salary_lpa_synthetic", ""),
                    r.get("placement_year", ""),
                    r.get("internship_opportunities_synthetic", ""),
                    r.get("source_url", ""),
                    r.get("verification_status", "Source Available"),
                    r.get("source_url", ""),
                    r.get("source_year", "2026"),
                ),
            )

    # Seed legacy JSON logs/feedback if present and DB tables empty
    conv_count = conn.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
    if conv_count == 0 and LEGACY_LOGS_PATH.exists():
        try:
            items = json.loads(LEGACY_LOGS_PATH.read_text(encoding="utf-8"))
            for it in items:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO conversations (
                        id, student_email, question, response_text, intent, confidence,
                        is_education_related, is_unanswered, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        it.get("id", f"legacy-{hash(it.get('question', ''))}"),
                        it.get("student_email", "student"),
                        it.get("question", ""),
                        it.get("response_text", ""),
                        it.get("intent", "unknown"),
                        float(it.get("confidence", 0.0)),
                        1 if it.get("is_education_related", True) else 0,
                        1 if it.get("is_unanswered", False) else 0,
                        it.get("timestamp", utc_now()),
                    ),
                )
        except Exception:
            pass

    fb_count = conn.execute("SELECT COUNT(*) FROM feedback").fetchone()[0]
    if fb_count == 0 and LEGACY_FEEDBACK_PATH.exists():
        try:
            items = json.loads(LEGACY_FEEDBACK_PATH.read_text(encoding="utf-8"))
            for it in items:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO feedback (
                        id, conversation_id, user_email, question, answer,
                        intent, confidence, status, is_unanswered, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        it.get("id", f"legacy-fb-{hash(it.get('question', ''))}"),
                        it.get("conversation_id", ""),
                        it.get("user_email", "guest"),
                        it.get("question", ""),
                        it.get("answer", ""),
                        it.get("intent", "unknown"),
                        float(it.get("confidence", 0.0)),
                        it.get("status", "up"),
                        1 if it.get("is_unanswered", False) else 0,
                        it.get("timestamp", utc_now()),
                    ),
                )
        except Exception:
            pass

    conn.commit()


def log_admin_activity(conn: sqlite3.Connection, admin_email: str, action: str, target_type: str = "", target_id: str = "", details: str = "") -> None:
    conn.execute(
        """
        INSERT INTO admin_activity_logs (admin_email, action, target_type, target_id, details, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (admin_email, action, target_type, target_id, details, utc_now()),
    )
    conn.commit()


def row_to_dict(row: sqlite3.Row) -> dict:
    return {k: row[k] for k in row.keys()}
