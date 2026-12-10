"""
Kaggle Dataset Integration, Downloader & Quality Evaluator for EduNexaAI.

Supports:
1. Secure credential loading from environment variables (KAGGLE_USERNAME / KAGGLE_KEY)
   or `~/.kaggle/kaggle.json`. Never logs or exposes credentials.
2. Downloading public Kaggle datasets using either the `kaggle` CLI or direct Kaggle REST
   Basic Auth endpoint into `data/kaggle_raw/<slug>/`.
3. Backward-compatible `load_and_map_kaggle_intents` helper for intent training.
"""

from __future__ import annotations

import base64
import io
import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
KAGGLE_TARGET = DATA_DIR / "kaggle_intents.json"
KAGGLE_RAW_DIR = DATA_DIR / "kaggle_raw"
CATALOG_PATH = DATA_DIR / "kaggle_sources.json"

KAGGLE_TAG_MAP: Dict[str, str] = {
    "greeting": "greetings_small_talk",
    "greetings": "greetings_small_talk",
    "goodbye": "greetings_small_talk",
    "thanks": "greetings_small_talk",
    "creator": "greetings_small_talk",
    "name": "greetings_small_talk",
    "hours": "general_student_questions",
    "timing": "general_student_questions",
    "facilities": "faculty_infrastructure",
    "library": "faculty_infrastructure",
    "canteen": "faculty_infrastructure",
    "sports": "faculty_infrastructure",
    "infrastructure": "faculty_infrastructure",
    "uniform": "general_student_questions",
    "antiragging": "general_student_questions",
    "vacation": "general_student_questions",
    "course": "btech_mtech_courses",
    "courses": "btech_mtech_courses",
    "it": "btech_mtech_courses",
    "computer": "btech_mtech_courses",
    "mechanical": "btech_mtech_courses",
    "extc": "btech_mtech_courses",
    "fees": "college_fees",
    "fee": "college_fees",
    "hostel": "hostel_fees",
    "admission": "admissions",
    "admissions": "admissions",
    "document": "admissions",
    "documents": "admissions",
    "eligibility": "eligibility",
    "cutoff": "cutoffs_allotment",
    "placement": "placements",
    "placements": "placements",
    "internship": "internships",
    "internships": "internships",
    "scholarship": "scholarships",
    "scholarships": "scholarships",
    "location": "college_locations",
    "address": "college_locations",
    "college": "college_discovery",
    "about": "college_discovery",
    "intake": "admissions",
    "seats": "admissions",
    "exam": "entrance_examinations",
    "exams": "entrance_examinations",
    "nirf": "nirf_rankings",
    "ranking": "nirf_rankings",
}


def load_kaggle_credentials() -> Optional[Tuple[str, str]]:
    env_u = os.environ.get("KAGGLE_USERNAME", "").strip()
    env_k = os.environ.get("KAGGLE_KEY", "").strip()
    if env_u and env_k:
        return env_u, env_k
    kaggle_json = Path.home() / ".kaggle" / "kaggle.json"
    if kaggle_json.exists():
        try:
            data = json.loads(kaggle_json.read_text(encoding="utf-8"))
            u = str(data.get("username") or "").strip()
            k = str(data.get("key") or "").strip()
            if u and k:
                return u, k
        except Exception:
            return None
    return None


def has_kaggle_credentials() -> bool:
    return load_kaggle_credentials() is not None


def download_dataset_slug(slug: str) -> dict:
    """Attempt authenticated download of a Kaggle dataset ZIP; never fabricates success."""
    creds = load_kaggle_credentials()
    if not creds:
        return {
            "downloaded": False,
            "slug": slug,
            "reason": "Kaggle API credentials missing (~/.kaggle/kaggle.json or KAGGLE_USERNAME/KAGGLE_KEY).",
            "manual_url": f"https://www.kaggle.com/datasets/{slug}",
        }

    safe_dir = KAGGLE_RAW_DIR / slug.replace("/", "__")
    safe_dir.mkdir(parents=True, exist_ok=True)
    username, key = creds

    kaggle_bin = shutil.which("kaggle")
    if kaggle_bin:
        try:
            subprocess.check_call([kaggle_bin, "datasets", "download", "-d", slug, "-p", str(safe_dir), "--unzip"])
            files = [str(p.relative_to(ROOT)) for p in safe_dir.rglob("*") if p.is_file()]
            return {"downloaded": True, "slug": slug, "method": "kaggle_cli", "files": files}
        except Exception as exc:
            return {"downloaded": False, "slug": slug, "reason": f"Kaggle CLI download failed: {exc}"}

    # Direct authenticated Kaggle REST API download (Standard Basic Auth, zero secret exposure)
    url = f"https://www.kaggle.com/api/v1/datasets/download/{slug}"
    auth_token = base64.b64encode(f"{username}:{key}".encode("utf-8")).decode("ascii")
    req = urllib.request.Request(url, headers={"Authorization": f"Basic {auth_token}", "User-Agent": "EduNexaAI/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw_bytes = resp.read()
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
            zf.extractall(safe_dir)
        files = [str(p.relative_to(ROOT)) for p in safe_dir.rglob("*") if p.is_file()]
        _mark_catalog_downloaded(slug, len(raw_bytes))
        return {"downloaded": True, "slug": slug, "method": "kaggle_rest", "bytes": len(raw_bytes), "files": files}
    except urllib.error.HTTPError as exc:
        return {"downloaded": False, "slug": slug, "reason": f"Kaggle HTTP {exc.code}: {exc.reason}"}
    except Exception as exc:
        return {"downloaded": False, "slug": slug, "reason": str(exc)}


def _mark_catalog_downloaded(slug: str, total_bytes: int) -> None:
    if not CATALOG_PATH.exists():
        return
    try:
        cat = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        for d in cat.get("datasets", []):
            if d.get("slug") == slug:
                d["download_status"] = "downloaded"
                d["downloaded_at"] = datetime.now(timezone.utc).isoformat()
                d["downloaded_bytes"] = total_bytes
        CATALOG_PATH.write_text(json.dumps(cat, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def load_and_map_kaggle_intents(path: Path = KAGGLE_TARGET) -> Tuple[List[Tuple[str, str]], Dict[str, int]]:
    """Load downloaded Kaggle intents.json, validate quality, and map tags to EduNexaAI intents."""
    if not path.exists():
        return [], {"files_found": 0, "raw_patterns": 0, "mapped_patterns": 0}

    raw = json.loads(path.read_text(encoding="utf-8"))
    intents = raw.get("intents", raw if isinstance(raw, list) else [])
    mapped: List[Tuple[str, str]] = []
    raw_count = 0

    for item in intents:
        if not isinstance(item, dict):
            continue
        tag = str(item.get("tag", item.get("intent", ""))).strip().lower()
        target_intent = KAGGLE_TAG_MAP.get(tag)
        patterns = item.get("patterns", [])
        if not isinstance(patterns, list):
            continue
        raw_count += len(patterns)
        if not target_intent:
            continue
        for pat in patterns:
            text = str(pat or "").strip()
            if len(text) >= 2:
                mapped.append((text, target_intent))

    stats = {"files_found": 1, "raw_patterns": raw_count, "mapped_patterns": len(mapped)}
    return mapped, stats


def print_manual_instructions() -> None:
    print(
        "\n[Kaggle Credentials Not Found]\n"
        "Kaggle API credentials (~/.kaggle/kaggle.json or KAGGLE_USERNAME + KAGGLE_KEY) are not configured.\n\n"
        "Manual Download Instructions:\n"
        "  1. Visit https://www.kaggle.com/datasets and pick any evaluated dataset from data/kaggle_sources.json\n"
        "  2. Download its CSV/JSON archive.\n"
        "  3. Either upload directly via Admin -> Dataset Management (CSV / JSON Import & Preview),\n"
        f"     OR place intents.json at {KAGGLE_TARGET} and re-run python ml/train_intent_model.py.\n"
    )


def main() -> int:
    if len(sys.argv) >= 2:
        res = download_dataset_slug(sys.argv[1])
        print(json.dumps(res, indent=2))
        return 0 if res.get("downloaded") else 1

    if KAGGLE_TARGET.exists():
        mapped, stats = load_and_map_kaggle_intents(KAGGLE_TARGET)
        print(f"Found existing Kaggle file at {KAGGLE_TARGET}: {stats}")
        return 0

    if not has_kaggle_credentials():
        print_manual_instructions()
        return 1

    print("Usage: python ml/download_kaggle_dataset.py <kaggle-owner/dataset-slug>")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
