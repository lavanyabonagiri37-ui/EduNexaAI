"""
EduNexaAI Backend Server (FastAPI + SQLite + Scikit-Learn ML Intent Engine)
Provides:
- Persistent SQLite database (data/edunexa.db) for colleges, courses, students,
  conversations, feedback, chatbot knowledge base, and admin activity logs
- College logo file uploads (uploads/logos/) + CSV import/export
- ML Intent Classification (/api/chat/intent) + immediate Knowledge Base lookup
- Role-based Administrator Control Center APIs (/api/admin/*)
- Static file serving on http://localhost:8000
"""

from __future__ import annotations

import base64
import csv
import difflib
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import joblib
import numpy as np
from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sklearn.metrics.pairwise import cosine_similarity

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
ML_DIR = ROOT / "ml"
ARTIFACTS_DIR = ML_DIR / "artifacts"
UPLOADS_DIR = ROOT / "uploads"
LOGOS_DIR = UPLOADS_DIR / "logos"

INTENT_DATASET_PATH = DATA_DIR / "intent_training_dataset.json"
MODEL_PATH = ARTIFACTS_DIR / "intent_model.joblib"
LABELS_PATH = ARTIFACTS_DIR / "intent_labels.json"
REPORT_PATH = ARTIFACTS_DIR / "evaluation_report.json"

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ML_DIR))
import db  # noqa: E402
import live_college_engine as live_engine  # noqa: E402
from train_intent_model import preprocess_text, train_and_evaluate  # noqa: E402
from kaggle_dataset_research import refresh_catalog as research_kaggle_catalog  # noqa: E402
from download_kaggle_dataset import download_dataset_slug, has_kaggle_credentials  # noqa: E402
from merge_education_datasets import preview_dataset_file, merge_dataset_to_db  # noqa: E402

EDU_KB_PATH = DATA_DIR / "education_knowledge_base.json"
ALLOWED_INTEL_STATUSES = set(db.STANDARD_STATUSES)
_RATE_LOCK = threading.Lock()
_RATE_BUCKETS: Dict[str, List[float]] = defaultdict(list)


def check_rate_limit(bucket_key: str, max_calls: int = 20, window_seconds: int = 60) -> None:
    now_ts = time.time()
    with _RATE_LOCK:
        hits = [ts for ts in _RATE_BUCKETS[bucket_key] if now_ts - ts < window_seconds]
        if len(hits) >= max_calls:
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit exceeded ({max_calls} requests per {window_seconds}s). Please wait briefly.",
            )
        hits.append(now_ts)
        _RATE_BUCKETS[bucket_key] = hits

def get_or_create_token_secret() -> bytes:
    env_secret = os.environ.get("EDUNEXA_TOKEN_SECRET", "").strip()
    if env_secret:
        return env_secret.encode("utf-8")
    secret_file = DATA_DIR / ".token_secret"
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if secret_file.exists():
        raw = secret_file.read_text(encoding="utf-8").strip()
        if raw:
            return raw.encode("utf-8")
    generated = secrets.token_hex(32)
    secret_file.write_text(generated, encoding="utf-8")
    return generated.encode("utf-8")


ADMIN_EMAIL = os.environ.get("EDUNEXA_ADMIN_EMAIL", "admin@edunexa.ai").strip().lower()
ADMIN_PASSWORD = os.environ.get("EDUNEXA_ADMIN_PASSWORD", "EduNexaAdmin@2026")
TOKEN_SECRET = get_or_create_token_secret()

EDUCATION_KEYWORDS = {
    "college", "university", "institute", "campus", "degree", "btech", "b.tech", "mtech",
    "m.tech", "bsc", "bcom", "bba", "bca", "ba", "msc", "course", "branch", "admission",
    "fee", "fees", "tuition", "hostel", "mess", "scholarship", "placement", "salary",
    "internship", "exam", "jee", "eapcet", "eamcet", "gate", "jam", "josaa", "oamdc",
    "career", "study", "algorithm", "programming", "python", "java", "dbms", "sql",
    "os", "network", "osi", "tcp", "udp", "ml", "machine", "learning", "math", "physics",
    "chemistry", "vijayawada", "andhra", "iit", "nit", "nirf", "syllabus", "notes", "viva",
    "cutoff", "cutoffs", "rank", "ranks", "allotment", "remission", "waiver", "facility",
    "facilities", "library", "labs", "cse", "historical", "history", "previous", "last"
}

STATIC_ALIASES: Dict[str, List[str]] = {
    "DEG001": ["andhra loyola college", "andhra loyola", "loyola", "alc"],
    "DEG002": ["kbn college", "kbn", "kakaraparti bhavanarayana"],
    "DEG003": ["maris stella college", "maris stella"],
    "DEG004": ["parvathaneni brahmayya siddhartha", "pb siddhartha", "pbsc", "siddhartha college of arts"],
    "DEG005": ["srr & cvr government degree college", "srr cvr", "srr and cvr", "srr"],
    "DEG006": ["nalanda degree college", "nalanda", "ndc"],
    "DEG007": ["sri durga malleswara siddhartha mahila kalasala", "sdmsmk", "siddhartha mahila"],
    "DEG008": ["aditya degree college", "aditya degree", "aditya college"],
    "DEG009": ["sarada college", "sarada"],
    "DEG010": ["triveni mahila degree college", "triveni mahila", "triveni"],
    "NIT001": ["national institute of technology tiruchirappalli", "nit trichy", "nit tiruchirappalli", "nitt"],
    "NIT002": ["national institute of technology rourkela", "nit rourkela"],
    "NIT003": ["national institute of technology karnataka surathkal", "nit surathkal", "nit karnataka", "nitk"],
    "NIT004": ["national institute of technology calicut", "nit calicut", "nit kozhikode", "nitc"],
    "NIT005": ["national institute of technology warangal", "nit warangal", "nitw"],
    "IIT001": ["indian institute of technology madras", "iit madras", "iit chennai", "iitm"],
    "IIT002": ["indian institute of technology delhi", "iit delhi", "iitd"],
    "IIT003": ["indian institute of technology bombay", "iit bombay", "iit mumbai", "iitb"],
    "IIT004": ["indian institute of technology kanpur", "iit kanpur", "iitk"],
    "IIT005": ["indian institute of technology kharagpur", "iit kharagpur", "iitkgp"],
}


def load_json_file(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json_file(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


class ModelState:
    def __init__(self) -> None:
        self.bundle: Optional[dict] = None
        self.labels: dict = {}
        self.report: dict = {}
        self.reload()

    def reload(self) -> None:
        if not MODEL_PATH.exists() or not REPORT_PATH.exists():
            train_and_evaluate()
        self.bundle = joblib.load(MODEL_PATH)
        self.labels = load_json_file(LABELS_PATH, {"intents": []})
        self.report = load_json_file(REPORT_PATH, {})


db.init_db()
LOGOS_DIR.mkdir(parents=True, exist_ok=True)
STATE = ModelState()


def hash_password_pbkdf2(password: str, salt_hex: Optional[str] = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120000)
    return salt.hex(), dk.hex()


def sign_token(payload: dict) -> str:
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(TOKEN_SECRET, b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def verify_token(token: str) -> dict:
    try:
        b64, sig = token.split(".", 1)
        expected = hmac.new(TOKEN_SECRET, b64.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            raise ValueError("Invalid signature")
        padded = b64 + "=" * (-len(b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        if payload.get("exp", 0) < time.time():
            raise ValueError("Token expired")
        return payload
    except Exception as exc:
        raise HTTPException(status_code=401, detail=f"Invalid or expired admin token: {exc}")


def require_admin(authorization: Optional[str] = Header(default=None)) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Administrator authorization required")
    token = authorization[7:].strip()
    payload = verify_token(token)
    if payload.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Administrator role required")
    return payload


def norm_text(s: str) -> str:
    return re.sub(r"[^a-z0-9\u0C00-\u0C7F]+", " ", str(s or "").lower()).strip()


def get_live_colleges_and_courses(active_only: bool = True) -> tuple[list[dict], list[dict]]:
    conn = db.get_conn()
    try:
        where = "WHERE status = 'active'" if active_only else ""
        c_rows = conn.execute(f"SELECT * FROM colleges {where} ORDER BY college_name ASC").fetchall()
        colleges = [db.row_to_dict(r) for r in c_rows]
        if active_only:
            co_rows = conn.execute(
                "SELECT co.* FROM courses co JOIN colleges c ON c.college_id = co.college_id WHERE c.status = 'active' ORDER BY co.college_id, co.id"
            ).fetchall()
        else:
            co_rows = conn.execute("SELECT * FROM courses ORDER BY college_id, id").fetchall()
        courses = [db.row_to_dict(r) for r in co_rows]
        return colleges, courses
    finally:
        conn.close()


TELUGU_ENTITY_ALIASES = (
    ("ఆంధ్ర లొయోలా", "andhra loyola college"),
    ("లొయోలా", "andhra loyola college"),
    ("కెబిఎన్", "kbn college"),
    ("కె.బి.ఎన్", "kbn college"),
    ("మారిస్ స్టెల్లా", "maris stella college"),
    ("సిద్ధార్థ", "pb siddhartha"),
    ("ఆదిత్య", "aditya degree college"),
    ("నలందా", "nalanda degree college"),
    ("శారద", "sarada college"),
    ("త్రివేణి", "triveni mahila"),
    ("ఎన్ఐటి వరంగల్", "nit warangal"),
    ("వరంగల్", "warangal"),
    ("ఐఐటి మద్రాస్", "iit madras"),
    ("ఐఐటి బాంబే", "iit bombay"),
    ("ఐఐటి ఢిల్లీ", "iit delhi"),
    ("విజయవాడ", "vijayawada"),
    ("హైదరాబాద్", "hyderabad"),
    ("చెన్నై", "chennai"),
    ("బిటెక్", "btech"),
    ("బిఎస్సీ", "bsc"),
    ("బికాం", "bcom"),
    ("బిబిఎ", "bba"),
    ("బిసిఎ", "bca"),
    ("ఎంటెక్", "mtech"),
)


def _transliterate_for_entities(text: str) -> str:
    out = str(text or "")
    for te_term, en_term in TELUGU_ENTITY_ALIASES:
        if te_term in out:
            out = out.replace(te_term, f" {en_term} ")
    return out


def extract_entities(query: str) -> dict:
    q = norm_text(_transliterate_for_entities(query))
    words = q.split()
    colleges, courses = get_live_colleges_and_courses(active_only=True)
    college_map = {c["college_id"]: c for c in colleges}

    alias_map: Dict[str, List[str]] = {}
    for c in colleges:
        cid = c["college_id"]
        names = [norm_text(c["college_name"])]
        names.extend(STATIC_ALIASES.get(cid, []))
        alias_map[cid] = [n for n in dict.fromkeys(names) if len(n) >= 3]

    matched_colleges: List[str] = []
    for cid, aliases in alias_map.items():
        if any(f" {a} " in f" {q} " for a in aliases):
            matched_colleges.append(cid)

    if not matched_colleges:
        rev = {alias: cid for cid, aliases in alias_map.items() for alias in aliases}
        alias_keys = list(rev.keys())
        for n in (3, 2):
            for i in range(max(0, len(words) - n + 1)):
                phrase = " ".join(words[i : i + n])
                if len(phrase) < 5:
                    continue
                close = difflib.get_close_matches(phrase, alias_keys, n=1, cutoff=0.82)
                if close:
                    cid = rev[close[0]]
                    if cid not in matched_colleges:
                        matched_colleges.append(cid)

    locations = sorted(
        {c["city_place"] for c in colleges if c["city_place"]}
        | {c["district"] for c in colleges if c["district"]}
        | {c["state"] for c in colleges if c["state"]},
        key=len,
        reverse=True,
    )
    matched_locations = [loc for loc in locations if f" {norm_text(loc)} " in f" {q} "]
    if not matched_locations:
        loc_norm = {norm_text(loc): loc for loc in locations if len(norm_text(loc)) >= 4}
        for w in words:
            if len(w) >= 5:
                close = difflib.get_close_matches(w, list(loc_norm.keys()), n=1, cutoff=0.80)
                if close:
                    matched_locations.append(loc_norm[close[0]])
                    break

    course_names = sorted({r["course_name"] for r in courses if r["course_name"]}, key=len, reverse=True)
    matched_courses = [c for c in course_names if f" {norm_text(c)} " in f" {q} "]
    if not matched_courses:
        if re.search(r"\b(b\s*tech|btech)\b", q):
            matched_courses.append("B.Tech")
        if re.search(r"\b(m\s*tech|mtech)\b", q):
            matched_courses.append("M.Tech")
        if re.search(r"\b(b\s*sc|bsc)\b", q):
            matched_courses.append("B.Sc")
        if re.search(r"\b(b\s*com|bcom)\b", q):
            matched_courses.append("B.Com")
        if re.search(r"\bbba\b", q):
            matched_courses.append("BBA")
        if re.search(r"\bbca\b", q):
            matched_courses.append("BCA")

    return {
        "college_ids": matched_colleges,
        "college_names": [college_map[cid]["college_name"] for cid in matched_colleges if cid in college_map],
        "locations": matched_locations,
        "courses": matched_courses,
    }


def find_knowledge_base_match(query: str) -> Optional[dict]:
    """Immediate retrieval of admin-verified SQLite knowledge base and education_knowledge_base entries."""
    conn = db.get_conn()
    try:
        rows = [db.row_to_dict(r) for r in conn.execute("SELECT * FROM knowledge_base ORDER BY id DESC").fetchall()]
    finally:
        conn.close()

    # Append vetted general guidance entries from education_knowledge_base.json as secondary pool
    kb_doc = load_json_file(EDU_KB_PATH, {})
    for g in kb_doc.get("general_guidance_entries", []):
        rows.append({
            "id": g.get("id", "edu_kb"),
            "question_pattern": g.get("question", ""),
            "intent": g.get("intent", "general_student_questions"),
            "answer_en": g.get("answer_en", ""),
            "answer_te": g.get("answer_te", ""),
            "source_url": g.get("source_url", ""),
            "source_name": g.get("source_name", "Verified Education Portal"),
            "academic_year": g.get("academic_year", "2025-26"),
            "verification_status": g.get("verification_status", "Officially Verified"),
            "priority": 2,
        })

    if not rows:
        return None

    q_norm = norm_text(query)
    best = None
    best_score = 0.0
    for r in rows:
        p_norm = norm_text(r.get("question_pattern", ""))
        if not p_norm:
            continue
        if q_norm == p_norm or p_norm in q_norm or q_norm in p_norm:
            score = 0.96
        else:
            score = difflib.SequenceMatcher(None, q_norm, p_norm).ratio()
            q_tokens = set(q_norm.split())
            p_tokens = set(p_norm.split())
            if q_tokens and p_tokens:
                jaccard = len(q_tokens & p_tokens) / len(q_tokens | p_tokens)
                score = max(score, jaccard)
        # Prefer admin-added SQLite entries slightly over static file guidance on ties
        if not r.get("priority"):
            score = min(0.99, score + 0.02)
        if score > best_score:
            best_score = score
            best = r
    if best and best_score >= 0.62:
        best["match_score"] = round(best_score, 4)
        return best
    return None


def extract_academic_year_query(query: str) -> Optional[str]:
    q = str(query or "").lower()
    m = re.search(r"\b(20\d{2}\s*[-–]\s*(?:20)?\d{2}|20\d{2})\b", q)
    if m:
        return m.group(1).replace(" ", "")
    if re.search(r"\b(last year|previous year|past year|old fee|historical|earlier year)\b|గత సంవత్సరం|పాత", q):
        return "historical"
    return None


def resolve_historical_fallback(college_ids: List[str], intent: str, query: str) -> dict:
    """
    Priority 1: Latest verified official current college/course metrics in SQLite.
    Priority 2: Previous academic-year official college/NIRF historical records in SQLite.
    Priority 3: Approved historical supporting/Kaggle datasets in SQLite.
    Priority 4: Documented multi-record summary calculation only if multiple approved points exist.
    """
    conn = db.get_conn()
    req_year = extract_academic_year_query(query)
    try:
        if not college_ids:
            # No specific college mentioned; return recent approved official historical snapshots if asked about last year/nirf
            if req_year or intent in ("historical_fees_placements", "nirf_rankings"):
                rows = [
                    db.row_to_dict(r)
                    for r in conn.execute(
                        "SELECT * FROM historical_college_records WHERE approval_status = 'approved' ORDER BY academic_year DESC, id ASC LIMIT 8"
                    ).fetchall()
                ]
                return {"academic_year_requested": req_year, "records": rows, "priority_used": 2 if rows else None}
            return {"academic_year_requested": req_year, "records": [], "priority_used": None}

        placeholders = ",".join("?" for _ in college_ids)
        fees_rows = [
            db.row_to_dict(r)
            for r in conn.execute(
                f"SELECT * FROM historical_fees WHERE college_id IN ({placeholders}) AND approval_status = 'approved' ORDER BY academic_year DESC, id DESC",
                tuple(college_ids),
            ).fetchall()
        ]
        place_rows = [
            db.row_to_dict(r)
            for r in conn.execute(
                f"SELECT * FROM historical_placements WHERE college_id IN ({placeholders}) AND approval_status = 'approved' ORDER BY academic_year DESC, id DESC",
                tuple(college_ids),
            ).fetchall()
        ]
        adm_rows = [
            db.row_to_dict(r)
            for r in conn.execute(
                f"SELECT * FROM admission_records WHERE college_id IN ({placeholders}) AND approval_status = 'approved' ORDER BY academic_year DESC, id DESC",
                tuple(college_ids),
            ).fetchall()
        ]
        gen_rows = [
            db.row_to_dict(r)
            for r in conn.execute(
                f"""
                SELECT * FROM historical_college_records
                WHERE college_id IN ({placeholders}) AND approval_status = 'approved'
                ORDER BY CASE source_tier WHEN 'official' THEN 1 WHEN 'government_nirf' THEN 2 ELSE 3 END, academic_year DESC, id DESC
                """,
                tuple(college_ids),
            ).fetchall()
        ]

        if req_year and req_year != "historical":
            yr_filter = lambda rs: [r for r in rs if req_year in str(r.get("academic_year", ""))] or rs
            fees_rows = yr_filter(fees_rows)
            place_rows = yr_filter(place_rows)
            adm_rows = yr_filter(adm_rows)
            gen_rows = yr_filter(gen_rows)

        has_official = any(r.get("source_tier") in ("official", "government_nirf") for r in gen_rows)
        priority_used = 2 if has_official else (3 if gen_rows else None)
        return {
            "academic_year_requested": req_year,
            "priority_used": priority_used,
            "fees": fees_rows,
            "placements": place_rows,
            "admissions": adm_rows,
            "records": gen_rows,
        }
    finally:
        conn.close()


def _hydrate_live_intel_row(item: dict) -> dict:
    parsed = {}
    raw_json = item.get("structured_json") or item.get("extracted_json") or ""
    if raw_json:
        try:
            parsed = json.loads(raw_json) if isinstance(raw_json, str) else dict(raw_json)
        except Exception:
            parsed = {}
    item["extracted_json_parsed"] = parsed
    prev_raw = item.get("previous_value") or ""
    try:
        item["previous_value_parsed"] = json.loads(prev_raw) if prev_raw and prev_raw.strip().startswith("{") else None
    except Exception:
        item["previous_value_parsed"] = None
    ext_val = item.get("extracted_value") or ""
    item["summary_text"] = ext_val
    item["source_name"] = item.get("source_title") or item.get("source_name") or "Official Source"
    item["source_tier"] = item.get("source_type") or item.get("source_tier") or "official"
    item["conflict_note"] = item.get("conflict_details") or ""
    item["fee_value"] = (
        parsed.get("hostel_fee")
        or parsed.get("annual_fee")
        or (", ".join(parsed.get("extracted_fee_mentions")[:2]) if isinstance(parsed.get("extracted_fee_mentions"), list) and parsed.get("extracted_fee_mentions") else "")
        or parsed.get("median_package")
        or ""
    )
    return item


def _hydrate_source_url_row(s: dict) -> dict:
    s["url"] = s.get("source_url") or s.get("url") or ""
    s["label"] = s.get("source_title") or s.get("label") or s.get("source_type") or "Official Source"
    code = s.get("last_status_code") or 0
    s["last_status"] = f"HTTP {code}" if code else ("checked" if s.get("last_checked") else "pending")
    s["priority"] = 1 if s.get("is_manual") else 2
    return s


def _hydrate_refresh_log_row(l: dict) -> dict:
    res_st = l.get("result_status") or l.get("status") or "success"
    l["status"] = res_st
    l["details"] = l.get("error_detail") or f"HTTP {l.get('http_status', 0)} · {l.get('records_updated', 0)} updated"
    return l


def _resolve_college_live_bundle(college_id: str, category_filter: Optional[str] = None) -> dict:
    cid = str(college_id or "").strip().upper()
    conn = db.get_conn()
    try:
        c_row = conn.execute("SELECT * FROM colleges WHERE college_id = ?", (cid,)).fetchone()
        if not c_row:
            raise HTTPException(status_code=404, detail=f"College '{cid}' not found")
        college = db.row_to_dict(c_row)
        courses = [db.row_to_dict(r) for r in conn.execute("SELECT * FROM courses WHERE college_id = ? ORDER BY id ASC", (cid,)).fetchall()]
        intel_sql = "SELECT * FROM college_live_intel WHERE college_id = ?"
        params: list = [cid]
        if category_filter:
            intel_sql += " AND category = ?"
            params.append(category_filter)
        intel_sql += " ORDER BY CASE verification_status WHEN 'Officially Verified' THEN 1 WHEN 'Officially Published' THEN 2 WHEN 'Secondary Source' THEN 3 WHEN 'Historical' THEN 4 WHEN 'Needs Review' THEN 5 ELSE 6 END, id ASC"
        intel_rows = [_hydrate_live_intel_row(db.row_to_dict(r)) for r in conn.execute(intel_sql, tuple(params)).fetchall()]
        sources = [_hydrate_source_url_row(db.row_to_dict(r)) for r in conn.execute("SELECT * FROM college_source_urls WHERE college_id = ? ORDER BY is_manual DESC, id ASC", (cid,)).fetchall()]
        hist = [
            db.row_to_dict(r)
            for r in conn.execute(
                "SELECT * FROM historical_college_records WHERE college_id = ? AND approval_status = 'approved' ORDER BY academic_year DESC, id DESC",
                (cid,),
            ).fetchall()
        ]
        return {
            "college": college,
            "courses": courses,
            "live_intel": intel_rows,
            "sources": sources,
            "historical_records": hist,
        }
    finally:
        conn.close()


def _attach_live_intel_for_colleges(college_ids: List[str]) -> tuple[dict, dict]:
    clean_ids = [str(cid).strip().upper() for cid in dict.fromkeys(college_ids) if cid][:6]
    if not clean_ids:
        return {}, {}
    conn = db.get_conn()
    try:
        placeholders = ",".join("?" for _ in clean_ids)
        intel_by_col: Dict[str, Dict[str, List[dict]]] = {cid: {} for cid in clean_ids}
        for r in conn.execute(
            f"SELECT * FROM college_live_intel WHERE college_id IN ({placeholders}) ORDER BY id ASC",
            tuple(clean_ids),
        ).fetchall():
            item = _hydrate_live_intel_row(db.row_to_dict(r))
            intel_by_col.setdefault(item["college_id"], {}).setdefault(item["category"], []).append(item)

        courses_by_col: Dict[str, List[dict]] = {cid: [] for cid in clean_ids}
        for r in conn.execute(
            f"SELECT * FROM courses WHERE college_id IN ({placeholders}) ORDER BY id ASC",
            tuple(clean_ids),
        ).fetchall():
            courses_by_col[r["college_id"]].append(db.row_to_dict(r))
        return intel_by_col, courses_by_col
    finally:
        conn.close()


def classify_query(query: str) -> dict:
    assert STATE.bundle is not None
    pipe = STATE.bundle["pipeline"]
    sem_vec = STATE.bundle["semantic_vectorizer"]
    sem_mat = STATE.bundle["semantic_matrix"]
    train_texts = STATE.bundle["training_texts"]
    train_labels = STATE.bundle["training_labels"]
    thresholds = STATE.bundle.get("confidence_thresholds") or {"high": 0.50, "medium": 0.32, "low": 0.22}

    cleaned = preprocess_text(query)
    probs = pipe.predict_proba([cleaned])[0]
    classes = list(pipe.classes_)
    ranked_idx = np.argsort(probs)[::-1]

    top_intents = [
        {"intent": classes[i], "confidence": round(float(probs[i]), 4)}
        for i in ranked_idx[:3]
    ]
    best_intent = str(top_intents[0]["intent"])
    best_conf = top_intents[0]["confidence"]

    q_sem = sem_vec.transform([cleaned])
    sims = cosine_similarity(q_sem, sem_mat)[0]
    top_sem_idx = np.argsort(sims)[::-1][:3]
    semantic_matches = [
        {
            "matched_pattern": train_texts[i],
            "intent": str(train_labels[i]),
            "similarity": round(float(sims[i]), 4),
        }
        for i in top_sem_idx
    ]
    max_sem = semantic_matches[0]["similarity"] if semantic_matches else 0.0

    tokens = set(norm_text(query).split())
    has_edu_keyword = bool(tokens & EDUCATION_KEYWORDS) or any(
        w in norm_text(query) for w in ("colg", "colge", "hostal", "scolarship", "placment", "admision", "eligibilty")
    )
    is_telugu = bool(re.search(r"[\u0C00-\u0C7F]", query))
    entities = extract_entities(query)
    has_entity = bool(entities["college_ids"] or entities["locations"] or entities["courses"])
    kb_hit = find_knowledge_base_match(query)

    effective_conf = kb_hit["match_score"] if kb_hit else best_conf
    if not (bool(kb_hit) or has_edu_keyword or has_entity or is_telugu or max_sem >= 0.42 or best_conf >= thresholds.get("low", 0.22)):
        confidence_band = "unknown"
    elif effective_conf >= thresholds.get("high", 0.50):
        confidence_band = "high"
    elif effective_conf >= thresholds.get("medium", 0.32) or has_entity:
        confidence_band = "medium"
    else:
        confidence_band = "low"

    top_sem_intent = semantic_matches[0]["intent"] if semantic_matches else ""
    is_general_without_edu = best_intent == "general_student_questions" and not has_edu_keyword and not has_entity
    is_education_related = (
        bool(kb_hit)
        or has_edu_keyword
        or has_entity
        or is_telugu
        or (max_sem >= 0.50 and top_sem_intent not in ("greetings_small_talk", "general_student_questions", "out_of_scope"))
        or (best_conf >= 0.55 and best_intent != "greetings_small_talk" and not is_general_without_edu)
    )
    if not is_education_related and not kb_hit and best_intent != "greetings_small_talk":
        confidence_band = "unknown"

    return {
        "intent": kb_hit["intent"] if kb_hit else best_intent,
        "confidence": effective_conf,
        "confidence_band": confidence_band,
        "confidence_thresholds": thresholds,
        "top_intents": top_intents,
        "semantic_matches": semantic_matches,
        "max_semantic_similarity": max_sem,
        "is_education_related": is_education_related,
        "entities": entities,
        "knowledge_match": kb_hit,
        "model_version": STATE.bundle.get("model_version", "edunexa-intent-tfidf-logreg-v3.1"),
    }


def optional_secure_ai_explanation(query: str) -> Optional[str]:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={api_key}"
        prompt = (
            "You are EduNexaAI, an academic study tutor for college students. "
            "Answer the following general study/educational question concisely in 3-5 sentences. "
            "Do NOT invent any specific college fees, seat counts, placements, or admission deadlines.\n\nQuestion: "
            + query
        )
        payload = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=8) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return str(body["candidates"][0]["content"]["parts"][0]["text"]).strip()
    except Exception:
        return None


# ---------- Pydantic Schemas ----------
class StudentAuthRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=160)
    password: str = Field(..., min_length=6, max_length=200)
    full_name: str = ""


class IntentRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1200)
    lang: str = "en"
    student_email: str = "guest"
    context: Dict[str, Any] = Field(default_factory=dict)
    log: bool = True


class ConversationResponseUpdate(BaseModel):
    conversation_id: str
    response_text: str = Field(..., max_length=12000)


class FeedbackRequest(BaseModel):
    conversation_id: str = ""
    message_id: str = ""
    user_email: str = "guest"
    question: str = Field(..., min_length=1, max_length=1200)
    answer: str = Field(..., min_length=1, max_length=8000)
    intent: str = "unknown"
    confidence: float = 0.0
    status: str = Field(..., pattern="^(up|down)$")
    is_unanswered: bool = False


class ReportResponseRequest(BaseModel):
    conversation_id: str = ""
    message_id: str = ""
    user_email: str = "guest"
    question: str = ""
    answer: str = Field(..., min_length=1, max_length=8000)
    intent: str = "unknown"
    reason: str = "Reported by student from chat toolbar"


class AdminLoginRequest(BaseModel):
    email: str
    password: str


class AddDatasetSampleRequest(BaseModel):
    intent: str
    pattern: str = Field(..., min_length=2, max_length=500)


class CollegePayload(BaseModel):
    college_id: str = Field(..., min_length=2, max_length=32)
    college_name: str = Field(..., min_length=2, max_length=220)
    college_type: str = "Degree"
    affiliation: str = ""
    established_year: str = ""
    official_website: str = ""
    description: str = ""
    initials: str = ""
    accent: str = "#F14666"
    state: str = ""
    district: str = ""
    city_place: str = ""
    address: str = ""
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    coord_precision: str = "Officially Published"
    admission_portal_name: str = ""
    admission_portal_url: str = ""
    fee_note: str = ""
    fee_status: str = "Officially Published"
    hostel_available: str = "Verify hostel notice on official portal"
    hostel_note: str = ""
    hostel_status: str = "Not Found"
    placement_note: str = ""
    placement_status: str = "Not Found"
    nirf_rank: str = ""
    source_name: str = ""
    source_url: str = ""
    last_verified: str = ""
    status: str = "active"
    initial_course: Optional[Dict[str, Any]] = None


class CoursePayload(BaseModel):
    college_id: str
    course_level: str = "UG"
    course_name: str = Field(..., min_length=1, max_length=120)
    specialization: str = ""
    degree_programme: str = ""
    duration: str = ""
    admission_process: str = ""
    eligibility: str = ""
    entrance_exams: str = ""
    seat_intake: str = ""
    tuition_fee: str = ""
    hostel_fee: str = ""
    mess_fee: str = ""
    other_charges: str = ""
    academic_year: str = ""
    fee_source_url: str = ""
    placement_stats: str = ""
    average_package: str = ""
    highest_package: str = ""
    placement_year: str = ""
    internship_info: str = ""
    placement_source_url: str = ""
    verification_status: str = "Officially Published"
    source_url: str = ""
    source_year: str = ""


class KnowledgePayload(BaseModel):
    question_pattern: str = Field(..., min_length=2, max_length=500)
    intent: str = "general_student_questions"
    answer_en: str = Field(..., min_length=2, max_length=4000)
    answer_te: str = ""
    source_url: str = ""
    verification_status: str = "Officially Verified"


class StudentStatusPayload(BaseModel):
    status: str = Field(..., pattern="^(active|inactive)$")


# ---------- FastAPI App ----------
app = FastAPI(title="EduNexaAI University Management & ML Guidance API", version="3.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict:
    colleges, courses = get_live_colleges_and_courses(active_only=True)
    conn = db.get_conn()
    try:
        student_count = conn.execute("SELECT COUNT(*) FROM students").fetchone()[0]
    finally:
        conn.close()
    return {
        "status": "ok",
        "database": "sqlite3 (data/edunexa.db)",
        "model_version": STATE.bundle.get("model_version") if STATE.bundle else None,
        "num_intents": len(STATE.labels.get("intents", [])),
        "held_out_accuracy": STATE.report.get("held_out_metrics", {}).get("accuracy"),
        "external_ai_configured": bool(os.environ.get("GEMINI_API_KEY")),
        "colleges_loaded": len(colleges),
        "records_loaded": len(courses),
        "students_registered": student_count,
    }


@app.get("/api/public/colleges")
def public_colleges() -> dict:
    colleges, courses = get_live_colleges_and_courses(active_only=True)
    conn = db.get_conn()
    try:
        h_rows = [
            db.row_to_dict(r)
            for r in conn.execute(
                "SELECT * FROM historical_college_records WHERE approval_status = 'approved' ORDER BY academic_year DESC, id ASC"
            ).fetchall()
        ]
    finally:
        conn.close()
    hist_by_col: Dict[str, List[dict]] = {}
    for hr in h_rows:
        if hr.get("college_id"):
            hist_by_col.setdefault(hr["college_id"], []).append(hr)
    return {
        "colleges": colleges,
        "courses": courses,
        "historical_records": hist_by_col,
        "count": len(colleges),
    }


@app.get("/api/public/college-history/{college_id}")
def public_college_history(college_id: str) -> dict:
    hist = resolve_historical_fallback([college_id], "historical_fees_placements", "historical")
    cid = college_id.strip().upper()
    conn = db.get_conn()
    try:
        prev_snapshots = []
        for r in conn.execute(
            "SELECT id, category, academic_year, extracted_value, extracted_value AS summary_text, previous_value, previous_academic_year, previous_source_url, publication_date, last_checked, source_url, verification_status FROM college_live_intel WHERE college_id = ? AND previous_value != '' ORDER BY id ASC",
            (cid,),
        ).fetchall():
            d = db.row_to_dict(r)
            try:
                d["previous_value_parsed"] = json.loads(d["previous_value"])
            except Exception:
                d["previous_value_parsed"] = None
            prev_snapshots.append(d)
        hist["live_previous_versions"] = prev_snapshots
        return hist
    finally:
        conn.close()


@app.get("/api/public/college-latest/{college_id}")
def public_college_latest(college_id: str) -> dict:
    bundle = _resolve_college_live_bundle(college_id)
    by_cat: Dict[str, List[dict]] = {}
    for row in bundle["live_intel"]:
        by_cat.setdefault(row["category"], []).append(row)
    return {
        "college": bundle["college"],
        "courses": bundle["courses"],
        "categories": by_cat,
        "live_intel": bundle["live_intel"],
        "sources": bundle["sources"],
        "historical_records": bundle["historical_records"],
    }


@app.get("/api/public/college-sources/{college_id}")
def public_college_sources(college_id: str) -> dict:
    bundle = _resolve_college_live_bundle(college_id)
    return {"college": bundle["college"], "sources": bundle["sources"]}


@app.get("/api/public/college-internships/{college_id}")
def public_college_internships(college_id: str) -> dict:
    bundle = _resolve_college_live_bundle(college_id, category_filter="internships")
    return {
        "college": bundle["college"],
        "internships": bundle["live_intel"],
        "course_internship_notes": [
            {"course_name": c["course_name"], "specialization": c["specialization"], "internship_info": c["internship_info"]}
            for c in bundle["courses"]
        ],
    }


@app.get("/api/public/college-placements/{college_id}")
def public_college_placements(college_id: str) -> dict:
    bundle = _resolve_college_live_bundle(college_id, category_filter="placements")
    return {
        "college": bundle["college"],
        "placements": bundle["live_intel"],
        "course_placements": [
            {
                "course_name": c["course_name"],
                "specialization": c["specialization"],
                "placement_stats": c["placement_stats"],
                "average_package": c["average_package"],
                "highest_package": c["highest_package"],
                "placement_year": c["placement_year"],
            }
            for c in bundle["courses"]
        ],
        "historical_placements": [h for h in bundle["historical_records"] if "place" in str(h.get("category", "")).lower()],
    }


@app.get("/api/public/college-fees/{college_id}")
def public_college_fees(college_id: str) -> dict:
    bundle = _resolve_college_live_bundle(college_id, category_filter="fees")
    return {
        "college": bundle["college"],
        "fees_live": bundle["live_intel"],
        "courses": [
            {
                "course_level": c["course_level"],
                "course_name": c["course_name"],
                "specialization": c["specialization"],
                "duration": c["duration"],
                "tuition_fee": c["tuition_fee"],
                "total_fee": c.get("total_fee", ""),
                "hostel_fee": c["hostel_fee"],
                "mess_fee": c["mess_fee"],
                "other_charges": c["other_charges"],
                "academic_year": c["academic_year"],
                "fee_source_url": c["fee_source_url"] or c["source_url"],
                "verification_status": c["verification_status"],
            }
            for c in bundle["courses"]
        ],
        "historical_fees": [h for h in bundle["historical_records"] if "fee" in str(h.get("category", "")).lower()],
    }


@app.get("/api/public/compare-colleges")
def public_compare_colleges(ids: str = Query(..., description="Comma-separated up to 4 college IDs")) -> dict:
    raw_ids = [x.strip().upper() for x in ids.split(",") if x.strip()][:4]
    if not raw_ids:
        raise HTTPException(status_code=400, detail="Provide at least one college ID via ?ids=DEG001,DEG002")
    items = []
    for cid in dict.fromkeys(raw_ids):
        b = _resolve_college_live_bundle(cid)
        cat_map: Dict[str, dict] = {}
        for row in b["live_intel"]:
            cat_map.setdefault(row["category"], row)
        col = b["college"]
        tuition_vals = [float(c["tuition_fee"]) for c in b["courses"] if str(c.get("tuition_fee") or "").replace(".", "", 1).isdigit()]
        med_vals = [float(c["average_package"]) for c in b["courses"] if str(c.get("average_package") or "").replace(".", "", 1).isdigit()]
        items.append({
            "college_id": col["college_id"],
            "college_name": col["college_name"],
            "college_type": col["college_type"],
            "city_place": col["city_place"],
            "state": col["state"],
            "nirf_rank": col["nirf_rank"] or "Not Disclosed",
            "official_website": col["official_website"],
            "courses_offered": sorted({f"{c['course_name']} ({c['specialization']})" if c.get("specialization") and c["specialization"] != c["course_name"] else c["course_name"] for c in b["courses"]}),
            "tuition_range_inr": [min(tuition_vals), max(tuition_vals)] if tuition_vals else None,
            "fees_intel": cat_map.get("fees"),
            "hostel_available": col.get("hostel_available") or "Not Found",
            "hostel_intel": cat_map.get("hostel"),
            "internships_intel": cat_map.get("internships"),
            "placements_intel": cat_map.get("placements"),
            "median_salary_lpa": med_vals[0] if med_vals else None,
            "admissions_intel": cat_map.get("admissions"),
            "scholarships_intel": cat_map.get("scholarships"),
            "notifications_intel": cat_map.get("notifications"),
            "sources_count": len(b["sources"]),
        })
    return {"compared_count": len(items), "colleges": items}


# ---------- Student Auth Sync ----------
@app.post("/api/auth/register")
def register_student(req: StudentAuthRequest) -> dict:
    email = req.email.strip().lower()
    if not re.match(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", email):
        raise HTTPException(status_code=400, detail="Invalid email address")
    salt_hex, hash_hex = hash_password_pbkdf2(req.password)
    now = db.utc_now()
    conn = db.get_conn()
    try:
        exists = conn.execute("SELECT email FROM students WHERE email = ?", (email,)).fetchone()
        if exists:
            raise HTTPException(status_code=409, detail="An account with this email already exists.")
        conn.execute(
            """
            INSERT INTO students (email, full_name, password_salt, password_hash, status, registered_at, last_login_at)
            VALUES (?, ?, ?, ?, 'active', ?, ?)
            """,
            (email, req.full_name.strip(), salt_hex, hash_hex, now, now),
        )
        conn.commit()
        return {"registered": True, "email": email, "status": "active"}
    finally:
        conn.close()


@app.post("/api/auth/login")
def login_student(req: StudentAuthRequest) -> dict:
    email = req.email.strip().lower()
    conn = db.get_conn()
    try:
        row = conn.execute("SELECT * FROM students WHERE email = ?", (email,)).fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="Account not found")
        if row["status"] != "active":
            raise HTTPException(status_code=403, detail="This student account has been deactivated by an administrator.")
        _, actual_hash = hash_password_pbkdf2(req.password, row["password_salt"])
        if not hmac.compare_digest(actual_hash, row["password_hash"]):
            raise HTTPException(status_code=401, detail="Incorrect email or password")
        conn.execute("UPDATE students SET last_login_at = ? WHERE email = ?", (db.utc_now(), email))
        conn.commit()
        return {"authenticated": True, "email": email, "full_name": row["full_name"], "status": row["status"]}
    finally:
        conn.close()


# ---------- Chatbot Intent, Response Logging & Feedback ----------
@app.post("/api/chat/intent")
def predict_intent(req: IntentRequest) -> dict:
    result = classify_query(req.query)
    ent = result["entities"]
    has_entity = bool(ent["college_ids"] or ent["locations"] or ent["courses"])
    is_unanswered = (not result["is_education_related"]) or (
        not result["knowledge_match"]
        and result["confidence"] < 0.34
        and result["max_semantic_similarity"] < 0.42
        and not has_entity
    )

    external_study_answer = None
    if not result["knowledge_match"] and (
        result["intent"] == "general_student_questions"
        or (result["is_education_related"] and result["confidence"] < 0.26)
    ):
        external_study_answer = optional_secure_ai_explanation(req.query)

    conv_id = f"q-{int(time.time()*1000)}-{secrets.token_hex(3)}"
    if req.log:
        conn = db.get_conn()
        try:
            conn.execute(
                """
                INSERT INTO conversations (
                    id, student_email, question, response_text, intent, confidence,
                    is_education_related, is_unanswered, created_at
                ) VALUES (?, ?, ?, '', ?, ?, ?, ?, ?)
                """,
                (
                    conv_id,
                    req.student_email or "guest",
                    req.query,
                    result["intent"],
                    result["confidence"],
                    1 if result["is_education_related"] else 0,
                    1 if is_unanswered else 0,
                    db.utc_now(),
                ),
            )
            conn.commit()
        finally:
            conn.close()

    target_ids = list(ent.get("college_ids") or [])
    if not target_ids and isinstance(req.context, dict) and req.context.get("last_colleges"):
        target_ids = [str(x) for x in req.context.get("last_colleges")[:6] if x]
    historical_fallback = resolve_historical_fallback(target_ids, result["intent"], req.query)
    live_intel_by_college, live_courses_by_college = _attach_live_intel_for_colleges(target_ids)

    return {
        **result,
        "conversation_id": conv_id,
        "is_unanswered": is_unanswered,
        "external_study_answer": external_study_answer,
        "historical_fallback": historical_fallback,
        "live_intel_by_college": live_intel_by_college,
        "live_courses_by_college": live_courses_by_college,
    }


@app.post("/api/chat/response-log")
def log_bot_response(req: ConversationResponseUpdate) -> dict:
    conn = db.get_conn()
    try:
        conn.execute(
            "UPDATE conversations SET response_text = ? WHERE id = ?",
            (req.response_text[:4000], req.conversation_id),
        )
        conn.commit()
        return {"updated": True}
    finally:
        conn.close()


@app.post("/api/feedback")
def submit_feedback(req: FeedbackRequest) -> dict:
    now = db.utc_now()
    conn = db.get_conn()
    try:
        msg_id = req.message_id.strip()
        conv_id = req.conversation_id.strip()
        user_email = (req.user_email or "guest").strip().lower()
        existing = None
        if msg_id:
            existing = conn.execute(
                "SELECT id FROM feedback WHERE message_id = ? AND LOWER(user_email) = ?",
                (msg_id, user_email),
            ).fetchone()
        elif conv_id:
            existing = conn.execute(
                "SELECT id FROM feedback WHERE conversation_id = ? AND LOWER(user_email) = ? AND message_id = ''",
                (conv_id, user_email),
            ).fetchone()

        if existing:
            fb_id = existing["id"]
            conn.execute(
                """
                UPDATE feedback
                SET status = ?, question = ?, answer = ?, intent = ?, confidence = ?, is_unanswered = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    req.status,
                    req.question,
                    req.answer[:2000],
                    req.intent,
                    req.confidence,
                    1 if req.is_unanswered else 0,
                    now,
                    fb_id,
                ),
            )
            action = "updated"
        else:
            fb_id = f"fb-{int(time.time()*1000)}-{secrets.token_hex(3)}"
            conn.execute(
                """
                INSERT INTO feedback (
                    id, conversation_id, message_id, user_email, question, answer,
                    intent, confidence, status, is_unanswered, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    fb_id,
                    conv_id,
                    msg_id,
                    user_email,
                    req.question,
                    req.answer[:2000],
                    req.intent,
                    req.confidence,
                    req.status,
                    1 if req.is_unanswered else 0,
                    now,
                    now,
                ),
            )
            action = "inserted"

        if conv_id:
            conn.execute(
                "UPDATE conversations SET feedback_status = ?, response_text = COALESCE(NULLIF(response_text, ''), ?) WHERE id = ?",
                (req.status, req.answer[:4000], conv_id),
            )
        conn.commit()
        return {"saved": True, "id": fb_id, "status": req.status, "action": action, "timestamp": now}
    finally:
        conn.close()


@app.post("/api/chat/report")
def report_bot_response(req: ReportResponseRequest) -> dict:
    rep_id = f"rep-{int(time.time()*1000)}-{secrets.token_hex(3)}"
    now = db.utc_now()
    conn = db.get_conn()
    try:
        conn.execute(
            """
            INSERT INTO reported_responses (
                id, conversation_id, message_id, user_email, question, answer, intent, reason, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rep_id,
                req.conversation_id.strip(),
                req.message_id.strip(),
                (req.user_email or "guest").strip().lower(),
                req.question,
                req.answer[:2000],
                req.intent,
                req.reason,
                now,
            ),
        )
        if req.conversation_id:
            conn.execute("UPDATE conversations SET is_unanswered = 1 WHERE id = ?", (req.conversation_id.strip(),))
        conn.commit()
        return {"reported": True, "id": rep_id, "timestamp": now}
    finally:
        conn.close()


# ---------- Admin Authentication ----------
@app.post("/api/admin/login")
def admin_login(req: AdminLoginRequest) -> dict:
    email = req.email.strip().lower()
    if not email or not req.password:
        raise HTTPException(status_code=400, detail="Administrator email and password are required")

    conn = db.get_conn()
    try:
        row = conn.execute("SELECT * FROM administrators WHERE LOWER(email) = ?", (email,)).fetchone()
        authenticated = False
        full_name = "EduNexaAI Administrator"
        if row:
            if not row["is_active"]:
                raise HTTPException(status_code=403, detail="Administrator account is inactive")
            _, actual_hash = hash_password_pbkdf2(req.password, row["password_salt"])
            authenticated = hmac.compare_digest(actual_hash, row["password_hash"])
            full_name = row["full_name"] or full_name

        # Respect explicit EDUNEXA_ADMIN_PASSWORD env override if set at runtime
        if not authenticated and hmac.compare_digest(email, ADMIN_EMAIL) and hmac.compare_digest(req.password, ADMIN_PASSWORD):
            authenticated = True

        if not authenticated:
            raise HTTPException(status_code=401, detail="Invalid administrator credentials")

        now = db.utc_now()
        exp = int(time.time()) + 12 * 3600
        token = sign_token({"sub": email, "role": "admin", "exp": exp})
        if row:
            conn.execute("UPDATE administrators SET last_login_at = ? WHERE email = ?", (now, row["email"]))
        db.log_admin_activity(conn, email, "ADMIN_LOGIN", "session", email, "Administrator signed in")
        conn.commit()
        return {"token": token, "role": "admin", "email": email, "full_name": full_name, "expires_at": exp}
    finally:
        conn.close()


@app.get("/api/admin/me")
def admin_me(admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        row = conn.execute(
            "SELECT email, full_name, role, is_active, created_at, last_login_at FROM administrators WHERE LOWER(email) = ?",
            (admin["sub"],),
        ).fetchone()
        return {
            "authenticated": True,
            "email": admin["sub"],
            "role": admin.get("role", "admin"),
            "profile": db.row_to_dict(row) if row else {"email": admin["sub"], "role": "admin"},
        }
    finally:
        conn.close()


@app.get("/api/admin/system-status")
def admin_system_status(_admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        tables = [
            "colleges",
            "courses",
            "students",
            "conversations",
            "feedback",
            "reported_responses",
            "knowledge_base",
            "administrators",
            "admin_activity_logs",
        ]
        counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}
        db_size = db.DB_PATH.stat().st_size if db.DB_PATH.exists() else 0
        return {
            "backend": "ok",
            "database_path": "data/edunexa.db",
            "database_bytes": db_size,
            "table_counts": counts,
            "logos_dir_ready": LOGOS_DIR.exists(),
            "ml_model_version": STATE.bundle.get("model_version") if STATE.bundle else None,
            "ml_intents": len(STATE.labels.get("intents", [])),
            "held_out_accuracy": STATE.report.get("held_out_metrics", {}).get("accuracy"),
        }
    finally:
        conn.close()


# ---------- Admin Overview & Analytics ----------
@app.get("/api/admin/overview")
def admin_overview(_admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        total_students = conn.execute("SELECT COUNT(*) FROM students").fetchone()[0]
        active_students = conn.execute("SELECT COUNT(*) FROM students WHERE status = 'active'").fetchone()[0]
        total_colleges = conn.execute("SELECT COUNT(*) FROM colleges").fetchone()[0]
        active_colleges = conn.execute("SELECT COUNT(*) FROM colleges WHERE status = 'active'").fetchone()[0]
        total_courses = conn.execute("SELECT COUNT(*) FROM courses").fetchone()[0]
        total_conversations = conn.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
        total_responses = conn.execute("SELECT COUNT(*) FROM conversations WHERE response_text != ''").fetchone()[0]
        positive_fb = conn.execute("SELECT COUNT(*) FROM feedback WHERE status = 'up'").fetchone()[0]
        negative_fb = conn.execute("SELECT COUNT(*) FROM feedback WHERE status = 'down'").fetchone()[0]
        unanswered_count = conn.execute("SELECT COUNT(*) FROM conversations WHERE is_unanswered = 1").fetchone()[0]

        conv_rows = [db.row_to_dict(r) for r in conn.execute("SELECT * FROM conversations ORDER BY created_at DESC").fetchall()]
        college_rows = [db.row_to_dict(r) for r in conn.execute("SELECT college_id, college_name FROM colleges").fetchall()]

        # Daily chatbot usage (last 7 days from actual timestamps)
        today = datetime.now(timezone.utc).date()
        day_counts = {str(today - timedelta(days=i)): 0 for i in range(6, -1, -1)}
        for c in conv_rows:
            day = str(c.get("created_at", ""))[:10]
            if day in day_counts:
                day_counts[day] += 1
        daily_usage = [{"date": d, "count": cnt} for d, cnt in day_counts.items()]

        # Student registration activity (last 7 days)
        stu_rows = conn.execute("SELECT registered_at FROM students").fetchall()
        stu_day_counts = {str(today - timedelta(days=i)): 0 for i in range(6, -1, -1)}
        for s in stu_rows:
            day = str(s["registered_at"] or "")[:10]
            if day in stu_day_counts:
                stu_day_counts[day] += 1
        student_activity = [{"date": d, "count": cnt} for d, cnt in stu_day_counts.items()]

        # Most searched colleges (computed dynamically from logged questions)
        col_counter: Counter = Counter()
        for c in conv_rows:
            q_norm = norm_text(c["question"])
            for col in college_rows:
                cid = col["college_id"]
                aliases = [norm_text(col["college_name"])] + STATIC_ALIASES.get(cid, [])
                if any(a and f" {a} " in f" {q_norm} " for a in aliases):
                    col_counter[col["college_name"]] += 1
        most_searched_colleges = [{"college_name": k, "count": v} for k, v in col_counter.most_common(6)]

        # Most popular courses (count in courses table + query mentions)
        course_rows = conn.execute("SELECT course_name, COUNT(*) as cnt FROM courses GROUP BY course_name ORDER BY cnt DESC LIMIT 8").fetchall()
        most_popular_courses = [{"course_name": r["course_name"], "count": r["cnt"]} for r in course_rows]

        recent_questions = conv_rows[:8]
        recent_logs = [db.row_to_dict(r) for r in conn.execute("SELECT * FROM admin_activity_logs ORDER BY id DESC LIMIT 10").fetchall()]

        return {
            "kpis": {
                "total_students": total_students,
                "active_students": active_students,
                "total_colleges": total_colleges,
                "active_colleges": active_colleges,
                "total_courses": total_courses,
                "total_conversations": total_conversations,
                "total_responses": total_responses if total_responses else total_conversations,
                "positive_feedback": positive_fb,
                "negative_feedback": negative_fb,
                "unanswered_questions": unanswered_count,
                "held_out_accuracy": STATE.report.get("held_out_metrics", {}).get("accuracy"),
            },
            "daily_usage": daily_usage,
            "student_activity": student_activity,
            "most_searched_colleges": most_searched_colleges,
            "most_popular_courses": most_popular_courses,
            "recent_questions": recent_questions,
            "recent_admin_activities": recent_logs,
        }
    finally:
        conn.close()


# ---------- College CRUD, Logos, CSV Import/Export ----------
@app.get("/api/admin/colleges")
def admin_list_colleges(
    search: str = "",
    college_type: str = "",
    status: str = "",
    _admin: dict = Depends(require_admin),
) -> dict:
    conn = db.get_conn()
    try:
        rows = [db.row_to_dict(r) for r in conn.execute("SELECT * FROM colleges ORDER BY college_name ASC").fetchall()]
        course_counts = {
            r["college_id"]: r["cnt"]
            for r in conn.execute("SELECT college_id, COUNT(*) as cnt FROM courses GROUP BY college_id").fetchall()
        }
        course_lists: Dict[str, List[str]] = {}
        for r in conn.execute("SELECT DISTINCT college_id, course_name FROM courses").fetchall():
            course_lists.setdefault(r["college_id"], []).append(r["course_name"])

        q = norm_text(search)
        filtered = []
        for c in rows:
            c["course_count"] = course_counts.get(c["college_id"], 0)
            c["courses_list"] = course_lists.get(c["college_id"], [])
            if college_type and c["college_type"] != college_type:
                continue
            if status and c["status"] != status:
                continue
            if q:
                hay = norm_text(f"{c['college_id']} {c['college_name']} {c['city_place']} {c['district']} {c['state']} {' '.join(c['courses_list'])}")
                if q not in hay:
                    continue
            filtered.append(c)
        return {"colleges": filtered, "total": len(filtered)}
    finally:
        conn.close()


@app.get("/api/admin/colleges/export-csv")
def admin_export_colleges_csv(_admin: dict = Depends(require_admin)) -> StreamingResponse:
    colleges, courses = get_live_colleges_and_courses(active_only=False)
    col_map = {c["college_id"]: c for c in colleges}
    buf = io.StringIO()
    fieldnames = [
        "college_id", "college_name", "college_type", "city_place", "district", "state",
        "official_website", "address", "latitude", "longitude", "course_level",
        "course_name", "specialization", "duration", "admission_process", "eligibility",
        "tuition_fee", "hostel_fee", "mess_fee", "average_package", "highest_package",
        "placement_year", "hostel_available", "verification_status", "source_url", "status"
    ]
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    if courses:
        for co in courses:
            c = col_map.get(co["college_id"], {})
            writer.writerow({
                "college_id": co["college_id"],
                "college_name": c.get("college_name", ""),
                "college_type": c.get("college_type", ""),
                "city_place": c.get("city_place", ""),
                "district": c.get("district", ""),
                "state": c.get("state", ""),
                "official_website": c.get("official_website", ""),
                "address": c.get("address", ""),
                "latitude": c.get("latitude", ""),
                "longitude": c.get("longitude", ""),
                "course_level": co.get("course_level", ""),
                "course_name": co.get("course_name", ""),
                "specialization": co.get("specialization", ""),
                "duration": co.get("duration", ""),
                "admission_process": co.get("admission_process", ""),
                "eligibility": co.get("eligibility", ""),
                "tuition_fee": co.get("tuition_fee", ""),
                "hostel_fee": co.get("hostel_fee", ""),
                "mess_fee": co.get("mess_fee", ""),
                "average_package": co.get("average_package", ""),
                "highest_package": co.get("highest_package", ""),
                "placement_year": co.get("placement_year", ""),
                "hostel_available": c.get("hostel_available", ""),
                "verification_status": co.get("verification_status", ""),
                "source_url": co.get("source_url", ""),
                "status": c.get("status", "active"),
            })
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=edunexa_colleges_export.csv"},
    )


@app.get("/api/admin/colleges/{college_id}")
def admin_get_college(college_id: str, _admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        c = conn.execute("SELECT * FROM colleges WHERE college_id = ?", (college_id,)).fetchone()
        if not c:
            raise HTTPException(status_code=404, detail="College not found")
        co = [db.row_to_dict(r) for r in conn.execute("SELECT * FROM courses WHERE college_id = ? ORDER BY id", (college_id,)).fetchall()]
        return {"college": db.row_to_dict(c), "courses": co}
    finally:
        conn.close()


@app.post("/api/admin/colleges")
def admin_create_college(payload: CollegePayload, admin: dict = Depends(require_admin)) -> dict:
    cid = payload.college_id.strip().upper()
    now = db.utc_now()
    initials = payload.initials.strip() or "".join(w[0] for w in payload.college_name.split()[:2]).upper()
    conn = db.get_conn()
    try:
        exists = conn.execute("SELECT college_id FROM colleges WHERE college_id = ?", (cid,)).fetchone()
        if exists:
            raise HTTPException(status_code=409, detail=f"College ID '{cid}' already exists")
        conn.execute(
            """
            INSERT INTO colleges (
                college_id, college_name, college_type, affiliation, established_year,
                official_website, description, logo_url, initials, accent,
                state, district, city_place, address, latitude, longitude, coord_precision,
                admission_portal_name, admission_portal_url, fee_note, fee_status,
                hostel_available, hostel_note, hostel_status, placement_note, placement_status,
                nirf_rank, source_name, source_url, last_verified, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cid, payload.college_name.strip(), payload.college_type.strip(), payload.affiliation.strip(),
                payload.established_year.strip(), payload.official_website.strip(), payload.description.strip(),
                initials, payload.accent.strip() or "#F14666",
                payload.state.strip(), payload.district.strip(), payload.city_place.strip(), payload.address.strip(),
                payload.latitude, payload.longitude, payload.coord_precision.strip(),
                payload.admission_portal_name.strip(), payload.admission_portal_url.strip(),
                payload.fee_note.strip(), payload.fee_status.strip(),
                payload.hostel_available.strip(), payload.hostel_note.strip(), payload.hostel_status.strip(),
                payload.placement_note.strip(), payload.placement_status.strip(),
                payload.nirf_rank.strip(), payload.source_name.strip(), payload.source_url.strip(),
                payload.last_verified.strip() or datetime.now(timezone.utc).date().isoformat(),
                payload.status or "active", now, now,
            ),
        )
        if payload.initial_course and payload.initial_course.get("course_name"):
            ic = payload.initial_course
            conn.execute(
                """
                INSERT INTO courses (
                    college_id, course_level, course_name, specialization, degree_programme, duration,
                    admission_process, eligibility, entrance_exams, seat_intake,
                    tuition_fee, hostel_fee, mess_fee, other_charges, academic_year, fee_source_url,
                    placement_stats, average_package, highest_package, placement_year,
                    internship_info, placement_source_url, verification_status, source_url, source_year
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cid, ic.get("course_level", "UG"), ic.get("course_name", ""),
                    ic.get("specialization", ""), ic.get("degree_programme", ic.get("course_level", "UG")),
                    ic.get("duration", ""),
                    ic.get("admission_process", ""), ic.get("eligibility", ""),
                    ic.get("entrance_exams", ""), ic.get("seat_intake", ""),
                    ic.get("tuition_fee", ""), ic.get("hostel_fee", ""), ic.get("mess_fee", ""),
                    ic.get("other_charges", ""), ic.get("academic_year", ""), ic.get("fee_source_url", ""),
                    ic.get("placement_stats", ""), ic.get("average_package", ""), ic.get("highest_package", ""),
                    ic.get("placement_year", ""), ic.get("internship_info", ""), ic.get("placement_source_url", ""),
                    ic.get("verification_status", payload.fee_status),
                    ic.get("source_url", payload.source_url), ic.get("academic_year", "2026"),
                ),
            )
        db.log_admin_activity(conn, admin["sub"], "CREATE_COLLEGE", "college", cid, f"Created college {payload.college_name}")
        conn.commit()
        try:
            live_engine.seed_college_sources(cid)
            live_engine.ensure_starter_intel_rows(cid, payload.official_website.strip() or payload.source_url.strip())
        except Exception:
            pass
        return {"created": True, "college_id": cid}
    finally:
        conn.close()


@app.put("/api/admin/colleges/{college_id}")
def admin_update_college(college_id: str, payload: CollegePayload, admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        exists = conn.execute("SELECT * FROM colleges WHERE college_id = ?", (college_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="College not found")
        initials = payload.initials.strip() or exists["initials"] or "".join(w[0] for w in payload.college_name.split()[:2]).upper()
        conn.execute(
            """
            UPDATE colleges SET
                college_name = ?, college_type = ?, affiliation = ?, established_year = ?,
                official_website = ?, description = ?, initials = ?, accent = ?,
                state = ?, district = ?, city_place = ?, address = ?,
                latitude = ?, longitude = ?, coord_precision = ?,
                admission_portal_name = ?, admission_portal_url = ?,
                fee_note = ?, fee_status = ?, hostel_available = ?, hostel_note = ?, hostel_status = ?,
                placement_note = ?, placement_status = ?, nirf_rank = ?,
                source_name = ?, source_url = ?, last_verified = ?, status = ?, updated_at = ?
            WHERE college_id = ?
            """,
            (
                payload.college_name.strip(), payload.college_type.strip(), payload.affiliation.strip(),
                payload.established_year.strip(), payload.official_website.strip(), payload.description.strip(),
                initials, payload.accent.strip() or "#F14666",
                payload.state.strip(), payload.district.strip(), payload.city_place.strip(), payload.address.strip(),
                payload.latitude, payload.longitude, payload.coord_precision.strip(),
                payload.admission_portal_name.strip(), payload.admission_portal_url.strip(),
                payload.fee_note.strip(), payload.fee_status.strip(),
                payload.hostel_available.strip(), payload.hostel_note.strip(), payload.hostel_status.strip(),
                payload.placement_note.strip(), payload.placement_status.strip(), payload.nirf_rank.strip(),
                payload.source_name.strip(), payload.source_url.strip(),
                payload.last_verified.strip() or datetime.now(timezone.utc).date().isoformat(),
                payload.status or "active", db.utc_now(), college_id,
            ),
        )
        db.log_admin_activity(conn, admin["sub"], "UPDATE_COLLEGE", "college", college_id, f"Updated details for {payload.college_name}")
        conn.commit()
        return {"updated": True, "college_id": college_id}
    finally:
        conn.close()


@app.delete("/api/admin/colleges/{college_id}")
def admin_delete_college(college_id: str, hard: bool = False, admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        exists = conn.execute("SELECT college_name FROM colleges WHERE college_id = ?", (college_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="College not found")
        if hard:
            for rel_tbl in ("college_live_intel", "college_source_urls", "live_refresh_logs", "source_verifications"):
                conn.execute(f"DELETE FROM {rel_tbl} WHERE college_id = ?", (college_id,))
            conn.execute("DELETE FROM colleges WHERE college_id = ?", (college_id,))
            db.log_admin_activity(conn, admin["sub"], "DELETE_COLLEGE", "college", college_id, f"Permanently deleted {exists['college_name']}")
        else:
            conn.execute("UPDATE colleges SET status = 'archived', updated_at = ? WHERE college_id = ?", (db.utc_now(), college_id))
            db.log_admin_activity(conn, admin["sub"], "ARCHIVE_COLLEGE", "college", college_id, f"Archived {exists['college_name']}")
        conn.commit()
        return {"deleted": hard, "archived": not hard, "college_id": college_id}
    finally:
        conn.close()


@app.post("/api/admin/colleges/{college_id}/logo")
async def admin_upload_logo(college_id: str, file: UploadFile = File(...), admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        exists = conn.execute("SELECT college_name FROM colleges WHERE college_id = ?", (college_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="College not found")
        content = await file.read()
        if len(content) > 2 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="Logo file exceeds 2 MB limit")

        ext = None
        if content.startswith(b"\x89PNG\r\n\x1a\n"):
            ext = "png"
        elif content.startswith(b"\xff\xd8\xff"):
            ext = "jpg"
        elif content.startswith(b"RIFF") and content[8:12] == b"WEBP":
            ext = "webp"
        if not ext:
            raise HTTPException(status_code=400, detail="Only valid JPG, PNG, or WebP images are allowed")

        LOGOS_DIR.mkdir(parents=True, exist_ok=True)
        fname = f"{college_id}_{int(time.time())}.{ext}"
        target = LOGOS_DIR / fname
        target.write_bytes(content)
        logo_url = f"/uploads/logos/{fname}"
        conn.execute("UPDATE colleges SET logo_url = ?, updated_at = ? WHERE college_id = ?", (logo_url, db.utc_now(), college_id))
        db.log_admin_activity(conn, admin["sub"], "UPLOAD_LOGO", "college", college_id, f"Uploaded {fname}")
        conn.commit()
        return {"uploaded": True, "logo_url": logo_url}
    finally:
        conn.close()


@app.delete("/api/admin/colleges/{college_id}/logo")
def admin_remove_logo(college_id: str, admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        conn.execute("UPDATE colleges SET logo_url = '', updated_at = ? WHERE college_id = ?", (db.utc_now(), college_id))
        db.log_admin_activity(conn, admin["sub"], "REMOVE_LOGO", "college", college_id, "Cleared custom logo")
        conn.commit()
        return {"removed": True}
    finally:
        conn.close()


@app.post("/api/admin/colleges/import-csv")
async def admin_import_csv(file: UploadFile = File(...), admin: dict = Depends(require_admin)) -> dict:
    raw = (await file.read()).decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(raw))
    if not reader.fieldnames or "college_id" not in reader.fieldnames or "college_name" not in reader.fieldnames:
        raise HTTPException(status_code=400, detail="CSV must contain college_id and college_name columns")

    conn = db.get_conn()
    added_colleges = 0
    added_courses = 0
    now = db.utc_now()
    try:
        for r in reader:
            cid = (r.get("college_id") or "").strip().upper()
            cname = (r.get("college_name") or "").strip()
            if not cid or not cname:
                continue
            exists = conn.execute("SELECT college_id FROM colleges WHERE college_id = ?", (cid,)).fetchone()
            if not exists:
                lat = float(r["latitude"]) if r.get("latitude") and re.match(r"^-?\d+(\.\d+)?$", r["latitude"].strip()) else None
                lng = float(r["longitude"]) if r.get("longitude") and re.match(r"^-?\d+(\.\d+)?$", r["longitude"].strip()) else None
                initials = "".join(w[0] for w in cname.split()[:2]).upper()
                conn.execute(
                    """
                    INSERT INTO colleges (
                        college_id, college_name, college_type, official_website, initials,
                        state, district, city_place, address, latitude, longitude,
                        hostel_available, source_url, last_verified, status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
                    """,
                    (
                        cid, cname, r.get("college_type", "Degree"), r.get("official_website", ""),
                        initials, r.get("state", ""), r.get("district", ""), r.get("city_place", ""),
                        r.get("address", ""), lat, lng,
                        r.get("hostel_available", "Contact the college for updated information"),
                        r.get("source_url", ""), datetime.now(timezone.utc).date().isoformat(), now, now,
                    ),
                )
                added_colleges += 1
            course_name = (r.get("course_name") or "").strip()
            if course_name:
                conn.execute(
                    """
                    INSERT INTO courses (
                        college_id, course_level, course_name, specialization,
                        admission_process, eligibility, tuition_fee, hostel_fee, mess_fee,
                        average_package, highest_package, placement_year,
                        verification_status, source_url, source_year
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        cid, r.get("course_level", "UG"), course_name, r.get("specialization", ""),
                        r.get("admission_process", ""), r.get("eligibility", ""),
                        r.get("tuition_fee") or r.get("tuition_fee_annual_inr_synthetic", ""),
                        r.get("hostel_fee") or r.get("hostel_fee_annual_inr_synthetic", ""),
                        r.get("mess_fee") or r.get("mess_fee_annual_inr_synthetic", ""),
                        r.get("average_package") or r.get("median_salary_lpa_synthetic", ""),
                        r.get("highest_package") or r.get("highest_salary_lpa_synthetic", ""),
                        r.get("placement_year", ""), r.get("verification_status", "Source Available"),
                        r.get("source_url", ""), r.get("source_year", "2026"),
                    ),
                )
                added_courses += 1
        db.log_admin_activity(conn, admin["sub"], "IMPORT_CSV", "dataset", file.filename or "csv", f"Added {added_colleges} colleges, {added_courses} courses")
        conn.commit()
        return {"imported": True, "added_colleges": added_colleges, "added_courses": added_courses}
    finally:
        conn.close()


# ---------- Course CRUD ----------
@app.get("/api/admin/courses")
def admin_list_courses(college_id: str = "", _admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        if college_id:
            rows = conn.execute(
                "SELECT co.*, c.college_name FROM courses co JOIN colleges c ON c.college_id = co.college_id WHERE co.college_id = ? ORDER BY co.id DESC",
                (college_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT co.*, c.college_name FROM courses co JOIN colleges c ON c.college_id = co.college_id ORDER BY co.college_id, co.id"
            ).fetchall()
        return {"courses": [db.row_to_dict(r) for r in rows]}
    finally:
        conn.close()


@app.post("/api/admin/courses")
def admin_create_course(payload: CoursePayload, admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        col = conn.execute("SELECT college_name FROM colleges WHERE college_id = ?", (payload.college_id,)).fetchone()
        if not col:
            raise HTTPException(status_code=404, detail="College not found")
        cur = conn.execute(
            """
            INSERT INTO courses (
                college_id, course_level, course_name, specialization, degree_programme, duration,
                admission_process, eligibility, entrance_exams, seat_intake,
                tuition_fee, hostel_fee, mess_fee, other_charges, academic_year, fee_source_url,
                placement_stats, average_package, highest_package, placement_year,
                internship_info, placement_source_url, verification_status, source_url, source_year
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.college_id, payload.course_level, payload.course_name, payload.specialization,
                payload.degree_programme or payload.course_level, payload.duration,
                payload.admission_process, payload.eligibility, payload.entrance_exams, payload.seat_intake,
                payload.tuition_fee, payload.hostel_fee, payload.mess_fee, payload.other_charges,
                payload.academic_year, payload.fee_source_url,
                payload.placement_stats, payload.average_package, payload.highest_package, payload.placement_year,
                payload.internship_info, payload.placement_source_url, payload.verification_status,
                payload.source_url, payload.source_year or payload.academic_year,
            ),
        )
        db.log_admin_activity(conn, admin["sub"], "CREATE_COURSE", "course", str(cur.lastrowid), f"Added {payload.course_name} ({payload.specialization}) to {payload.college_id}")
        conn.commit()
        return {"created": True, "id": cur.lastrowid}
    finally:
        conn.close()


@app.put("/api/admin/courses/{course_id}")
def admin_update_course(course_id: int, payload: CoursePayload, admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        exists = conn.execute("SELECT id FROM courses WHERE id = ?", (course_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="Course not found")
        conn.execute(
            """
            UPDATE courses SET
                college_id = ?, course_level = ?, course_name = ?, specialization = ?, degree_programme = ?, duration = ?,
                admission_process = ?, eligibility = ?, entrance_exams = ?, seat_intake = ?,
                tuition_fee = ?, hostel_fee = ?, mess_fee = ?, other_charges = ?, academic_year = ?, fee_source_url = ?,
                placement_stats = ?, average_package = ?, highest_package = ?, placement_year = ?,
                internship_info = ?, placement_source_url = ?, verification_status = ?, source_url = ?, source_year = ?
            WHERE id = ?
            """,
            (
                payload.college_id, payload.course_level, payload.course_name, payload.specialization,
                payload.degree_programme or payload.course_level, payload.duration,
                payload.admission_process, payload.eligibility, payload.entrance_exams, payload.seat_intake,
                payload.tuition_fee, payload.hostel_fee, payload.mess_fee, payload.other_charges,
                payload.academic_year, payload.fee_source_url,
                payload.placement_stats, payload.average_package, payload.highest_package, payload.placement_year,
                payload.internship_info, payload.placement_source_url, payload.verification_status,
                payload.source_url, payload.source_year or payload.academic_year, course_id,
            ),
        )
        db.log_admin_activity(conn, admin["sub"], "UPDATE_COURSE", "course", str(course_id), f"Updated {payload.course_name}")
        conn.commit()
        return {"updated": True, "id": course_id}
    finally:
        conn.close()


@app.delete("/api/admin/courses/{course_id}")
def admin_delete_course(course_id: int, admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        row = conn.execute("SELECT course_name, college_id FROM courses WHERE id = ?", (course_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Course not found")
        conn.execute("DELETE FROM courses WHERE id = ?", (course_id,))
        db.log_admin_activity(conn, admin["sub"], "DELETE_COURSE", "course", str(course_id), f"Removed {row['course_name']} from {row['college_id']}")
        conn.commit()
        return {"deleted": True, "id": course_id}
    finally:
        conn.close()


# ---------- Knowledge Base CRUD ----------
@app.get("/api/admin/knowledge")
def admin_list_knowledge(_admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        rows = [db.row_to_dict(r) for r in conn.execute("SELECT * FROM knowledge_base ORDER BY id DESC").fetchall()]
        return {"entries": rows}
    finally:
        conn.close()


@app.post("/api/admin/knowledge")
def admin_create_knowledge(payload: KnowledgePayload, admin: dict = Depends(require_admin)) -> dict:
    now = db.utc_now()
    conn = db.get_conn()
    try:
        cur = conn.execute(
            """
            INSERT INTO knowledge_base (
                question_pattern, intent, answer_en, answer_te, source_url,
                verification_status, created_by, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.question_pattern.strip(), payload.intent, payload.answer_en.strip(),
                payload.answer_te.strip(), payload.source_url.strip(),
                payload.verification_status, admin["sub"], now, now,
            ),
        )
        db.log_admin_activity(conn, admin["sub"], "CREATE_KNOWLEDGE", "knowledge_base", str(cur.lastrowid), payload.question_pattern)
        conn.commit()
        return {"created": True, "id": cur.lastrowid}
    finally:
        conn.close()


@app.put("/api/admin/knowledge/{kb_id}")
def admin_update_knowledge(kb_id: int, payload: KnowledgePayload, admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        exists = conn.execute("SELECT id FROM knowledge_base WHERE id = ?", (kb_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="Knowledge entry not found")
        conn.execute(
            """
            UPDATE knowledge_base SET
                question_pattern = ?, intent = ?, answer_en = ?, answer_te = ?,
                source_url = ?, verification_status = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                payload.question_pattern.strip(), payload.intent, payload.answer_en.strip(),
                payload.answer_te.strip(), payload.source_url.strip(),
                payload.verification_status, db.utc_now(), kb_id,
            ),
        )
        db.log_admin_activity(conn, admin["sub"], "UPDATE_KNOWLEDGE", "knowledge_base", str(kb_id), payload.question_pattern)
        conn.commit()
        return {"updated": True, "id": kb_id}
    finally:
        conn.close()


@app.delete("/api/admin/knowledge/{kb_id}")
def admin_delete_knowledge(kb_id: int, admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        conn.execute("DELETE FROM knowledge_base WHERE id = ?", (kb_id,))
        db.log_admin_activity(conn, admin["sub"], "DELETE_KNOWLEDGE", "knowledge_base", str(kb_id), "Deleted knowledge entry")
        conn.commit()
        return {"deleted": True}
    finally:
        conn.close()


# ---------- Conversations, Feedback Analytics, Students, Activity Logs ----------
@app.get("/api/admin/conversations")
def admin_conversations(
    search: str = "",
    intent: str = "",
    date_from: str = "",
    date_to: str = "",
    feedback: str = "",
    unanswered: str = "",
    _admin: dict = Depends(require_admin),
) -> dict:
    conn = db.get_conn()
    try:
        rows = [db.row_to_dict(r) for r in conn.execute("SELECT * FROM conversations ORDER BY created_at DESC LIMIT 500").fetchall()]
        q = norm_text(search)
        out = []
        for r in rows:
            if intent and r["intent"] != intent:
                continue
            if feedback and r.get("feedback_status") != feedback:
                continue
            if unanswered == "1" and not r.get("is_unanswered"):
                continue
            day = str(r.get("created_at", ""))[:10]
            if date_from and day < date_from:
                continue
            if date_to and day > date_to:
                continue
            if q and q not in norm_text(f"{r['student_email']} {r['question']} {r['response_text']} {r['intent']}"):
                continue
            out.append(r)
        return {"conversations": out, "total": len(out)}
    finally:
        conn.close()


@app.get("/api/admin/conversations/export")
def admin_export_conversations(_admin: dict = Depends(require_admin)) -> StreamingResponse:
    conn = db.get_conn()
    try:
        rows = [db.row_to_dict(r) for r in conn.execute("SELECT * FROM conversations ORDER BY created_at DESC").fetchall()]
    finally:
        conn.close()
    buf = io.StringIO()
    fields = ["id", "student_email", "question", "response_text", "intent", "confidence", "is_unanswered", "feedback_status", "created_at"]
    w = csv.DictWriter(buf, fieldnames=fields)
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in fields})
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=edunexa_conversations.csv"},
    )


@app.get("/api/admin/feedback-analytics")
def admin_feedback_analytics(_admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        fb_rows = [db.row_to_dict(r) for r in conn.execute("SELECT * FROM feedback ORDER BY created_at DESC").fetchall()]
        pos = sum(1 for r in fb_rows if r["status"] == "up")
        neg = sum(1 for r in fb_rows if r["status"] == "down")
        total = len(fb_rows)
        helpful_pct = round((pos / total) * 100, 1) if total else 0.0

        neg_items = [r for r in fb_rows if r["status"] == "down"]
        intent_neg = Counter(r["intent"] for r in neg_items)
        misunderstood = [{"intent": k, "negative_count": v} for k, v in intent_neg.most_common(10)]

        low_conf = [
            db.row_to_dict(r)
            for r in conn.execute("SELECT * FROM conversations WHERE is_unanswered = 1 OR confidence < 0.45 ORDER BY created_at DESC LIMIT 40").fetchall()
        ]
        return {
            "positive": pos,
            "negative": neg,
            "total": total,
            "helpful_percentage": helpful_pct,
            "negatively_rated_questions": neg_items[:40],
            "misunderstood_intents": misunderstood,
            "questions_needing_improvement": low_conf,
            "recent_feedback": fb_rows[:50],
        }
    finally:
        conn.close()


@app.get("/api/admin/students")
def admin_list_students(search: str = "", status: str = "", _admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        # NEVER select password_hash or password_salt
        rows = conn.execute(
            "SELECT email, full_name, status, registered_at, last_login_at FROM students ORDER BY registered_at DESC"
        ).fetchall()
        conv_counts = {
            r["student_email"]: r["cnt"]
            for r in conn.execute("SELECT student_email, COUNT(*) as cnt FROM conversations GROUP BY student_email").fetchall()
        }
        q = norm_text(search)
        out = []
        for r in rows:
            item = db.row_to_dict(r)
            item["conversation_count"] = conv_counts.get(item["email"], 0)
            if status and item["status"] != status:
                continue
            if q and q not in norm_text(f"{item['email']} {item['full_name']}"):
                continue
            out.append(item)
        return {"students": out, "total": len(out)}
    finally:
        conn.close()


@app.patch("/api/admin/students/{email}/status")
def admin_update_student_status(email: str, payload: StudentStatusPayload, admin: dict = Depends(require_admin)) -> dict:
    target = email.strip().lower()
    conn = db.get_conn()
    try:
        row = conn.execute("SELECT email FROM students WHERE email = ?", (target,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Student account not found")
        conn.execute("UPDATE students SET status = ? WHERE email = ?", (payload.status, target))
        db.log_admin_activity(conn, admin["sub"], "UPDATE_STUDENT_STATUS", "student", target, f"Set status to {payload.status}")
        conn.commit()
        return {"updated": True, "email": target, "status": payload.status}
    finally:
        conn.close()


@app.get("/api/admin/logs")
def admin_activity_logs(_admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        rows = [db.row_to_dict(r) for r in conn.execute("SELECT * FROM admin_activity_logs ORDER BY id DESC LIMIT 200").fetchall()]
        return {"logs": rows}
    finally:
        conn.close()


# ---------- Existing ML Analytics & Dataset Endpoints (Preserved + DB Connected) ----------
@app.get("/api/admin/analytics")
def admin_analytics(_admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        logs = [db.row_to_dict(r) for r in conn.execute("SELECT * FROM conversations ORDER BY created_at DESC").fetchall()]
        fb_rows = [db.row_to_dict(r) for r in conn.execute("SELECT * FROM feedback ORDER BY created_at DESC").fetchall()]
    finally:
        conn.close()

    intent_counts = Counter(item.get("intent", "unknown") for item in logs)
    pos_count = sum(1 for f in fb_rows if f.get("status") == "up")
    neg_count = sum(1 for f in fb_rows if f.get("status") == "down")
    unanswered = [item for item in logs if item.get("is_unanswered")]

    return {
        "total_questions": len(logs),
        "top_intents": [{"intent": k, "count": v} for k, v in intent_counts.most_common(12)],
        "feedback_summary": {"positive": pos_count, "negative": neg_count, "total": len(fb_rows)},
        "unanswered_questions": unanswered[:30],
        "recent_feedback": fb_rows[:30],
        "model_info": {
            "model_version": STATE.report.get("model_version"),
            "status": STATE.report.get("status", "Trained & Ready"),
            "trained_at": STATE.report.get("trained_at"),
            "dataset": STATE.report.get("dataset"),
            "split": STATE.report.get("split"),
            "held_out_metrics": STATE.report.get("held_out_metrics"),
            "cv_5fold": STATE.report.get("cross_validation_5fold_macro_f1"),
            "champion_algorithm": STATE.report.get("champion_algorithm"),
            "confidence_thresholds": STATE.report.get("confidence_thresholds"),
            "baseline_comparison": STATE.report.get("baseline_comparison"),
            "chart_urls": STATE.report.get("chart_urls", []),
            "transformer_evaluation": STATE.report.get("transformer_evaluation"),
        },
    }


@app.get("/api/admin/dataset")
def admin_get_dataset(_admin: dict = Depends(require_admin)) -> dict:
    raw = load_json_file(INTENT_DATASET_PATH, {"intents": []})
    return {
        "dataset_name": raw.get("dataset_name"),
        "version": raw.get("version"),
        "kaggle_file_present": (DATA_DIR / "kaggle_intents.json").exists(),
        "intents": [
            {
                "intent": b["intent"],
                "description": b.get("description", ""),
                "pattern_count": len(b.get("patterns", [])),
                "sample_patterns": b.get("patterns", [])[:8],
            }
            for b in raw.get("intents", [])
        ],
    }


@app.post("/api/admin/dataset/add")
def admin_add_dataset_sample(req: AddDatasetSampleRequest, admin: dict = Depends(require_admin)) -> dict:
    raw = load_json_file(INTENT_DATASET_PATH, {"intents": []})
    for block in raw.get("intents", []):
        if block.get("intent") == req.intent:
            patterns = block.setdefault("patterns", [])
            if req.pattern.strip() not in patterns:
                patterns.append(req.pattern.strip())
                save_json_file(INTENT_DATASET_PATH, raw)
                conn = db.get_conn()
                try:
                    db.log_admin_activity(conn, admin["sub"], "ADD_INTENT_PATTERN", "intent", req.intent, req.pattern.strip())
                finally:
                    conn.close()
            return {"added": True, "intent": req.intent, "pattern_count": len(patterns)}
    raise HTTPException(status_code=404, detail=f"Intent '{req.intent}' not found")


@app.post("/api/admin/model/retrain")
def admin_retrain_model(admin: dict = Depends(require_admin)) -> dict:
    report = train_and_evaluate()
    STATE.reload()
    conn = db.get_conn()
    try:
        db.log_admin_activity(
            conn,
            admin["sub"],
            "RETRAIN_MODEL",
            "ml_model",
            report.get("model_version", ""),
            f"Held-out accuracy {report.get('held_out_metrics', {}).get('accuracy')}",
        )
    finally:
        conn.close()
    return {
        "retrained": True,
        "model_version": report.get("model_version"),
        "held_out_metrics": report.get("held_out_metrics"),
        "dataset": report.get("dataset"),
    }


# ---------- Admin Live All-College Intelligence, Schedules, Conflicts & ML Governance ----------
class LiveIntelUpdatePayload(BaseModel):
    verification_status: Optional[str] = None
    summary_text: Optional[str] = None
    academic_year: Optional[str] = None
    fee_value: Optional[str] = None
    source_url: Optional[str] = None
    action: Optional[str] = None  # approve | reject | mark_historical


class SourceUrlCreatePayload(BaseModel):
    source_type: str = Field(default="official_page", max_length=60)
    category: str = Field(default="general", max_length=60)
    url: str = Field(..., min_length=8, max_length=500)
    label: str = ""
    priority: int = Field(default=1, ge=1, le=6)


class ScheduleUpdatePayload(BaseModel):
    frequency: str = Field(..., pattern="^(daily|weekly|monthly)$")
    enabled: int = Field(default=1, ge=0, le=1)


class TrainingCandidateCreatePayload(BaseModel):
    query_text: str = Field(..., min_length=2, max_length=600)
    suggested_intent: str = Field(..., min_length=2, max_length=120)
    source: str = Field(default="admin", max_length=60)


class TrainingCandidatePatchPayload(BaseModel):
    approval_status: str = Field(..., pattern="^(pending_review|approved|rejected)$")
    suggested_intent: Optional[str] = None


def _run_college_research_and_log(college_id: str, admin_email: str) -> dict:
    cid = college_id.strip().upper()
    conn = db.get_conn()
    try:
        exists = conn.execute("SELECT college_id FROM colleges WHERE college_id = ?", (cid,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail=f"College '{cid}' not found")
    finally:
        conn.close()
    res = live_engine.research_single_college(cid)
    conn = db.get_conn()
    try:
        db.log_admin_activity(
            conn,
            admin_email,
            "LIVE_RESEARCH_COLLEGE",
            "college",
            cid,
            f"Updated {res.get('records_updated', 0)} records, succeeded {res.get('sources_succeeded', 0)}/{res.get('sources_checked', 0)} sources",
        )
    finally:
        conn.close()
    return res


@app.post("/api/admin/research-college/{college_id}")
def admin_research_college(college_id: str, request: Request, admin: dict = Depends(require_admin)) -> dict:
    client_ip = request.client.host if request.client else "local"
    check_rate_limit(f"research_one:{client_ip}", max_calls=25, window_seconds=60)
    return _run_college_research_and_log(college_id, admin["sub"])


@app.post("/api/admin/refresh-college/{college_id}")
def admin_refresh_college(college_id: str, request: Request, admin: dict = Depends(require_admin)) -> dict:
    client_ip = request.client.host if request.client else "local"
    check_rate_limit(f"research_one:{client_ip}", max_calls=25, window_seconds=60)
    return _run_college_research_and_log(college_id, admin["sub"])


@app.post("/api/admin/research-all-colleges")
def admin_research_all_colleges(request: Request, admin: dict = Depends(require_admin)) -> dict:
    client_ip = request.client.host if request.client else "local"
    check_rate_limit(f"research_all:{client_ip}", max_calls=4, window_seconds=60)
    res = live_engine.research_all_colleges(max_workers=5)
    conn = db.get_conn()
    try:
        db.log_admin_activity(
            conn,
            admin["sub"],
            "LIVE_RESEARCH_ALL",
            "colleges",
            "ALL",
            f"Researched {res.get('colleges_researched', 0)} colleges, updated {res.get('total_records_updated', 0)} records",
        )
    finally:
        conn.close()
    return res


@app.post("/api/admin/refresh-all-colleges")
def admin_refresh_all_colleges(request: Request, admin: dict = Depends(require_admin)) -> dict:
    return admin_research_all_colleges(request, admin)


@app.get("/api/admin/data-refresh-status")
def admin_data_refresh_status(_admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        colleges = [db.row_to_dict(r) for r in conn.execute("SELECT * FROM colleges WHERE status = 'active' ORDER BY college_name ASC").fetchall()]
        intel_rows = [_hydrate_live_intel_row(db.row_to_dict(r)) for r in conn.execute("SELECT * FROM college_live_intel ORDER BY college_id, category, id ASC").fetchall()]
        schedules = [db.row_to_dict(r) for r in conn.execute("SELECT * FROM live_refresh_schedules ORDER BY category ASC").fetchall()]
        recent_logs = [_hydrate_refresh_log_row(db.row_to_dict(r)) for r in conn.execute("SELECT * FROM live_refresh_logs ORDER BY id DESC LIMIT 100").fetchall()]
        source_counts = {
            r["college_id"]: r["cnt"]
            for r in conn.execute("SELECT college_id, COUNT(*) as cnt FROM college_source_urls GROUP BY college_id").fetchall()
        }

        by_col: Dict[str, Dict[str, dict]] = {}
        for r in intel_rows:
            cid = r["college_id"]
            cat = r["category"]
            prev = by_col.setdefault(cid, {}).get(cat)
            rank = {"Officially Verified": 1, "Officially Published": 2, "Secondary Source": 3, "Historical": 4, "Needs Review": 5, "Not Found": 6}
            if not prev or rank.get(r["verification_status"], 9) < rank.get(prev["verification_status"], 9):
                by_col[cid][cat] = r

        matrix = []
        now_dt = datetime.now(timezone.utc)
        stale_cutoff = (now_dt - timedelta(days=30)).isoformat()
        researched_colleges = 0
        for col in colleges:
            cid = col["college_id"]
            cats = by_col.get(cid, {})
            if cats:
                researched_colleges += 1
            last_upd = max([str(v.get("last_checked") or "") for v in cats.values()] + [str(col.get("last_checked") or "")])
            matrix.append({
                "college_id": cid,
                "college_name": col["college_name"],
                "college_type": col["college_type"],
                "official_website": col["official_website"],
                "sources_count": source_counts.get(cid, 0),
                "fees": cats.get("fees"),
                "hostel": cats.get("hostel"),
                "admissions": cats.get("admissions"),
                "internships": cats.get("internships"),
                "placements": cats.get("placements"),
                "scholarships": cats.get("scholarships"),
                "notifications": cats.get("notifications"),
                "last_updated": last_upd,
            })

        kpis = {
            "total_colleges": len(colleges),
            "researched_colleges": researched_colleges,
            "total_intel_records": len(intel_rows),
            "fees_records": sum(1 for r in intel_rows if r["category"] == "fees" and r["verification_status"] != "Not Found"),
            "hostel_records": sum(1 for r in intel_rows if r["category"] == "hostel" and r["verification_status"] != "Not Found"),
            "internship_records": sum(1 for r in intel_rows if r["category"] == "internships" and r["verification_status"] != "Not Found"),
            "placement_records": sum(1 for r in intel_rows if r["category"] == "placements" and r["verification_status"] != "Not Found"),
            "historical_records": sum(1 for r in intel_rows if r["verification_status"] == "Historical"),
            "needs_review": sum(1 for r in intel_rows if r["verification_status"] == "Needs Review" or r["conflict_flag"] == 1),
            "missing_data": sum(1 for r in intel_rows if r["verification_status"] == "Not Found"),
            "stale_records": sum(1 for r in intel_rows if r.get("last_checked") and str(r["last_checked"]) < stale_cutoff),
            "failed_source_checks": sum(1 for l in recent_logs if l["status"] == "failed"),
        }
        return {
            "kpis": kpis,
            "matrix": matrix,
            "intel_records": intel_rows,
            "schedules": schedules,
            "recent_logs": recent_logs[:30],
        }
    finally:
        conn.close()


@app.get("/api/admin/data-refresh-logs")
def admin_data_refresh_logs(college_id: str = "", status: str = "", limit: int = 120, _admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        rows = [_hydrate_refresh_log_row(db.row_to_dict(r)) for r in conn.execute("SELECT * FROM live_refresh_logs ORDER BY id DESC LIMIT ?", (min(max(limit, 1), 500),)).fetchall()]
        if college_id:
            rows = [r for r in rows if r["college_id"] == college_id.strip().upper()]
        if status:
            rows = [r for r in rows if r["status"] == status]
        return {"logs": rows, "total": len(rows)}
    finally:
        conn.close()


@app.get("/api/admin/data-conflicts")
def admin_data_conflicts(_admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        rows = [
            _hydrate_live_intel_row(db.row_to_dict(r))
            for r in conn.execute(
                "SELECT * FROM college_live_intel WHERE conflict_flag = 1 OR verification_status = 'Needs Review' ORDER BY id DESC"
            ).fetchall()
        ]
        return {"conflicts": rows, "total": len(rows)}
    finally:
        conn.close()


@app.patch("/api/admin/live-intel/{record_id}")
def admin_update_live_intel(record_id: int, payload: LiveIntelUpdatePayload, admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    now = db.utc_now()
    try:
        row = conn.execute("SELECT * FROM college_live_intel WHERE id = ?", (record_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Live intelligence record not found")
        cur = _hydrate_live_intel_row(db.row_to_dict(row))
        new_status = cur["verification_status"]
        new_val = payload.summary_text if payload.summary_text is not None else cur.get("extracted_value", "")
        new_year = payload.academic_year if payload.academic_year is not None else cur.get("academic_year", "")
        new_src = payload.source_url if payload.source_url is not None else cur.get("source_url", "")
        struct_obj = dict(cur.get("extracted_json_parsed") or {})
        if payload.fee_value is not None:
            struct_obj["annual_fee"] = payload.fee_value
        conflict_flag = cur.get("conflict_flag", 0)
        conflict_details = cur.get("conflict_details", "")
        prev_val_raw = cur.get("previous_value") or ""

        if payload.action == "approve":
            new_status = payload.verification_status if (payload.verification_status in ALLOWED_INTEL_STATUSES) else "Officially Verified"
            conflict_flag = 0
            conflict_details = ""
        elif payload.action == "mark_historical":
            new_status = "Historical"
            conflict_flag = 0
        elif payload.action == "reject":
            restored = False
            if prev_val_raw:
                try:
                    prev_obj = json.loads(prev_val_raw)
                    new_val = prev_obj.get("extracted_value") or prev_obj.get("summary_text") or new_val
                    new_year = prev_obj.get("academic_year") or new_year
                    new_src = prev_obj.get("source_url") or new_src
                    new_status = prev_obj.get("verification_status") or "Historical"
                    restored = True
                except Exception:
                    new_val = prev_val_raw
                    new_year = cur.get("previous_academic_year") or new_year
                    new_src = cur.get("previous_source_url") or new_src
                    new_status = "Historical"
                    restored = True
            if not restored:
                new_status = "Not Found"
                new_val = "Rejected by administrator review; awaiting verified official source."
            conflict_flag = 0
            conflict_details = "Admin rejected conflict and restored previous version" if restored else "Rejected by admin"
        elif payload.verification_status:
            if payload.verification_status not in ALLOWED_INTEL_STATUSES:
                raise HTTPException(status_code=400, detail=f"Invalid verification status. Must be one of {sorted(ALLOWED_INTEL_STATUSES)}")
            new_status = payload.verification_status
            if new_status != "Needs Review":
                conflict_flag = 0

        save_prev = (cur.get("extracted_value") or "") if (new_val != cur.get("extracted_value", "") and payload.action != "reject") else prev_val_raw
        save_prev_ay = (cur.get("academic_year") or "") if (new_val != cur.get("extracted_value", "") and payload.action != "reject") else (cur.get("previous_academic_year") or "")
        save_prev_src = (cur.get("source_url") or "") if (new_val != cur.get("extracted_value", "") and payload.action != "reject") else (cur.get("previous_source_url") or "")

        conn.execute(
            """
            UPDATE college_live_intel SET
                verification_status = ?, extracted_value = ?, structured_json = ?,
                academic_year = ?, source_url = ?, conflict_flag = ?, conflict_details = ?,
                previous_value = ?, previous_academic_year = ?, previous_source_url = ?,
                reviewed_by = ?, last_checked = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                new_status, new_val, json.dumps(struct_obj, ensure_ascii=False),
                new_year, new_src, conflict_flag, conflict_details,
                save_prev, save_prev_ay, save_prev_src,
                admin["sub"], now, now, record_id,
            ),
        )
        db.log_admin_activity(conn, admin["sub"], "UPDATE_LIVE_INTEL", "live_intel", str(record_id), f"{cur['college_id']} {cur['category']} -> {new_status}")
        conn.commit()
        return {"updated": True, "id": record_id, "verification_status": new_status, "conflict_flag": conflict_flag}
    finally:
        conn.close()


@app.post("/api/admin/college-sources/{college_id}")
def admin_add_college_source(college_id: str, payload: SourceUrlCreatePayload, admin: dict = Depends(require_admin)) -> dict:
    cid = college_id.strip().upper()
    url = payload.url.strip()
    if not re.match(r"^https?://", url, re.I):
        raise HTTPException(status_code=400, detail="Source URL must begin with http:// or https://")
    conn = db.get_conn()
    now = db.utc_now()
    try:
        exists = conn.execute("SELECT college_id FROM colleges WHERE college_id = ?", (cid,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="College not found")
        conn.execute(
            """
            INSERT INTO college_source_urls (college_id, category, source_title, source_url, source_type, is_manual, discovered_at)
            VALUES (?, ?, ?, ?, ?, 1, ?)
            ON CONFLICT(college_id, source_url) DO UPDATE SET
                source_type = excluded.source_type, category = excluded.category,
                source_title = excluded.source_title, is_manual = 1
            """,
            (cid, payload.category, payload.label or payload.source_type or "Admin Source", url, payload.source_type, now),
        )
        db.log_admin_activity(conn, admin["sub"], "ADD_SOURCE_URL", "college_source", cid, url)
        conn.commit()
        return {"saved": True, "college_id": cid, "url": url}
    finally:
        conn.close()


@app.patch("/api/admin/refresh-schedules/{category}")
def admin_update_refresh_schedule(category: str, payload: ScheduleUpdatePayload, admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    now = db.utc_now()
    try:
        row = conn.execute("SELECT category FROM live_refresh_schedules WHERE category = ?", (category,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Schedule category '{category}' not found")
        conn.execute(
            "UPDATE live_refresh_schedules SET frequency = ?, enabled = ?, updated_at = ? WHERE category = ?",
            (payload.frequency, payload.enabled, now, category),
        )
        db.log_admin_activity(conn, admin["sub"], "UPDATE_REFRESH_SCHEDULE", "schedule", category, f"{payload.frequency} (enabled={payload.enabled})")
        conn.commit()
        return {"updated": True, "category": category, "frequency": payload.frequency, "enabled": payload.enabled}
    finally:
        conn.close()


@app.get("/api/admin/export-college-intel")
def admin_export_college_intel(_admin: dict = Depends(require_admin)) -> StreamingResponse:
    conn = db.get_conn()
    try:
        rows = [_hydrate_live_intel_row(db.row_to_dict(r)) for r in conn.execute("SELECT * FROM college_live_intel ORDER BY college_id, category, id ASC").fetchall()]
    finally:
        conn.close()
    buf = io.StringIO()
    fields = [
        "id", "college_id", "category", "course_key", "academic_year", "fee_value",
        "summary_text", "source_url", "source_name", "source_tier", "publication_date",
        "last_checked", "verification_status", "conflict_flag", "reviewed_by",
    ]
    w = csv.DictWriter(buf, fieldnames=fields)
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in fields})
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=edunexa_live_college_intel.csv"},
    )


@app.get("/api/admin/training-candidates")
def admin_list_training_candidates(_admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        rows = [db.row_to_dict(r) for r in conn.execute("SELECT * FROM training_candidates ORDER BY id DESC LIMIT 200").fetchall()]
        return {"candidates": rows, "total": len(rows)}
    finally:
        conn.close()


@app.post("/api/admin/training-candidates")
def admin_add_training_candidate(payload: TrainingCandidateCreatePayload, admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    now = db.utc_now()
    try:
        cur = conn.execute(
            "INSERT INTO training_candidates (query_text, suggested_intent, source, approval_status, created_at) VALUES (?, ?, ?, 'pending_review', ?)",
            (payload.query_text.strip(), payload.suggested_intent.strip(), payload.source, now),
        )
        cid = cur.lastrowid
        db.log_admin_activity(conn, admin["sub"], "QUEUE_TRAINING_CANDIDATE", "ml_candidate", str(cid), f"{payload.suggested_intent}: {payload.query_text[:80]}")
        conn.commit()
        return {"created": True, "id": cid, "approval_status": "pending_review"}
    finally:
        conn.close()


@app.patch("/api/admin/training-candidates/{candidate_id}")
def admin_review_training_candidate(candidate_id: int, payload: TrainingCandidatePatchPayload, admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    now = db.utc_now()
    try:
        row = conn.execute("SELECT * FROM training_candidates WHERE id = ?", (candidate_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Training candidate not found")
        new_intent = payload.suggested_intent.strip() if payload.suggested_intent else row["suggested_intent"]
        conn.execute(
            "UPDATE training_candidates SET approval_status = ?, suggested_intent = ?, reviewed_at = ? WHERE id = ?",
            (payload.approval_status, new_intent, now, candidate_id),
        )
        db.log_admin_activity(conn, admin["sub"], "REVIEW_TRAINING_CANDIDATE", "ml_candidate", str(candidate_id), f"{new_intent} -> {payload.approval_status}")
        conn.commit()
        return {"updated": True, "id": candidate_id, "approval_status": payload.approval_status, "suggested_intent": new_intent}
    finally:
        conn.close()


@app.get("/api/admin/model/versions")
def admin_list_model_versions(_admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        rows = [db.row_to_dict(r) for r in conn.execute("SELECT * FROM model_versions ORDER BY trained_at DESC").fetchall()]
        return {"versions": rows, "active_version": STATE.bundle.get("model_version") if STATE.bundle else None}
    finally:
        conn.close()


@app.post("/api/admin/model/rollback/{version_id}")
def admin_rollback_model(version_id: str, admin: dict = Depends(require_admin)) -> dict:
    import shutil
    ver_dir = ARTIFACTS_DIR / "versions" / version_id
    if not ver_dir.exists() or not (ver_dir / "intent_model.joblib").exists():
        raise HTTPException(status_code=404, detail=f"Model snapshot '{version_id}' not found on disk")
    for fname in ("intent_model.joblib", "intent_labels.json", "evaluation_report.json"):
        src = ver_dir / fname
        if src.exists():
            shutil.copy2(src, ARTIFACTS_DIR / fname)
    STATE.reload()
    conn = db.get_conn()
    try:
        conn.execute("UPDATE model_versions SET is_active = 0")
        conn.execute("UPDATE model_versions SET is_active = 1 WHERE version_id = ?", (version_id,))
        db.log_admin_activity(conn, admin["sub"], "ROLLBACK_MODEL", "ml_model", version_id, f"Rolled back active model to {version_id}")
        conn.commit()
    finally:
        conn.close()
    return {
        "rolled_back": True,
        "active_version": version_id,
        "held_out_metrics": STATE.report.get("held_out_metrics"),
    }


# ---------- Admin Dataset Management & Historical Validation ----------
class HistoricalStatusPayload(BaseModel):
    approval_status: str = Field(..., pattern="^(approved|rejected|pending_review)$")


class KaggleDownloadPayload(BaseModel):
    slug: str = Field(..., min_length=3, max_length=200)


@app.get("/api/admin/datasets")
def admin_list_datasets(_admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        sources = [db.row_to_dict(r) for r in conn.execute("SELECT * FROM dataset_sources ORDER BY usability_rating DESC, name ASC").fetchall()]
        datasets = [db.row_to_dict(r) for r in conn.execute("SELECT * FROM educational_datasets ORDER BY id DESC").fetchall()]
        logs = [db.row_to_dict(r) for r in conn.execute("SELECT * FROM dataset_import_logs ORDER BY id DESC LIMIT 100").fetchall()]
        hist_counts = {
            r["approval_status"]: r["cnt"]
            for r in conn.execute("SELECT approval_status, COUNT(*) as cnt FROM historical_college_records GROUP BY approval_status").fetchall()
        }
        return {
            "sources": sources,
            "datasets": datasets,
            "logs": logs,
            "historical_summary": hist_counts,
            "kaggle_credentials_configured": has_kaggle_credentials(),
        }
    finally:
        conn.close()


@app.post("/api/admin/datasets/research")
def admin_refresh_kaggle_research(admin: dict = Depends(require_admin)) -> dict:
    res = research_kaggle_catalog()
    cat = load_json_file(DATA_DIR / "kaggle_sources.json", {"datasets": []})
    conn = db.get_conn()
    now = db.utc_now()
    try:
        for d in cat.get("datasets", []):
            conn.execute(
                """
                INSERT INTO dataset_sources (
                    id, name, slug, url, source_tier, license, last_updated, usability_rating,
                    total_bytes, ap_relevance, quality_evaluation, download_status, records_imported, created_at
                ) VALUES (?, ?, ?, ?, 'kaggle_supporting', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    last_updated = excluded.last_updated,
                    license = excluded.license,
                    usability_rating = excluded.usability_rating,
                    total_bytes = excluded.total_bytes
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
        conn.execute(
            "INSERT INTO dataset_import_logs (dataset_id, admin_email, action, details, created_at) VALUES (NULL, ?, 'KAGGLE_RESEARCH', ?, ?)",
            (admin["sub"], f"Catalog refresh: {res.get('count', 0)} datasets evaluated (live={res.get('live_queried')})", now),
        )
        db.log_admin_activity(conn, admin["sub"], "KAGGLE_RESEARCH", "datasets", "kaggle", f"Evaluated {res.get('count', 0)} Kaggle sources")
        conn.commit()
    finally:
        conn.close()
    return res


@app.post("/api/admin/datasets/download")
def admin_download_kaggle_dataset(payload: KaggleDownloadPayload, admin: dict = Depends(require_admin)) -> dict:
    res = download_dataset_slug(payload.slug.strip())
    conn = db.get_conn()
    try:
        status = "downloaded" if res.get("downloaded") else "requires_kaggle_credentials"
        conn.execute("UPDATE dataset_sources SET download_status = ? WHERE slug = ?", (status, payload.slug.strip()))
        conn.execute(
            "INSERT INTO dataset_import_logs (dataset_id, admin_email, action, details, created_at) VALUES (NULL, ?, 'KAGGLE_DOWNLOAD', ?, ?)",
            (admin["sub"], f"{payload.slug}: {res.get('reason') or 'Downloaded successfully'}", db.utc_now()),
        )
        conn.commit()
    finally:
        conn.close()
    return res


@app.post("/api/admin/datasets/preview")
async def admin_preview_dataset(
    file: UploadFile = File(...),
    source_name: str = Query(default="Uploaded Dataset"),
    source_url: str = Query(default=""),
    academic_year: str = Query(default="2024-25"),
    _admin: dict = Depends(require_admin),
) -> dict:
    raw = (await file.read()).decode("utf-8-sig", errors="replace")
    try:
        return preview_dataset_file(
            raw,
            file.filename or "dataset.csv",
            academic_year=academic_year.strip() or "2024-25",
            source_name=source_name.strip() or "Uploaded Dataset",
            source_url=source_url.strip(),
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid CSV/JSON dataset: {exc}")


@app.post("/api/admin/datasets/import")
async def admin_import_dataset_file(
    file: UploadFile = File(...),
    dataset_name: str = Query(default=""),
    source_name: str = Query(default="Uploaded Dataset"),
    source_url: str = Query(default=""),
    source_tier: str = Query(default="kaggle_supporting"),
    academic_year: str = Query(default="2024-25"),
    auto_approve: bool = Query(default=False),
    admin: dict = Depends(require_admin),
) -> dict:
    raw = (await file.read()).decode("utf-8-sig", errors="replace")
    try:
        res = merge_dataset_to_db(
            raw,
            file.filename or "dataset.csv",
            dataset_name=dataset_name.strip() or (file.filename or "Dataset"),
            source_name=source_name.strip() or "Uploaded Dataset",
            source_url=source_url.strip(),
            source_tier=source_tier.strip() or "kaggle_supporting",
            academic_year=academic_year.strip() or "2024-25",
            imported_by=admin["sub"],
            auto_approve=auto_approve,
        )
        conn = db.get_conn()
        try:
            db.log_admin_activity(
                conn,
                admin["sub"],
                "IMPORT_DATASET",
                "dataset",
                str(res.get("dataset_id", "")),
                f"Imported {res.get('imported_rows', 0)} records ({res.get('duplicate_rows_skipped', 0)} duplicates skipped)",
            )
        finally:
            conn.close()
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Dataset import failed: {exc}")


@app.get("/api/admin/historical-records")
def admin_list_historical_records(
    approval_status: str = "",
    category: str = "",
    search: str = "",
    dataset_id: str = "",
    _admin: dict = Depends(require_admin),
) -> dict:
    conn = db.get_conn()
    try:
        rows = [
            db.row_to_dict(r)
            for r in conn.execute("SELECT * FROM historical_college_records ORDER BY id DESC LIMIT 400").fetchall()
        ]
        q = norm_text(search)
        out = []
        for r in rows:
            if approval_status and r.get("approval_status") != approval_status:
                continue
            if category and r.get("category") != category:
                continue
            if dataset_id and str(r.get("dataset_id") or "") != dataset_id:
                continue
            if q and q not in norm_text(f"{r['college_name']} {r['academic_year']} {r['record_summary']} {r['source_name']}"):
                continue
            out.append(r)
        return {"records": out, "total": len(out)}
    finally:
        conn.close()


@app.patch("/api/admin/historical-records/{record_id}/status")
def admin_update_historical_status(
    record_id: int,
    payload: HistoricalStatusPayload,
    admin: dict = Depends(require_admin),
) -> dict:
    conn = db.get_conn()
    try:
        row = conn.execute("SELECT * FROM historical_college_records WHERE id = ?", (record_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Historical record not found")
        conn.execute(
            "UPDATE historical_college_records SET approval_status = ? WHERE id = ?",
            (payload.approval_status, record_id),
        )
        # Keep dataset-linked detail tables aligned with review decision
        if row["dataset_id"] is not None:
            for tbl in ("historical_fees", "historical_placements", "admission_records"):
                conn.execute(
                    f"UPDATE {tbl} SET approval_status = ? WHERE dataset_id = ? AND college_name = ? AND academic_year = ?",
                    (payload.approval_status, row["dataset_id"], row["college_name"], row["academic_year"]),
                )
            approved_cnt = conn.execute(
                "SELECT COUNT(*) FROM historical_college_records WHERE dataset_id = ? AND approval_status = 'approved'",
                (row["dataset_id"],),
            ).fetchone()[0]
            conn.execute("UPDATE educational_datasets SET approved_rows = ? WHERE id = ?", (approved_cnt, row["dataset_id"]))
        db.log_admin_activity(conn, admin["sub"], "REVIEW_HISTORICAL_RECORD", "historical", str(record_id), f"{row['college_name']} ({row['academic_year']}) -> {payload.approval_status}")
        conn.commit()
        return {"updated": True, "id": record_id, "approval_status": payload.approval_status}
    finally:
        conn.close()


@app.delete("/api/admin/historical-records/{record_id}")
def admin_delete_historical_record(record_id: int, admin: dict = Depends(require_admin)) -> dict:
    conn = db.get_conn()
    try:
        row = conn.execute("SELECT * FROM historical_college_records WHERE id = ?", (record_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Historical record not found")
        conn.execute("DELETE FROM historical_college_records WHERE id = ?", (record_id,))
        if row["dataset_id"] is not None:
            for tbl in ("historical_fees", "historical_placements", "admission_records"):
                conn.execute(
                    f"DELETE FROM {tbl} WHERE dataset_id = ? AND college_name = ? AND academic_year = ?",
                    (row["dataset_id"], row["college_name"], row["academic_year"]),
                )
        conn.execute(
            "INSERT INTO dataset_import_logs (dataset_id, admin_email, action, details, created_at) VALUES (?, ?, 'DELETE_RECORD', ?, ?)",
            (row["dataset_id"], admin["sub"], f"Deleted {row['college_name']} ({row['academic_year']} · {row['category']})", db.utc_now()),
        )
        db.log_admin_activity(conn, admin["sub"], "DELETE_HISTORICAL_RECORD", "historical", str(record_id), f"Removed {row['college_name']}")
        conn.commit()
        return {"deleted": True, "id": record_id}
    finally:
        conn.close()


class SafeStaticFiles(StaticFiles):
    """StaticFiles subclass that turns invalid Windows filename paths (WinError 123) into clean 404s."""

    def lookup_path(self, path: str) -> tuple[str, Optional[os.stat_result]]:
        try:
            return super().lookup_path(path)
        except (OSError, ValueError):
            return "", None


def _resolve_frontend_file(filename: str) -> Path:
    base_dir = Path(__file__).resolve().parent
    target = (base_dir / filename).resolve()
    if target.parent != base_dir or not target.is_file():
        raise HTTPException(status_code=404, detail=f"Frontend asset '{filename}' not found")
    return target


@app.middleware("http")
async def normalize_markdown_static_urls(request: Request, call_next):
    raw_path = request.url.path or "/"
    if request.method in ("GET", "HEAD") and not raw_path.startswith("/api/"):
        cleaned = raw_path.rstrip("*`\"' ")
        if cleaned != raw_path and cleaned.startswith("/"):
            rel = cleaned.lstrip("/")
            candidate = (ROOT / rel).resolve() if rel else (ROOT / "index.html")
            if candidate.parent == ROOT.resolve() and candidate.is_file():
                qs = f"?{request.url.query}" if request.url.query else ""
                return RedirectResponse(url=f"{cleaned}{qs}", status_code=307)
    return await call_next(request)


@app.get("/")
def root_redirect() -> FileResponse:
    return FileResponse(_resolve_frontend_file("index.html"))


@app.get("/index.html")
def serve_index() -> FileResponse:
    return FileResponse(_resolve_frontend_file("index.html"))


@app.get("/login.html")
@app.get("/login")
def serve_login() -> FileResponse:
    return FileResponse(_resolve_frontend_file("login.html"))


@app.get("/admin.html")
@app.get("/admin")
def serve_admin() -> FileResponse:
    return FileResponse(_resolve_frontend_file("admin.html"))


@app.get("/history.html")
@app.get("/history")
def serve_history() -> FileResponse:
    return FileResponse(_resolve_frontend_file("history.html"))


UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
LOGOS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", SafeStaticFiles(directory=str(UPLOADS_DIR)), name="uploads")
app.mount("/", SafeStaticFiles(directory=str(ROOT), html=True), name="static")


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("server:app", host="127.0.0.1", port=port, reload=False)
