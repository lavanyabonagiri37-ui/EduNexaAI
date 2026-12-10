"""
Kaggle Dataset Research & Quality Evaluator for EduNexaAI.

Queries Kaggle's public dataset catalog API (`https://www.kaggle.com/api/v1/datasets/list`)
for Indian colleges, NIRF rankings, AP EAPCET/EAMCET cutoffs, fees, hostel, placements,
internships, scholarships, and student chatbot intent datasets, then evaluates license,
usability score, update recency, and Andhra Pradesh relevance before updating
`data/kaggle_sources.json`.
"""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
CATALOG_PATH = DATA_DIR / "kaggle_sources.json"

RESEARCH_QUERIES: List[Dict[str, Any]] = [
    {"query": "nirf 2025 top 100 engineering colleges in india", "category": "nirf_rankings"},
    {"query": "andhra pradesh eamcet cutoff allotment", "category": "andhra_pradesh"},
    {"query": "iit nit category cutoff josaa", "category": "admissions"},
    {"query": "engineering colleges in india", "category": "engineering_colleges"},
    {"query": "college admission enquiry chatbot", "category": "chatbot_intents"},
    {"query": "college admission dataset india", "category": "admissions"},
    {"query": "india scholarship data", "category": "scholarships"},
    {"query": "campus placement data for engineering colleges", "category": "placements"},
]

AP_KEYWORDS = ("andhra", "eamcet", "eapcet", "vijayawada", "nit", "iit", "nirf", "india", "indian")


def has_kaggle_credentials() -> bool:
    kjson = Path.home() / ".kaggle" / "kaggle.json"
    return kjson.exists() or bool(os.environ.get("KAGGLE_USERNAME") and os.environ.get("KAGGLE_KEY"))


def score_ap_relevance(title: str, slug: str) -> str:
    low = f"{title} {slug}".lower()
    hits = [k for k in AP_KEYWORDS if k in low]
    if "eamcet" in low or "andhra" in low:
        return "High — directly covers Andhra Pradesh engineering admissions/cutoffs"
    if "nirf" in low or "iit-nit" in low:
        return "High — covers IIT/NIT & NIRF Indian institutions"
    if hits:
        return f"Medium — covers Indian education ({', '.join(hits)})"
    return "Supporting general Indian higher-education dataset"


def fetch_public_kaggle_catalog(queries: List[Dict[str, Any]] = RESEARCH_QUERIES, page_size: int = 3) -> List[dict]:
    discovered: Dict[str, dict] = {}
    for item in queries:
        url = (
            "https://www.kaggle.com/api/v1/datasets/list?search="
            + urllib.parse.quote(item["query"])
            + f"&pageSize={page_size}"
        )
        req = urllib.request.Request(url, headers={"User-Agent": "EduNexaAI-Research/1.0"})
        with urllib.request.urlopen(req, timeout=12) as resp:
            rows = json.loads(resp.read().decode("utf-8"))
        for row in rows:
            ref = str(row.get("ref") or "").strip()
            if not ref:
                continue
            existing = discovered.get(ref)
            cats = existing["categories"] if existing else []
            if item["category"] not in cats:
                cats.append(item["category"])
            if not existing:
                discovered[ref] = {
                    "id": "kaggle_" + ref.replace("/", "_").replace("-", "_"),
                    "slug": ref,
                    "title": row.get("title") or ref,
                    "url": f"https://www.kaggle.com/datasets/{ref}",
                    "categories": cats,
                    "license": row.get("licenseName") or "Unknown",
                    "last_updated": row.get("lastUpdated") or "",
                    "total_bytes": int(row.get("totalBytes") or 0),
                    "usability_rating": round(float(row.get("usabilityRating") or 0.0), 4),
                    "ap_relevance": score_ap_relevance(str(row.get("title") or ""), ref),
                    "quality_evaluation": (
                        f"Usability {round(float(row.get('usabilityRating') or 0.0), 2)}; "
                        f"License: {row.get('licenseName') or 'Unknown'}. Treat as supporting reference."
                    ),
                    "download_status": "requires_kaggle_credentials",
                    "records_imported": 0,
                }
    return list(discovered.values())


def refresh_catalog() -> dict:
    existing = {}
    if CATALOG_PATH.exists():
        try:
            existing = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    prev_map = {d.get("slug"): d for d in existing.get("datasets", []) if d.get("slug")}
    creds = has_kaggle_credentials()

    try:
        live_list = fetch_public_kaggle_catalog()
        merged: List[dict] = []
        seen_slugs = set()
        # Keep curated notes & imported counts while updating live metadata
        for slug, prev in prev_map.items():
            seen_slugs.add(slug)
            merged.append(prev)
        for d in live_list:
            slug = d["slug"]
            if slug in seen_slugs:
                for m in merged:
                    if m.get("slug") == slug:
                        m["last_updated"] = d["last_updated"] or m.get("last_updated")
                        m["total_bytes"] = d["total_bytes"] or m.get("total_bytes")
                        m["license"] = d["license"] or m.get("license")
                        m["usability_rating"] = d["usability_rating"] or m.get("usability_rating")
                        break
            else:
                merged.append(d)
        catalog = {
            "catalog_version": existing.get("catalog_version", "1.0.0"),
            "researched_at": datetime.now(timezone.utc).isoformat(),
            "research_method": "Live Kaggle API v1 public dataset metadata search",
            "credentials_present": creds,
            "note": existing.get(
                "note",
                "Kaggle datasets require official API credentials for download and administrator verification before treating figures as official.",
            ),
            "datasets": merged,
        }
        CATALOG_PATH.write_text(json.dumps(catalog, indent=2, ensure_ascii=False), encoding="utf-8")
        return {"refreshed": True, "live_queried": True, "count": len(merged), "credentials_present": creds}
    except Exception as exc:
        return {
            "refreshed": False,
            "live_queried": False,
            "error": str(exc),
            "count": len(prev_map),
            "credentials_present": creds,
        }


if __name__ == "__main__":
    print(json.dumps(refresh_catalog(), indent=2))
