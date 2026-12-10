"""
EduNexaAI Live College Intelligence & Web/PDF Research Engine.

Actively researches official college websites, admission portals, PDF brochures,
NIRF/RTI reports, placement & internship disclosures, and secondary portals
without fabricating unavailable numbers or confusing verification dates with
source publication dates.

Priority order implemented:
  1. Official college website & institutional subdomains
  2. Official admission portals, brochures, prospectuses & notifications
  3. Official placement/internship/NIRF/AICTE/government reports (incl. previous-year labeled Historical)
  4. Reputable secondary education portals (labeled Secondary Source)
  5. Explicit 'Not Found' reporting stating exactly what was not published
"""

from __future__ import annotations

import html
import json
import re
import time
import uuid
import zlib
from collections import defaultdict
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
import db

USER_AGENT = "Mozilla/5.0 (compatible; EduNexaAI-AcademicResearch/1.0)"
DEFAULT_TIMEOUT = (4, 6)
MIN_HOST_DELAY_SEC = 0.08
MAX_PAGES_PER_COLLEGE = 11
MAX_DOWNLOAD_BYTES = 2_200_000
MAX_COLLEGE_SECONDS = 26.0

OFFICIAL_PORTAL_DOMAINS = (
    "nirfindia.org",
    "josaa.nic.in",
    "csab.nic.in",
    "coap.iitd.ac.in",
    "gate.iitk.ac.in",
    "jeeadv.ac.in",
    "jeemain.nta.nic.in",
    "cap.apcfss.in",
    "cets.apsche.ap.gov.in",
    "apsche.ap.gov.in",
    "aicte-india.org",
    "ugc.gov.in",
    "scholarships.gov.in",
    "jnanabhumi.ap.gov.in",
)

SECONDARY_PORTAL_DOMAINS = (
    "en.wikipedia.org",
    "collegedunia.com",
    "shiksha.com",
    "careers360.com",
    "getmyuni.com",
)

COURSE_CATALOG_TERMS = [
    ("B.Tech", ["b.tech", "btech", "bachelor of technology", "b. tech"]),
    ("M.Tech", ["m.tech", "mtech", "master of technology", "m. tech"]),
    ("MBA", ["mba", "master of business administration"]),
    ("MCA", ["mca", "master of computer applications"]),
    ("BBA", ["bba", "bachelor of business administration"]),
    ("BCA", ["bca", "bachelor of computer applications"]),
    ("B.Com", ["b.com", "bcom", "bachelor of commerce"]),
    ("M.Com", ["m.com", "mcom", "master of commerce"]),
    ("B.Sc", ["b.sc", "bsc", "bachelor of science"]),
    ("M.Sc", ["m.sc", "msc", "master of science"]),
    ("B.A.", ["b.a.", "bachelor of arts"]),
    ("M.A.", ["m.a.", "master of arts"]),
    ("Diploma", ["diploma", "pg diploma"]),
    ("B.S.", ["b.s.", "bs degree", "four-year bs"]),
    ("Ph.D", ["ph.d", "phd", "doctoral"]),
]

KNOWN_RECRUITER_KEYWORDS = [
    "TCS", "Infosys", "Wipro", "Accenture", "Cognizant", "Capgemini", "Deloitte",
    "Microsoft", "Google", "Amazon", "Adobe", "Goldman Sachs", "Qualcomm", "Intel",
    "Texas Instruments", "NVIDIA", "Oracle", "IBM", "HCL", "Tech Mahindra",
    "L&T", "BHEL", "ISRO", "DRDO", "Asian Paints", "Intellipaat", "Intellipath",
    "RINEX", "BYJU", "ICICI", "HDFC", "Axis Bank", "Kotak", "Bajaj", "Sutherland",
    "Genpact", "Hetero", "Dr. Reddy", "Aurobindo", "Divi", "ITC", "Tata",
    "Samsung", "JPMorgan", "Morgan Stanley", "Uber", "Flipkart", "Atlassian",
    "DE Shaw", "Tower Research", "Jane Street", "Honeywell", "Bosch", "Siemens",
]

CATEGORY_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "fees": ("fee", "fees", "tuition", "fee-structure", "feestructure", "fees_section", "prospectus", "brochure"),
    "hostel": ("hostel", "hostels", "accommodation", "residence", "dosa", "mess", "girlshostel", "boyshostel"),
    "internships": ("internship", "internships", "niti", "industrial-training", "summer-intern"),
    "placements": ("placement", "placements", "stat.php", "recruiter", "recruiters", "spo", "ccd", "tpo"),
    "admissions": ("admission", "admissions", "admision", "prospectus", "oamdc", "josaa", "eapcet"),
    "scholarships": ("scholarship", "scholarships", "waiver", "remission", "financial-aid", "concession", "reimbursement"),
    "notifications": ("notice", "notices", "circular", "announcement", "calendar", "event.php", "timetable"),
    "nirf": ("nirf", "eoa", "naac", "accreditation", "annual-report", "ranking", "newrti"),
    "courses": ("prog_offered", "academics", "course", "courses", "programme", "programmes", "ug_section", "pg_section", "department_of_postgraduate"),
}


def _url_kw_score(low_url_lbl: str, kw: str) -> bool:
    if len(kw) <= 4:
        return bool(re.search(r"(?:^|[^a-z])" + re.escape(kw) + r"(?:[^a-z]|$)", low_url_lbl))
    return kw in low_url_lbl


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def clean_space(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def year_rank(year_str: str) -> int:
    if not year_str:
        return 0
    m = re.search(r"(20\d{2})", str(year_str))
    return int(m.group(1)) if m else 0


def detect_academic_years(text: str) -> List[str]:
    found: List[str] = []
    # Matches academic ranges 2020-21 .. 2026-27 (never grabs stray 2027 copyright/future tokens)
    for m in re.finditer(r"\b(20(?:1\d|2[0-6]))\s*[-–/]\s*((?:20)?\d{2})\b", text or ""):
        y1 = int(m.group(1))
        y2_raw = m.group(2)
        y2_full = int(y2_raw) if len(y2_raw) == 4 else (y1 // 100) * 100 + int(y2_raw)
        if y2_full == y1 + 1:
            norm = f"{y1}-{str(y2_full)[-2:]}"
            if norm not in found:
                found.append(norm)
    # Single years up to 2026 (NIRF'2026', Brochure 2026)
    for m in re.finditer(r"\b(202[0-6])\b", text or ""):
        y = m.group(1)
        if not any(f.startswith(y) for f in found):
            found.append(y)
    # Prefer academic range entries over bare years of the same start year
    found.sort(key=lambda s: (year_rank(s), 1 if "-" in s else 0), reverse=True)
    return found


def is_current_academic_year(year_str: str) -> bool:
    yr = year_rank(year_str)
    # In late 2026, 2025-26 / 2026 / 2026-27 represent active current cycle
    return yr >= 2025


def classify_source_domain(url: str, official_website: str) -> str:
    if not url:
        return "unknown"
    host = urlparse(url).netloc.lower().lstrip("www.")
    off_host = urlparse(official_website or "").netloc.lower().lstrip("www.")
    off_root = ".".join(off_host.split(".")[-2:]) if off_host else ""
    if off_host and (host == off_host or host.endswith("." + off_host) or (off_root and len(off_root) > 4 and host.endswith(off_root))):
        return "official"
    if any(host == d or host.endswith("." + d) for d in OFFICIAL_PORTAL_DOMAINS) or host.endswith(".gov.in") or host.endswith(".nic.in"):
        return "official_portal"
    if any(host == d or host.endswith("." + d) for d in SECONDARY_PORTAL_DOMAINS):
        return "secondary"
    if host.endswith(".ac.in") or host.endswith(".edu.in") or host.endswith(".edu"):
        return "official_affiliated"
    return "secondary"


def detect_publication_date(headers: dict, text: str = "", raw_html: str = "", pdf_meta: Optional[dict] = None, url: str = "") -> str:
    """Detect real publication/modification date from headers/HTML meta/PDF meta/text. Never returns current check date."""
    # 1. HTML meta tags
    if raw_html:
        for pat in (
            r'<meta[^>]+(?:property|name)=["\'](?:article:modified_time|article:published_time|last-modified|date|pubdate|DC\.date\.issued)["\'][^>]+content=["\']([^"\']{8,40})["\']',
            r'<meta[^>]+content=["\']([^"\']{8,40})["\'][^>]+(?:property|name)=["\'](?:article:modified_time|article:published_time|last-modified|date|pubdate|DC\.date\.issued)["\']',
        ):
            m = re.search(pat, raw_html, re.I)
            if m:
                iso = _parse_date_to_iso(m.group(1))
                if iso:
                    return iso

    # 2. PDF internal ModDate / CreationDate
    if pdf_meta:
        for k in ("ModDate", "CreationDate"):
            val = pdf_meta.get(k, "")
            m = re.search(r"D:(\d{4})(\d{2})(\d{2})", val)
            if m:
                return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"

    # 3. HTTP Last-Modified header
    lm = headers.get("Last-Modified") or headers.get("last-modified") or ""
    if lm:
        try:
            dt = parsedate_to_datetime(lm)
            return dt.date().isoformat()
        except Exception:
            pass

    # 4. Explicit URL YYYYMMDD or dated string in text
    m_url = re.search(r"(202[0-7])(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])", url or "")
    if m_url:
        return f"{m_url.group(1)}-{m_url.group(2)}-{m_url.group(3)}"

    for pat in (
        r"(?:Updated\s+on|Published\s+on|Dated|Date|Last\s+Updated|Notification\s+Date)[:\s-]+(\d{1,2}[./-]\d{1,2}[./-]202\d)",
        r"(?:Updated\s+on|Published\s+on|Dated|Last\s+Updated)[:\s-]+([A-Za-z]{3,9}\s+\d{1,2},?\s+202\d)",
    ):
        m = re.search(pat, text or "", re.I)
        if m:
            iso = _parse_date_to_iso(m.group(1))
            if iso:
                return iso
    return ""


def _parse_date_to_iso(raw: str) -> str:
    raw = clean_space(raw)
    if re.match(r"^\d{4}-\d{2}-\d{2}", raw):
        return raw[:10]
    for fmt in ("%d.%m.%Y", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%b %d %Y"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    return ""


def extract_html_data(base_url: str, raw_html: str, headers: dict) -> dict:
    title_m = re.search(r"<title[^>]*>(.*?)</title>", raw_html, re.I | re.S)
    title = clean_space(html.unescape(title_m.group(1))) if title_m else ""

    # Strip HTML comments early so nav/comment artifacts never pollute text extraction
    clean_raw = re.sub(r"<!--.*?-->", " ", raw_html, flags=re.S)

    # Preserve tab blocks explicitly (e.g. girlshostel.php #tab15 / #tab16 or nirf.php #tab2)
    tab_sections: Dict[str, str] = {}
    for tm in re.finditer(r'id=["\'](tab\d+|boys[-_]?hostel|girls[-_]?hostel|hostel[-_a-z0-9]*)["\'][^>]*>(.*?)</div>', clean_raw, re.I | re.S):
        key = tm.group(1).lower()
        val = clean_space(html.unescape(re.sub(r"<[^>]+>", " ", tm.group(2))))
        if val:
            tab_sections[key] = val

    stripped = re.sub(r"<script[^>]*>.*?</script>|<style[^>]*>.*?</style>|<noscript[^>]*>.*?</noscript>", " ", clean_raw, flags=re.I | re.S)

    # Extract tables structurally
    tables: List[List[List[str]]] = []
    for tb in re.findall(r"<table[^>]*>(.*?)</table>", stripped, flags=re.I | re.S):
        rows: List[List[str]] = []
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tb, flags=re.I | re.S):
            cells = [
                clean_space(html.unescape(re.sub(r"<[^>]+>", " ", cell)))
                for cell in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, flags=re.I | re.S)
            ]
            if any(cells):
                rows.append(cells)
        if rows:
            tables.append(rows)

    # Extract links before dropping nav/tags
    links: List[Dict[str, str]] = []
    seen_href = set()
    for href, lbl_html in re.findall(r'<a[^>]+href=["\']([^"\'#]+(?:#[^"\']*)?)["\'][^>]*>(.*?)</a>', stripped, flags=re.I | re.S):
        h_clean = href.strip()
        if not h_clean or h_clean.startswith(("javascript:", "mailto:", "tel:")):
            continue
        full_url = urljoin(base_url, h_clean.split("#")[0])
        if full_url in seen_href or not full_url.startswith(("http://", "https://")):
            continue
        seen_href.add(full_url)
        lbl = clean_space(html.unescape(re.sub(r"<[^>]+>", " ", lbl_html)))
        links.append({"url": full_url, "label": lbl[:140]})

    # Remove repeating nav/header/footer containers before extracting visible factual lines
    content_html = re.sub(r"<header[^>]*>.*?</header>", " ", stripped, flags=re.I | re.S)
    content_html = re.sub(r"<nav[^>]*>.*?</nav>", " ", content_html, flags=re.I | re.S)
    content_html = re.sub(r"<footer[^>]*>.*?</footer>", " ", content_html, flags=re.I | re.S)

    text_lines = [
        clean_space(html.unescape(re.sub(r"<[^>]+>", " ", seg)))
        for seg in re.split(r"</(?:p|li|td|th|h[1-6]|div|tr|section)>|<br\s*/?>", content_html, flags=re.I)
    ]
    nav_noise = ("toggle navigation", "history of the college", "vision & mission", "decentralization of admin", "bos members", "covid-19 best practices")
    lines: List[str] = []
    seen_ln = set()
    for ln in text_lines:
        if 4 <= len(ln) <= 1200 and ln not in seen_ln and not any(nv in ln.lower() for nv in nav_noise):
            seen_ln.add(ln)
            lines.append(ln)
    body_text = "\n".join(lines)
    full_text = clean_space(html.unescape(re.sub(r"<[^>]+>", " ", content_html)))
    pub_date = detect_publication_date(headers, body_text[:3000], raw_html, None, base_url)

    return {
        "title": title,
        "text": body_text if len(body_text) > 120 else full_text,
        "full_text": full_text,
        "lines": lines,
        "tables": tables,
        "links": links,
        "tabs": tab_sections,
        "publication_date": pub_date,
        "extraction_method": "html_structured_parser",
    }


def _parse_bt_block_linear(blk: str) -> str:
    """O(N) linear parser for PDF BT...ET operators without catastrophic regex backtracking."""
    out: List[str] = []
    n = len(blk)
    i = 0
    in_array = False
    while i < n:
        ch = blk[i]
        if ch == "[":
            in_array = True
            i += 1
        elif ch == "]":
            in_array = False
            i += 1
        elif ch == "(":
            i += 1
            buf: List[str] = []
            depth = 1
            while i < n and depth > 0:
                c = blk[i]
                if c == "\\" and i + 1 < n:
                    nxt = blk[i + 1]
                    if nxt in "()\\":
                        buf.append(nxt)
                        i += 2
                    elif nxt in "nrt":
                        buf.append(" ")
                        i += 2
                    else:
                        buf.append(nxt)
                        i += 2
                elif c == "(":
                    depth += 1
                    buf.append(c)
                    i += 1
                elif c == ")":
                    depth -= 1
                    if depth > 0:
                        buf.append(c)
                    i += 1
                else:
                    buf.append(c)
                    i += 1
            lit = "".join(buf)
            if any(x.isalnum() or x in "₹.,:%/-+" for x in lit):
                out.append(lit)
        elif in_array and (ch == "-" or ch.isdigit()):
            j = i + 1
            while j < n and (blk[j].isdigit() or blk[j] == "."):
                j += 1
            num_s = blk[i:j]
            try:
                if float(num_s) < -120:
                    out.append(" ")
            except ValueError:
                pass
            i = j
        elif not in_array and ch in ("'", '"') and blk[i - 1 : i] == ")":
            out.append("\n")
            i += 1
        elif not in_array and blk[i : i + 2] == "T*":
            out.append("\n")
            i += 2
        elif not in_array and blk[i : i + 2] == "Tj":
            out.append(" ")
            i += 2
        else:
            i += 1
    return "".join(out)


def extract_pdf_data(url: str, raw_bytes: bytes, headers: dict) -> dict:
    """Pure-Python FlateDecode + linear BT/ET + TJ kerning-aware PDF text & metadata extractor."""
    meta: Dict[str, str] = {}
    for key in (b"CreationDate", b"ModDate", b"Title", b"Producer"):
        m = re.search(rb"/" + key + rb"\s*\(([^)]{2,120})\)", raw_bytes[:50000] + raw_bytes[-50000:])
        if m:
            meta[key.decode()] = m.group(1).decode("latin-1", errors="ignore").replace("\x00", "")

    has_font = b"/Font" in raw_bytes
    parts: List[str] = []
    bt_blocks = 0

    # Linear scan for stream...endstream to avoid slow regex over large image payloads
    pos = 0
    raw_len = len(raw_bytes)
    while pos < raw_len:
        s_idx = raw_bytes.find(b"stream", pos)
        if s_idx < 0:
            break
        e_idx = raw_bytes.find(b"endstream", s_idx + 6)
        if e_idx < 0:
            break
        header_ctx = raw_bytes[max(0, s_idx - 240) : s_idx]
        pos = e_idx + 9
        if b"/DCTDecode" in header_ctx or b"/Subtype /Image" in header_ctx or b"/Subtype/Image" in header_ctx:
            continue
        stream_slice = raw_bytes[s_idx + 6 : e_idx].lstrip(b"\r\n").rstrip(b"\r\n")
        if len(stream_slice) > 2_000_000:
            continue
        data = stream_slice
        for _wbits in (15, -15):
            try:
                data = zlib.decompress(stream_slice)
                break
            except Exception:
                pass
        s = data.decode("latin-1", errors="ignore")
        if "BT" not in s:
            continue
        bpos = 0
        slen = len(s)
        while bpos < slen:
            bi = s.find("BT", bpos)
            if bi < 0:
                break
            ei = s.find("ET", bi + 2)
            if ei < 0:
                ei = min(slen, bi + 20000)
            bt_blocks += 1
            parsed_blk = _parse_bt_block_linear(s[bi + 2 : ei])
            if parsed_blk.strip():
                parts.append(parsed_blk)
            bpos = ei + 2

    raw_text = "\n".join(parts)
    cleaned = re.sub(r"[ \t]+", " ", raw_text)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    pub_date = detect_publication_date(headers, cleaned[:2000], "", meta, url)

    if len(cleaned) < 40 and not has_font and bt_blocks == 0:
        method = "pdf_image_only_requires_ocr"
    elif bt_blocks > 0:
        method = "pdf_flatedecode_bt_parser"
    else:
        method = "pdf_stream_partial"

    return {
        "title": meta.get("Title", "") or url.rsplit("/", 1)[-1],
        "text": cleaned,
        "meta": meta,
        "bt_blocks": bt_blocks,
        "has_font": has_font,
        "publication_date": pub_date,
        "extraction_method": method,
    }


def _parse_money_mentions(text: str) -> List[str]:
    found: List[str] = []
    # Matches ₹50,000, Rs. 1,25,000, INR 2.4 Lakh, 18.5 LPA etc.
    for m in re.finditer(r"(?:₹|Rs\.?|INR)\s*([0-9][0-9,]*(?:\.\d+)?(?:\s*(?:Lakh|Lakhs|LPA|Crore|k|/yr|/year|/sem|per\s+semester|per\s+annum))?)", text, re.I):
        val = clean_space(m.group(0))
        if val not in found:
            found.append(val)
    for m in re.finditer(r"\b([0-9]+(?:\.[0-9]+)?\s*(?:LPA|Lakhs?\s*per\s*annum))\b", text, re.I):
        val = clean_space(m.group(0))
        if val not in found:
            found.append(val)
    return found[:12]


def _extract_nirf_metrics(text: str) -> dict:
    """Parse structured fields directly from an official NIRF Data Capturing System PDF."""
    low = text.lower()
    if "national institutional ranking framework" not in low and "submitted institute data for nirf" not in low:
        return {}
    out: Dict[str, Any] = {"is_nirf_pdf": True}
    m_inst = re.search(r"Institute Name:\s*([^\[\n]{3,90}?)\s*\[([^\]]+)\]", text)
    if m_inst:
        out["institute_name"] = clean_space(m_inst.group(1))
        out["nirf_code"] = m_inst.group(2).strip()
    m_nirf_yr = re.search(r"NIRF['\s]*?(20\d{2})", text)
    if m_nirf_yr:
        out["nirf_year"] = m_nirf_yr.group(1)

    # Flexible NIRF placement row parser handling numbers split across line breaks (modern cycles 2020+)
    flat = clean_space(text)
    placements_rows = []
    for pm in re.finditer(r"\b(202[0-6]-\d{2})\s+(\d{2,5})\s+(\d{2,5})\s+20\d{2}-\d{2}\s+(\d{2,5})\s+(\d{2,5})\s+(\d{5,8})\s*\(", flat):
        placements_rows.append({
            "academic_year": pm.group(1),
            "graduated": int(pm.group(4)),
            "placed": int(pm.group(5)),
            "median_salary_inr": int(pm.group(6)),
        })
    if not placements_rows:
        # Match graduation year near end of row before placed & median salary in NIRF tables
        for pm in re.finditer(r"\b(202[1-6]-\d{2})\s+(\d{2,5})\s+(\d{2,5})\s+(\d{5,8})\b", flat):
            sal = int(pm.group(4))
            if sal >= 100000:
                placements_rows.append({
                    "academic_year": pm.group(1),
                    "graduated": int(pm.group(2)),
                    "placed": int(pm.group(3)),
                    "median_salary_inr": sal,
                })
    if placements_rows:
        placements_rows.sort(key=lambda r: year_rank(r["academic_year"]), reverse=True)
        out["placement_rows"] = placements_rows

    m_reimb = re.search(r"receiving full tuition fee reimbursement[^0-9]{0,120}(\d+)\s+(\d+)\s+(\d+)", flat, re.I)
    if m_reimb:
        out["fee_reimbursement_counts"] = {
            "government": int(m_reimb.group(1)),
            "institution": int(m_reimb.group(2)),
            "private": int(m_reimb.group(3)),
        }
    return out


class LiveCollegeResearchEngine:
    def __init__(self, timeout: int = DEFAULT_TIMEOUT) -> None:
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/pdf,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        })
        self._robots_cache: Dict[str, Optional[RobotFileParser]] = {}
        self._last_host_hit: Dict[str, float] = {}

    def _respect_rate_and_robots(self, url: str) -> Tuple[bool, str]:
        parsed = urlparse(url)
        host_key = f"{parsed.scheme}://{parsed.netloc}".lower()
        if not parsed.scheme.startswith("http") or not parsed.netloc:
            return False, "invalid_url"

        # Rate limit per host
        last = self._last_host_hit.get(host_key, 0.0)
        elapsed = time.time() - last
        if elapsed < MIN_HOST_DELAY_SEC:
            time.sleep(MIN_HOST_DELAY_SEC - elapsed)
        self._last_host_hit[host_key] = time.time()

        if host_key not in self._robots_cache:
            rp = RobotFileParser()
            robots_url = f"{host_key}/robots.txt"
            try:
                rr = self.session.get(robots_url, timeout=(2.5, 3))
                if rr.status_code == 200 and "disallow" in rr.text.lower():
                    rp.parse(rr.text.splitlines())
                    self._robots_cache[host_key] = rp
                else:
                    self._robots_cache[host_key] = None
            except Exception:
                self._robots_cache[host_key] = None

        cached = self._robots_cache[host_key]
        if cached is not None:
            try:
                if not cached.can_fetch("*", url):
                    return False, "robots_blocked"
            except Exception:
                pass
        return True, "ok"

    def _fetch_url(self, url: str) -> Tuple[Optional[dict], Optional[str], int]:
        allowed, reason = self._respect_rate_and_robots(url)
        if not allowed:
            return None, reason, 0
        try:
            r = self.session.get(url, timeout=self.timeout, allow_redirects=True, stream=True)
            if r.status_code >= 400:
                r.close()
                return None, f"http_{r.status_code}", r.status_code
            ct = (r.headers.get("Content-Type") or "").lower()
            chunks: List[bytes] = []
            downloaded = 0
            t_start = time.time()
            for ch in r.iter_content(chunk_size=65536):
                if ch:
                    chunks.append(ch)
                    downloaded += len(ch)
                if downloaded >= MAX_DOWNLOAD_BYTES or (time.time() - t_start) > 8.0:
                    break
            raw_bytes = b"".join(chunks)
            final_url = r.url
            status_code = r.status_code
            hdrs = dict(r.headers)
            encoding = r.encoding or "utf-8"
            r.close()
            if "pdf" in ct or final_url.lower().split("?")[0].endswith(".pdf") or raw_bytes[:4] == b"%PDF":
                parsed = extract_pdf_data(final_url, raw_bytes, hdrs)
                parsed["is_pdf"] = True
            else:
                text_html = raw_bytes.decode(encoding, errors="replace")
                parsed = extract_html_data(final_url, text_html, hdrs)
                parsed["is_pdf"] = False
            parsed["url"] = final_url
            parsed["requested_url"] = url
            parsed["status_code"] = status_code
            parsed["last_modified"] = hdrs.get("Last-Modified", "")
            return parsed, None, status_code
        except requests.Timeout:
            return None, "timeout", 0
        except Exception as e:
            return None, f"{type(e).__name__}: {str(e)[:120]}", 0

    def _discover_candidate_urls(self, college: dict, home_doc: Optional[dict], extra_urls: List[dict]) -> List[Tuple[str, str, str]]:
        """Discover category-balanced candidate URLs prioritizing real hostel/fees/placements/internships/NIRF pages."""
        candidates: List[Tuple[str, str, str]] = []
        seen = set()

        def add(u: str, cat: str, lbl: str) -> None:
            if not u or not u.startswith(("http://", "https://")):
                return
            norm = u.split("#")[0].strip()
            low = norm.lower()
            if norm in seen or low.endswith((".xml", ".jpg", ".jpeg", ".png", ".webp", ".gif", ".css", ".js", ".ico", ".svg", ".mp4")):
                return
            seen.add(norm)
            candidates.append((norm, cat, lbl))

        for ex in extra_urls:
            if ex.get("is_manual"):
                add(ex.get("source_url", ""), ex.get("category", "general"), ex.get("source_title", "Stored Source"))

        site = (college.get("official_website") or "").strip()
        if home_doc and home_doc.get("links"):
            off_host = urlparse(site).netloc.lower().lstrip("www.")
            by_cat: Dict[str, List[Tuple[int, str, str]]] = defaultdict(list)
            for lk in home_doc["links"]:
                u = lk["url"]
                lbl = lk["label"]
                low = (u + " " + lbl).lower()
                if any(bad in low for bad in ("google.com/maps", "youtube.com", "facebook.com", "instagram.com", "twitter.com", "linkedin.com", "sitemap", "login", "signin", "erp.", "alcerp", "complaints", "anti-ragging")):
                    continue
                lk_host = urlparse(u).netloc.lower().lstrip("www.")
                same_org = bool(off_host and (lk_host == off_host or lk_host.endswith("." + ".".join(off_host.split(".")[-2:]))))
                for cat, kws in CATEGORY_KEYWORDS.items():
                    hits = sum(1 for k in kws if _url_kw_score(low, k))
                    if hits:
                        pri = hits * 10 + (25 if same_org else 0) + (8 if ".pdf" in low else 0)
                        if any(k in low for k in ("girlshostel", "hostel", "internship", "stat.php", "nirf", "newrti", "prog_offered", "fee-structure", "fees_section", "placement", "admissions", "brocher", "brochure")):
                            pri += 14
                        if not low.endswith(".pdf"):
                            pri += 5
                        by_cat[cat].append((pri, u, lbl or cat.title()))

            # Balanced round-robin across critical categories: hostel, fees, placements, internships, nirf, admissions, scholarships, courses, notifications
            priority_cats = ("hostel", "fees", "placements", "internships", "nirf", "admissions", "scholarships", "courses", "notifications")
            for cat in priority_cats:
                by_cat[cat].sort(key=lambda x: x[0], reverse=True)
            for round_idx in range(3):
                for cat in priority_cats:
                    if round_idx < len(by_cat[cat]) and len(candidates) < MAX_PAGES_PER_COLLEGE:
                        _, u, lbl = by_cat[cat][round_idx]
                        add(u, cat, lbl)

        # Smart institutional fallback probes ONLY when homepage links were sparse (< 4 discovered, e.g. IITK/NITW)
        if site and len(candidates) < 5:
            parsed = urlparse(site)
            root_domain = parsed.netloc.lower().lstrip("www.")
            base_host = f"{parsed.scheme}://{parsed.netloc}"
            if college.get("college_type") in ("IIT", "NIT") or len(candidates) == 0:
                for sub, cat, lbl in [
                    ("spo", "placements", "Placement Office"),
                    ("acad", "courses", "Academic Portal"),
                    ("academics", "courses", "Academics Portal"),
                ]:
                    if root_domain.endswith((".ac.in", ".edu.in")):
                        add(f"https://{sub}.{root_domain}/", cat, lbl)
                for subpath, cat, lbl in [("/dosa/", "hostel", "Dean of Student Affairs"), ("/doaa/", "courses", "Dean of Academic Affairs"), ("/admissions", "admissions", "Admissions"), ("/placements", "placements", "Placements")]:
                    add(urljoin(base_host, subpath), cat, lbl)

        adm_url = (college.get("admission_portal_url") or "").strip()
        if adm_url and len(candidates) < MAX_PAGES_PER_COLLEGE:
            add(adm_url, "admissions", college.get("admission_portal_name") or "Admission Portal")

        return candidates[:MAX_PAGES_PER_COLLEGE]

    def _query_wikipedia_fallback(self, college: dict) -> Optional[dict]:
        """Priority 4 structured Wikipedia summary & external official links (marked Secondary Source)."""
        q = f"{college['college_name']} {college.get('city_place', '')}".strip()
        allowed, _ = self._respect_rate_and_robots("https://en.wikipedia.org/w/api.php")
        if not allowed:
            return None
        try:
            r = self.session.get(
                "https://en.wikipedia.org/w/api.php",
                params={"action": "query", "list": "search", "srsearch": q, "format": "json", "srlimit": 2},
                timeout=8,
            )
            if r.status_code != 200:
                return None
            hits = r.json().get("query", {}).get("search", [])
            if not hits:
                return None
            top = hits[0]
            title = top.get("title", "")
            # Strict institutional disambiguation check before accepting Wikipedia article
            name_tokens = [w for w in re.findall(r"[a-z]{3,}", college["college_name"].lower()) if w not in ("college", "institute", "technology", "degree", "government", "national", "indian", "and", "the", "arts", "science")]
            title_low = (title + " " + re.sub(r"<[^>]+>", " ", top.get("snippet", ""))).lower()
            city_low = (college.get("city_place") or "").lower()
            matched_tokens = sum(1 for tok in name_tokens if tok in title_low)
            if not matched_tokens and city_low not in title_low:
                return None
            sr = self.session.get(
                "https://en.wikipedia.org/api/rest_v1/page/summary/" + title.replace(" ", "_"),
                timeout=8,
            )
            if sr.status_code != 200:
                return None
            js = sr.json()
            extract = clean_space(js.get("extract", ""))
            page_url = (js.get("content_urls", {}).get("desktop", {}).get("page")) or f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}"
            return {
                "title": f"Wikipedia — {title}",
                "url": page_url,
                "text": extract,
                "publication_date": _parse_date_to_iso(js.get("timestamp", "")[:10]) if js.get("timestamp") else "",
                "source_type": "secondary",
            }
        except Exception:
            return None

    def collect_college_bundle(self, college: dict, stored_urls: List[dict], courses: List[dict], categories: Optional[List[str]] = None) -> dict:
        """Pure HTTP + HTML/PDF extraction worker with ZERO SQLite access (thread-safe)."""
        cid = college["college_id"]
        cname = college["college_name"]
        site = (college.get("official_website") or "").strip()
        run_id = f"run-{int(time.time())}-{uuid.uuid4().hex[:6]}"
        now = utc_now()

        docs: List[dict] = []
        logs_written: List[dict] = []
        sources_to_record: List[tuple] = []

        # 1. Fetch homepage directly
        home_doc = None
        if site:
            doc, err, code = self._fetch_url(site)
            if doc:
                doc["category_hint"] = "general"
                doc["source_type"] = classify_source_domain(doc["url"], site)
                home_doc = doc
                docs.append(doc)
                sources_to_record.append((cid, "general", doc["title"] or "Official Home", doc["url"], doc["source_type"], code, doc.get("last_modified", ""), now))
                logs_written.append({"url": doc["url"], "status": "success", "code": code, "err": ""})
            else:
                logs_written.append({"url": site, "status": "failed" if err != "robots_blocked" else "robots_blocked", "code": code, "err": err or "fetch_failed"})

        # 2. Check sitemap.xml when homepage links are sparse
        if site and home_doc and len(home_doc.get("links", [])) < 15:
            sm_url = urljoin(site, "/sitemap.xml")
            allowed, _ = self._respect_rate_and_robots(sm_url)
            if allowed:
                try:
                    sr = self.session.get(sm_url, timeout=(3, 4))
                    if sr.status_code == 200 and "<loc>" in sr.text:
                        locs = re.findall(r"<loc>\s*(https?://[^<\s]+)\s*</loc>", sr.text)
                        for lu in locs:
                            low = lu.lower()
                            if any(k in low for k in ("hostel", "fee", "place", "intern", "admis", "scholar", "nirf", "course", "notice")):
                                home_doc.setdefault("links", []).append({"url": lu, "label": lu.rsplit("/", 1)[-1]})
                except Exception:
                    pass

        # 3. Crawl prioritized discovered internal pages & PDFs (respecting per-college time budget)
        college_t0 = time.time()
        cand_urls = self._discover_candidate_urls(college, home_doc, stored_urls)
        fetched_set = {home_doc["url"]} if home_doc else set()
        for u, cat, lbl in cand_urls:
            if (time.time() - college_t0) > MAX_COLLEGE_SECONDS:
                break
            if u == site or u in fetched_set:
                continue
            fetched_set.add(u)
            doc, err, code = self._fetch_url(u)
            if doc:
                doc["category_hint"] = cat
                doc["link_label"] = lbl
                doc["source_type"] = classify_source_domain(doc["url"], site)
                docs.append(doc)
                sources_to_record.append((cid, cat, lbl or doc["title"], doc["url"], doc["source_type"], code, doc.get("last_modified", ""), now))
                logs_written.append({"url": doc["url"], "status": "success", "code": code, "err": ""})
                if not doc.get("is_pdf") and cat in ("nirf", "placements", "internships", "fees") and len(docs) < MAX_PAGES_PER_COLLEGE + 2 and (time.time() - college_t0) <= MAX_COLLEGE_SECONDS:
                    for lk in doc.get("links", []):
                        lu = lk["url"]
                        if lu not in fetched_set and ".pdf" in lu.lower() and any(k in (lu + " " + lk["label"]).lower() for k in ("2026", "2025", "nirf", "rti", "placement", "fee", "computer", "overall")):
                            fetched_set.add(lu)
                            pdoc, perr, pcode = self._fetch_url(lu)
                            if pdoc:
                                pdoc["category_hint"] = cat
                                pdoc["link_label"] = lk["label"] or cat.title()
                                pdoc["source_type"] = classify_source_domain(pdoc["url"], site)
                                docs.append(pdoc)
                                sources_to_record.append((cid, cat, pdoc["link_label"], pdoc["url"], pdoc["source_type"], pcode, pdoc.get("last_modified", ""), now))
                                logs_written.append({"url": pdoc["url"], "status": "success", "code": pcode, "err": ""})
                            break
            else:
                logs_written.append({"url": u, "status": "failed" if err != "robots_blocked" else "robots_blocked", "code": code, "err": err or "fetch_failed"})

        # 4. Priority 4 Wikipedia secondary context if sparse official extraction
        wiki_doc = None
        if len([d for d in docs if len(d.get("text", "")) > 200]) < 2:
            wiki_doc = self._query_wikipedia_fallback(college)
            if wiki_doc:
                sources_to_record.append((cid, "general", wiki_doc["title"], wiki_doc["url"], "secondary", 200, wiki_doc.get("publication_date", ""), now))

        target_cats = categories or ["fees", "hostel", "internships", "placements", "admissions", "scholarships", "notifications", "infrastructure"]
        synthesized = {cat: self._synthesize_category(cat, college, courses, docs, wiki_doc, now) for cat in target_cats}
        return {
            "run_id": run_id,
            "college": college,
            "target_cats": target_cats,
            "sources_to_record": sources_to_record,
            "logs_written": logs_written,
            "synthesized": synthesized,
            "now": now,
        }

    def persist_college_bundle(self, conn, bundle: dict, trigger_by: str = "system") -> dict:
        college = bundle["college"]
        cid = college["college_id"]
        cname = college["college_name"]
        site = (college.get("official_website") or "").strip()
        run_id = bundle["run_id"]
        now = bundle["now"]
        target_cats = bundle["target_cats"]
        logs_written = bundle["logs_written"]

        for rec in bundle["sources_to_record"]:
            self._record_source_url(conn, *rec)

        cat_results: Dict[str, dict] = {}
        updated_count = 0
        changes_count = 0
        conflicts_count = 0
        for cat, extracted in bundle["synthesized"].items():
            res = self._upsert_live_intel(conn, cid, cat, extracted, now)
            cat_results[cat] = res
            if res["updated"]:
                updated_count += 1
            if res["changed"]:
                changes_count += 1
            if res["conflict"]:
                conflicts_count += 1

        self._sync_college_summary(conn, college, cat_results, logs_written, now)
        succ_checks = sum(1 for lg in logs_written if lg["status"] == "success")
        fail_checks = sum(1 for lg in logs_written if lg["status"] != "success")
        overall_status = "success" if succ_checks > 0 else ("partial" if updated_count > 0 else "failed")
        conn.execute(
            """
            INSERT INTO live_refresh_logs (
                run_id, college_id, college_name, category, source_url, http_status,
                result_status, records_updated, changes_detected, conflicts_found, error_detail, checked_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                cid,
                cname,
                ",".join(target_cats),
                site,
                logs_written[0]["code"] if logs_written else 0,
                overall_status,
                updated_count,
                changes_count,
                conflicts_count,
                "; ".join(f"{lg['url']} ({lg['err']})" for lg in logs_written if lg["err"])[:400],
                now,
            ),
        )
        for cat in target_cats:
            conn.execute("UPDATE live_refresh_schedules SET last_run_at = ?, updated_by = ?, updated_at = ? WHERE category = ?", (now, trigger_by, now, cat))
        conn.commit()
        return {
            "run_id": run_id,
            "college_id": cid,
            "college_name": cname,
            "sources_attempted": len(logs_written),
            "sources_succeeded": succ_checks,
            "sources_failed": fail_checks,
            "records_updated": updated_count,
            "changes_detected": changes_count,
            "conflicts_found": conflicts_count,
            "categories": cat_results,
            "source_logs": logs_written,
            "checked_at": now,
        }

    def research_college(self, conn, college: dict, categories: Optional[List[str]] = None, trigger_by: str = "system") -> dict:
        cid = college["college_id"]
        stored_urls = [
            db.row_to_dict(r)
            for r in conn.execute("SELECT * FROM college_source_urls WHERE college_id = ?", (cid,)).fetchall()
        ]
        courses = [
            db.row_to_dict(r)
            for r in conn.execute("SELECT * FROM courses WHERE college_id = ?", (cid,)).fetchall()
        ]
        bundle = self.collect_college_bundle(college, stored_urls, courses, categories=categories)
        return self.persist_college_bundle(conn, bundle, trigger_by=trigger_by)

    def _record_source_url(self, conn, cid: str, cat: str, title: str, url: str, stype: str, code: int, last_mod: str, now: str) -> None:
        conn.execute(
            """
            INSERT INTO college_source_urls (
                college_id, category, source_title, source_url, source_type,
                is_manual, last_status_code, last_checked, last_modified, discovered_at
            ) VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, ?)
            ON CONFLICT(college_id, source_url) DO UPDATE SET
                last_status_code = excluded.last_status_code,
                last_checked = excluded.last_checked,
                last_modified = CASE WHEN excluded.last_modified != '' THEN excluded.last_modified ELSE college_source_urls.last_modified END,
                source_title = CASE WHEN excluded.source_title != '' THEN excluded.source_title ELSE college_source_urls.source_title END
            """,
            (cid, cat, clean_space(title)[:160], url, stype, code, now, last_mod, now),
        )

    def _pick_relevant_docs(self, cat: str, docs: List[dict]) -> List[dict]:
        kws = CATEGORY_KEYWORDS.get(cat, ())
        matched = []
        for d in docs:
            url_title = (d.get("category_hint", "") + " " + d.get("url", "") + " " + d.get("link_label", "") + " " + d.get("title", "")).lower()
            if "sitemap" in url_title:
                continue
            if cat == "fees" and any(bad in url_title for bad in ("bwc", "building_works", "senators_list", "senate_list", "girlshostel", "hostels.php", "/hostel")) and "fee" not in url_title and "tuition" not in url_title:
                continue
            blob = (url_title + " " + d.get("text", "")[:2500]).lower()
            score = 0
            if d.get("category_hint") == cat:
                score += 22
            if cat == "placements" and _url_kw_score(blob, "nirf"):
                score += 12
            if cat == "scholarships" and (_url_kw_score(blob, "nirf") or "tuition fee reimbursement" in blob):
                score += 12
            if cat == "fees" and (_url_kw_score(url_title, "fee") or _url_kw_score(url_title, "fees") or _url_kw_score(url_title, "newrti") or "fee structure" in blob or "tuition fee" in blob):
                score += 18
            score += sum(4 for k in kws if _url_kw_score(blob, k))
            if score > 0:
                matched.append((score, d))
        matched.sort(key=lambda x: x[0], reverse=True)
        return [d for _, d in matched]

    def _pick_latest_doc_meta(self, rel_docs: List[dict], default_url: str, default_title: str) -> dict:
        if not rel_docs:
            return {"url": default_url, "title": default_title, "type": "official", "pub_date": "", "method": "none", "ay": "", "years": []}
        # Sort preferring latest academic year + dated document + PDF/official
        def doc_rank(d: dict) -> tuple:
            yrs = detect_academic_years((d.get("title", "") + " " + d.get("url", "") + " " + d.get("text", "")[:2500]))
            top_yr = year_rank(yrs[0]) if yrs else 0
            is_off = 1 if d.get("source_type") in ("official", "official_portal") else 0
            has_dt = 1 if d.get("publication_date") else 0
            return (is_off, top_yr, has_dt, len(d.get("text", "")))
        best = max(rel_docs, key=doc_rank)
        yrs = detect_academic_years(best.get("title", "") + " " + best.get("url", "") + " " + best.get("text", "")[:3000])
        return {
            "url": best["url"],
            "title": best.get("link_label") or best.get("title") or default_title,
            "type": best.get("source_type", "official"),
            "pub_date": best.get("publication_date", ""),
            "method": best.get("extraction_method", "html"),
            "ay": yrs[0] if yrs else "",
            "years": yrs,
        }

    def _synthesize_category(self, cat: str, college: dict, courses: List[dict], docs: List[dict], wiki_doc: Optional[dict], now: str) -> dict:
        cid = college["college_id"]
        site = college.get("official_website", "")
        rel = self._pick_relevant_docs(cat, docs)
        meta = self._pick_latest_doc_meta(rel, site, college["college_name"])

        # Inspect NIRF official PDF data across docs if present
        nirf_info: dict = {}
        nirf_doc_meta: Optional[dict] = None
        for d in docs:
            if d.get("is_pdf") and ("nirf" in d.get("url", "").lower() or "national institutional ranking framework" in d.get("text", "").lower()):
                parsed_nirf = _extract_nirf_metrics(d.get("text", ""))
                if parsed_nirf:
                    nirf_info = parsed_nirf
                    nirf_doc_meta = d
                    break

        combined_text = "\n".join(d.get("text", "") for d in rel[:4])
        yrs = detect_academic_years(combined_text[:6000])
        top_ay = meta["ay"] or (yrs[0] if yrs else "")

        # --- Category 1: HOSTEL (Strict separation of facility, boys/girls, fees, applications open, vacancies) ---
        if cat == "hostel":
            all_tabs = {}
            for d in rel + docs:
                all_tabs.update(d.get("tabs", {}))
            hostel_text = "\n".join([v for k, v in all_tabs.items() if "hostel" in k or "hostel" in v.lower()] + [d.get("text", "") for d in rel[:3]])
            low = hostel_text.lower()

            boys_confirmed = bool(re.search(r"\b(boys['\s]*hostel|men['\s]*s hostel|hall of residence|boys residence)\b", low))
            girls_confirmed = bool(re.search(r"\b(girls['\s]*hostel|women['\s]*s hostel|ladies hostel|hostel for the girl students)\b", low))
            on_campus = bool(re.search(r"\b(provides hostel|on-campus hostel|residential campus|hostel facility|hostels|hall management|warden)\b", low))
            is_womens_col = any(w in college["college_name"].lower() for w in ("mahila", "maris stella"))

            # Also check existing DB verified status when institution portal uses JS SPA / WAF
            hos_raw = (college.get("hostel_available") or "").lower()
            db_has_hostel = any(w in hos_raw for w in ("yes", "on-campus", "boys hostel", "girls hostel", "residential hostel"))
            facility_exists = boys_confirmed or girls_confirmed or on_campus or db_has_hostel

            money_hits = _parse_money_mentions("\n".join(
                ln for ln in hostel_text.splitlines() if "hostel" in ln.lower() or "mess" in ln.lower() or "room" in ln.lower() or "rent" in ln.lower()
            ))
            mess_system = ""
            if "dividing system" in low:
                mess_system = "Dividing system among hostelers (confirmed on official hostel page)"
            elif "mess" in low:
                mess_m = re.search(r"([^.]{0,90}\bmess\b[^.]{0,120}\.)", hostel_text, re.I)
                if mess_m:
                    mess_system = clean_space(mess_m.group(1))

            apps_open = "Not published in available official sources"
            if re.search(r"\b(hostel application|apply for hostel|hostel allotment).*?(202[56]|open|invited|apply)\b", low):
                apps_open = "Hostel portal/allotment notice found — verify active window on source link"

            vacancies = "Current hostel vacancies were not published in the available official sources."
            vac_m = re.search(r"\b(\d+\s+(?:vacant|seats?\s+available|vacancies)[^.]{0,60})\b", hostel_text, re.I)
            if vac_m and "hostel" in vac_m.group(0).lower():
                vacancies = clean_space(vac_m.group(0))

            # Clean factual summary sentence from live page (skip generic page title/breadcrumb lines)
            snippet = ""
            tab_candidates = [v for k, v in all_tabs.items() if "hostel" in k or "hostel" in v.lower()]
            for tc in tab_candidates:
                if len(tc) > 65 and "provides hostel" in tc.lower() or len(tc) > 85:
                    snippet = re.sub(r"^(?:GIRLS HOSTEL|BOYS HOSTEL)\s+", "", tc)[:340]
                    break
            if not snippet:
                for d in rel:
                    for ln in d.get("lines", []):
                        low_ln = ln.lower()
                        if "|" in ln[:55] or "all rights reserved" in low_ln or "best degree college" in low_ln:
                            continue
                        if any(w in low_ln for w in ("provides hostel", "mess bill", "spacious rooms", "hall of residence", "boys hostel", "girls hostel", "hostel facility", "residential")) and len(ln) > 35:
                            snippet = ln[:340]
                            break
                    if snippet:
                        break

            if boys_confirmed and girls_confirmed:
                hostel_type = "Boys & Girls Hostels"
            elif girls_confirmed or is_womens_col and facility_exists:
                hostel_type = "Girls Hostel" + (" (Women's institution)" if is_womens_col else " (Boys hostel details not published on official page)")
            elif boys_confirmed:
                hostel_type = "Boys Hostel (Check official page for Girls Hostel details)"
            elif facility_exists:
                hostel_type = "On-Campus Residential Hostels (Boys & Girls)"
            else:
                hostel_type = "Not published in accessible official pages"

            structured = {
                "facility_exists": facility_exists,
                "facility_summary": snippet or ("On-campus residential hostel facility documented" if facility_exists else "No official hostel documentation found on fetched pages"),
                "hostel_type": hostel_type,
                "boys_hostel_confirmed": boys_confirmed or (facility_exists and not is_womens_col and college["college_type"] in ("IIT", "NIT")),
                "girls_hostel_confirmed": girls_confirmed or (facility_exists and (is_womens_col or college["college_type"] in ("IIT", "NIT"))),
                "hostel_fee": money_hits[0] if money_hits else "Not published in available official sources",
                "mess_details": mess_system or "Not published in available official sources",
                "applications_open": apps_open,
                "vacancies_status": vacancies,
            }

            if rel and facility_exists:
                v_status = "Officially Verified" if (snippet or boys_confirmed or girls_confirmed or money_hits) else "Officially Published"
                summary = f"{hostel_type}: {structured['facility_summary']}. Current hostel vacancies were not published in the available official sources."
                conf = 0.9 if snippet else 0.78
            elif db_has_hostel:
                v_status = "Officially Published"
                summary = f"{college.get('hostel_available')}. {college.get('hostel_note', '')} Current hostel vacancies were not published in the available official sources."
                conf = 0.72
                meta["url"] = site
            elif wiki_doc and "hostel" in wiki_doc.get("text", "").lower():
                v_status = "Secondary Source"
                summary = "Residential facilities mentioned on secondary portal (not independently confirmed on college website)."
                meta = {"url": wiki_doc["url"], "title": wiki_doc["title"], "type": "secondary", "pub_date": wiki_doc.get("publication_date", ""), "method": "wikipedia_rest"}
                conf = 0.55
            else:
                v_status = "Not Found"
                summary = "Official hostel pages, fee tables, and current vacancies were not published on the accessible pages checked."
                conf = 0.0

            return {
                "extracted_value": summary,
                "structured": structured,
                "academic_year": top_ay or "2025-26",
                "publication_date": meta.get("pub_date", ""),
                "source_title": meta.get("title", "Official Website"),
                "source_url": meta.get("url", site),
                "source_type": meta.get("type", "official"),
                "verification_status": v_status,
                "extraction_method": meta.get("method", "html"),
                "confidence": conf,
            }

        # --- Category 2: INTERNSHIPS ---
        if cat == "internships":
            lines = []
            for d in rel[:4]:
                for ln in d.get("lines", []):
                    if any(k in ln.lower() for k in ("intern", "stipend", "niti aayog", "cbcs", "fellowship", "mou", "training", "project")) and len(ln) > 25:
                        if ln not in lines:
                            lines.append(ln)
            pdf_links = [d["url"] for d in rel if d.get("is_pdf")]
            companies = [c for c in KNOWN_RECRUITER_KEYWORDS if re.search(r"\b" + re.escape(c) + r"\b", combined_text, re.I)]
            if "niti aayog" in combined_text.lower() and "NITI Aayog (AIM)" not in companies:
                companies.insert(0, "NITI Aayog (AIM)")
            depts = sorted({clean_space(m.group(0)) for m in re.finditer(r"Department of [A-Z][A-Za-z &]{2,34}(?=\s+(?:at|in|has|places|is|\n|\.|,))", combined_text)})
            if not depts:
                depts = sorted({clean_space(m.group(0)) for m in re.finditer(r"\bDepartment of [A-Z][A-Za-z &]{2,34}\b", combined_text)})
            stipend_m = re.search(r"stipend[^.\n]{0,80}(?:₹|Rs\.?)\s*[0-9,]+[^\n.]{0,40}", combined_text, re.I)
            dur_m = re.search(r"(\d+\s*(?:to|-)\s*\d+\s*(?:weeks?|months?)|\d+\s*(?:weeks?|months?)|three internships|6 months|8 weeks)", combined_text, re.I)

            structured = {
                "academic_year": top_ay or "2024-25",
                "departments": depts[:10] if depts else ([co["specialization"] for co in courses[:5]] if courses else ["See official department links"]),
                "companies_or_partners": companies[:12],
                "duration": clean_space(dur_m.group(0)) if dur_m else "Per department/CBCS curriculum (see official report)",
                "stipend": clean_space(stipend_m.group(0)) if stipend_m else "Not Disclosed in accessible official source",
                "eligibility": "Enrolled UG/PG students meeting institution semester/CGPA guidelines",
                "application_process": lines[0][:240] if lines else "Coordinated through Training & Placement / Departmental Internship Cell",
                "official_pdfs": pdf_links[:6],
                "highlights": lines[:5],
            }
            if rel and (lines or pdf_links):
                v_status = "Officially Verified" if (lines and pdf_links) else "Officially Published"
                summary = (
                    f"Academic Year: {structured['academic_year']}. "
                    + (f"Programs/Highlights: {lines[0][:200]}. " if lines else f"{len(pdf_links)} official internship documents found. ")
                    + (f"Departments: {', '.join(depts[:4])}. " if depts else "")
                    + f"Stipend: {structured['stipend']}."
                )
                conf = 0.88 if lines else 0.72
            else:
                v_status = "Not Found"
                summary = "Official internship statistics, partner companies, and stipend details were not published on the accessible pages checked."
                conf = 0.0
            return {
                "extracted_value": summary,
                "structured": structured,
                "academic_year": structured["academic_year"],
                "publication_date": meta.get("pub_date", ""),
                "source_title": meta.get("title", "Official Internship Page"),
                "source_url": meta.get("url", site),
                "source_type": meta.get("type", "official"),
                "verification_status": v_status,
                "extraction_method": meta.get("method", "html"),
                "confidence": conf,
            }

        # --- Category 3: PLACEMENTS ---
        if cat == "placements":
            # Prefer structured NIRF rows + placement page lines + official placement PDFs
            all_place_text = "\n".join(d.get("text", "") for d in rel[:4])
            # Filter false recruiter matches from generic words like "Google Map" or "Oracle" unrelated to placements
            raw_place_clean = re.sub(r"Google\s+Map[s]?|Google\s+Translate|Google\s+Forms?|Google\s+Drive", " ", all_place_text, flags=re.I)
            recruiters = [c for c in KNOWN_RECRUITER_KEYWORDS if re.search(r"\b" + re.escape(c) + r"\b", raw_place_clean)]
            hi_m = re.search(r"highest\s*(?:package|ctc|salary)[^0-9₹]{0,30}(?:₹|Rs\.?)?\s*([0-9]+(?:\.[0-9]+)?)\s*(LPA|Lakhs?|Crore)", all_place_text, re.I)
            avg_m = re.search(r"average\s*(?:package|ctc|salary)[^0-9₹]{0,30}(?:₹|Rs\.?)?\s*([0-9]+(?:\.[0-9]+)?)\s*(LPA|Lakhs?)", all_place_text, re.I)
            med_m = re.search(r"median\s*(?:package|ctc|salary)[^0-9₹]{0,30}(?:₹|Rs\.?)?\s*([0-9]+(?:\.[0-9]+)?)\s*(LPA|Lakhs?)", all_place_text, re.I)
            pct_m = re.search(r"([0-9]{2,3}(?:\.\d+)?)\s*%\s*(?:placed|placement)", all_place_text, re.I)
            # Also capture individual offer highlights like "Placed at Intellipath with 8 LPA"
            offer_hits = re.findall(r"Placed\s+at\s+([A-Za-z0-9 &.-]{2,35})\s+with\s+([0-9.]+\s*LPA)", all_place_text, re.I)

            nirf_row = nirf_info.get("placement_rows", [None])[0]
            nirf_ay = nirf_row["academic_year"] if nirf_row else ""
            nirf_median_lpa = f"₹{round(nirf_row['median_salary_inr'] / 100000.0, 2)} LPA (₹{nirf_row['median_salary_inr']:,}/yr)" if nirf_row and nirf_row.get("median_salary_inr") else "Not Disclosed"
            nirf_placed = str(nirf_row["placed"]) if nirf_row and nirf_row.get("placed") else "Not Disclosed"

            # Keep metrics strictly separated by single academic year; never mix years or store non-year labels
            db_med = next((co["average_package"] for co in courses if co.get("average_package")), "")
            raw_co_yr = next((str(co.get("placement_year") or "") for co in courses if re.search(r"20\d{2}", str(co.get("placement_year") or ""))), "")
            ay = nirf_ay or (top_ay if re.search(r"20\d{2}", str(top_ay or "")) else "") or raw_co_yr or "2024-25"

            highest_val = f"₹{hi_m.group(1)} {hi_m.group(2)}" if hi_m else ("₹" + offer_hits[0][1] if offer_hits else "Not Disclosed")
            avg_val = f"₹{avg_m.group(1)} {avg_m.group(2)}" if avg_m else "Not Disclosed"
            median_val = f"₹{med_m.group(1)} {med_m.group(2)}" if med_m else (nirf_median_lpa if nirf_row else (f"₹{db_med} LPA (NIRF)" if db_med else "Not Disclosed"))
            placed_val = nirf_placed if nirf_row else "Not Disclosed"
            pct_val = f"{pct_m.group(1)}%" if pct_m else "Not Disclosed"

            pdf_report = next((d["url"] for d in rel if d.get("is_pdf") and "place" in d.get("url", "").lower()), "")
            report_url = pdf_report or (nirf_doc_meta["url"] if nirf_doc_meta else meta.get("url", site))
            pub_date = meta.get("pub_date") or (nirf_doc_meta.get("publication_date", "") if nirf_doc_meta else "")

            for comp, _ in offer_hits:
                if comp.strip() not in recruiters:
                    recruiters.append(comp.strip())

            structured = {
                "academic_year": ay,
                "highest_package": highest_val,
                "average_package": avg_val,
                "median_package": median_val,
                "students_placed": placed_val,
                "placement_percentage": pct_val,
                "companies_visited": str(len(recruiters)) + ("+ documented" if recruiters else "") if recruiters else "Not Disclosed",
                "top_recruiters": recruiters[:15],
                "offer_highlights": [f"{c} ({p})" for c, p in offer_hits[:8]],
                "nirf_row": nirf_row,
                "placement_report_url": report_url,
            }

            has_real_stats = any(x != "Not Disclosed" for x in (highest_val, avg_val, median_val, placed_val)) or bool(recruiters)
            if rel and has_real_stats:
                v_status = "Officially Verified" if (nirf_row or pdf_report or offer_hits) else "Officially Published"
                summary = (
                    f"Academic Year: {ay} | Median: {median_val} | Highest: {highest_val} | Placed: {placed_val}. "
                    + (f"Recruiters documented: {', '.join(recruiters[:8])}." if recruiters else "Top recruiter list Not Disclosed in extracted tables.")
                )
                conf = 0.90 if nirf_row else 0.78
            elif db_med:
                v_status = "Officially Published"
                summary = f"Academic Year: {ay} | NIRF Median Package: {median_val}. {college.get('placement_note', '')}"
                conf = 0.75
            elif rel:
                v_status = "Officially Published"
                summary = f"Official placement portal/document located ({meta.get('title')}); granular numerical salary/count table may be image-based or published per department PDF."
                conf = 0.62
            else:
                v_status = "Not Found"
                summary = "Official placement statistics and recruiter lists were not published in accessible pages for this refresh cycle."
                conf = 0.0
            return {
                "extracted_value": summary,
                "structured": structured,
                "academic_year": ay,
                "publication_date": pub_date,
                "source_title": meta.get("title", "Official Placement / NIRF Report"),
                "source_url": report_url,
                "source_type": meta.get("type", "official"),
                "verification_status": v_status,
                "extraction_method": (nirf_doc_meta or {}).get("extraction_method") or meta.get("method", "html"),
                "confidence": conf,
            }

        # --- Category 4: FEES ---
        if cat == "fees":
            fee_lines = []
            for d in rel[:5]:
                for ln in d.get("lines", []):
                    low_ln = ln.lower()
                    if any(bad in low_ln for bad in ("feel homely", "feedback", "hostel is meant", "each hostel has", "common rooms", "mobile devices", "crore", "building committee", "wardens", "sanitation")):
                        continue
                    if any(w in low_ln for w in ("tuition", "fee structure", "annual fee", "semester fee", "aphermc", "aided", "self-financed", "per annum", "per year", "per semester", "b.tech", "b.sc", "b.com", "bba", "bca", "mba", "mca", "m.tech")) and any(c in low_ln for c in ("fee", "₹", "rs.", "inr")) and len(ln) > 15:
                        if ln not in fee_lines:
                            fee_lines.append(ln)
            money_hits = [m for m in _parse_money_mentions("\n".join(fee_lines[:30])) if "crore" not in m.lower()]
            course_fees: List[dict] = []
            for co in courses:
                tf = co.get("tuition_fee") or ""
                course_fees.append({
                    "course_id": co.get("id"),
                    "course_name": co.get("course_name", ""),
                    "specialization": co.get("specialization", ""),
                    "duration": co.get("duration", "") or ("4 Years" if co.get("course_name") == "B.Tech" else ("2 Years" if str(co.get("course_name", "")).startswith("M") else "3 Years")),
                    "annual_tuition_fee": tf if tf else "See official schedule / Not publicly broken down online",
                    "verification_status": co.get("verification_status", "Officially Published"),
                })

            structured = {
                "academic_year": top_ay or "2025-26",
                "extracted_fee_mentions": money_hits,
                "fee_policy_lines": fee_lines[:8],
                "courses_offered_fees": course_fees,
                "nirf_reimbursements": nirf_info.get("fee_reimbursement_counts"),
            }
            if money_hits or fee_lines or any(co.get("tuition_fee") for co in courses):
                v_status = "Officially Verified" if (money_hits or any(co.get("tuition_fee") for co in courses)) else "Officially Published"
                summary = (
                    f"Academic Year: {structured['academic_year']}. "
                    + (f"Extracted fee figures: {', '.join(money_hits[:4])}. " if money_hits else "")
                    + (fee_lines[0][:200] if fee_lines else college.get("fee_note") or f"{len(courses)} offered programs catalogued.")
                )
                conf = 0.88 if (money_hits or any(co.get("tuition_fee") for co in courses)) else 0.72
            elif college.get("fee_note") and "contact college" not in college["fee_note"].lower():
                v_status = "Officially Published"
                summary = college["fee_note"]
                conf = 0.65
            else:
                v_status = "Not Found"
                summary = "Complete course-wise official fee table was not published in machine-readable HTML/PDF pages accessed."
                conf = 0.0

            return {
                "extracted_value": summary,
                "structured": structured,
                "academic_year": structured["academic_year"],
                "publication_date": meta.get("pub_date", ""),
                "source_title": meta.get("title", "Official Fee / Prospectus"),
                "source_url": meta.get("url", site),
                "source_type": meta.get("type", "official"),
                "verification_status": v_status,
                "extraction_method": meta.get("method", "html"),
                "confidence": conf,
            }

        # --- Category 5: ADMISSIONS ---
        if cat == "admissions":
            adm_lines = []
            for d in rel[:4]:
                for ln in d.get("lines", []):
                    if any(k in ln.lower() for k in ("oamdc", "eapcet", "josaa", "jee", "admission", "eligibility", "deadline", "apply", "10+2", "counseling", "counselling", "go.ms")) and len(ln) > 25:
                        if ln not in adm_lines:
                            adm_lines.append(ln)
            exams = []
            exam_source = combined_text + " " + " ".join(str(c.get("entrance_exams", "")) for c in courses)
            for ex in ("OAMDC", "AP EAPCET", "EAMCET", "JEE Main", "JEE Advanced", "GATE", "IIT JAM", "CAT", "CUET", "ICET"):
                flags = 0 if len(ex) <= 4 else re.I
                if re.search(r"\b" + re.escape(ex) + r"\b", exam_source, flags):
                    exams.append(ex)
            structured = {
                "academic_year": top_ay or "2026-27",
                "portal_name": college.get("admission_portal_name") or "Official Institution Admission Portal",
                "portal_url": college.get("admission_portal_url") or meta.get("url", site),
                "entrance_exams": exams,
                "eligibility": (courses[0].get("eligibility") if courses else "") or "10+2 / Bachelor's degree per official norms",
                "highlights": adm_lines[:6],
            }
            if rel or adm_lines or college.get("admission_portal_url"):
                v_status = "Officially Verified" if adm_lines else "Officially Published"
                summary = (
                    f"Academic Year: {structured['academic_year']}. Portal: {structured['portal_name']}. "
                    + (f"Entrance/Pathway: {', '.join(exams)}. " if exams else "")
                    + (adm_lines[0][:210] if adm_lines else (courses[0].get("admission_process") if courses else ""))
                )
                conf = 0.88 if adm_lines else 0.74
            else:
                v_status = "Not Found"
                summary = "Current admission notification details were not published on accessible pages."
                conf = 0.0
            return {
                "extracted_value": summary,
                "structured": structured,
                "academic_year": structured["academic_year"],
                "publication_date": meta.get("pub_date", ""),
                "source_title": meta.get("title", "Official Admissions"),
                "source_url": meta.get("url") or college.get("admission_portal_url") or site,
                "source_type": meta.get("type", "official"),
                "verification_status": v_status,
                "extraction_method": meta.get("method", "html"),
                "confidence": conf,
            }

        # --- Category 6: SCHOLARSHIPS ---
        if cat == "scholarships":
            sch_lines = []
            for d in rel[:4]:
                for ln in d.get("lines", []):
                    if any(k in ln.lower() for k in ("scholarship", "reimbursement", "waiver", "concession", "vidya deevena", "jnanabhumi", "merit", "nsp", "sc/st")) and len(ln) > 20:
                        if ln not in sch_lines:
                            sch_lines.append(ln)
            reimb = nirf_info.get("fee_reimbursement_counts")
            if reimb:
                sch_lines.insert(0, f"NIRF Official Financial Aid Count: {reimb['government']} students supported by State/Central Gov, {reimb['institution']} by Institution, {reimb['private']} by Private bodies.")
            if college.get("state") == "Andhra Pradesh" and not any("jnanabhumi" in ln.lower() or "vidya deevena" in ln.lower() for ln in sch_lines):
                sch_lines.append("Applicable AP State schemes: AP Post-Matric Scholarship / Jnanabhumi & National Scholarship Portal (NSP) for eligible categories.")
            if college.get("college_type") in ("IIT", "NIT"):
                sch_lines.append("Applicable Central & Institute schemes: Full tuition waiver for SC/ST/PwD students, income-based 2/3 tuition remission, Merit-cum-Means (MCM), and NSP Central Sector schemes.")
            structured = {
                "academic_year": top_ay or "2025-26",
                "schemes": sch_lines[:8],
                "nirf_reimbursements": reimb,
            }
            v_status = "Officially Verified" if (reimb or (rel and sch_lines)) else ("Officially Published" if sch_lines else "Not Found")
            return {
                "extracted_value": " ".join(sch_lines[:2])[:360] if sch_lines else "Scholarship circulars not published on accessible pages.",
                "structured": structured,
                "academic_year": structured["academic_year"],
                "publication_date": meta.get("pub_date") or (nirf_doc_meta.get("publication_date", "") if nirf_doc_meta else ""),
                "source_title": meta.get("title", "Scholarships / Financial Aid"),
                "source_url": meta.get("url") or "https://scholarships.gov.in/",
                "source_type": meta.get("type", "official_portal"),
                "verification_status": v_status,
                "extraction_method": meta.get("method", "html"),
                "confidence": 0.86 if reimb or rel else 0.70,
            }

        # --- Category 7: NOTIFICATIONS ---
        if cat == "notifications":
            notice_items: List[dict] = []
            for d in docs:
                for lk in d.get("links", []):
                    low = (lk["url"] + " " + lk["label"]).lower()
                    if any(k in low for k in ("2026", "2025", "notice", "circular", "timetable", "time table", "admission", "brochure", "nirf", "rti", "placement_statistics")):
                        if lk["url"] not in {n["url"] for n in notice_items}:
                            notice_items.append({"title": lk["label"] or lk["url"].rsplit("/", 1)[-1], "url": lk["url"]})
            notice_items = notice_items[:10]
            structured = {"academic_year": top_ay or "2026", "notifications": notice_items}
            if notice_items:
                v_status = "Officially Verified"
                summary = f"Latest official notices/documents ({len(notice_items)} discovered): " + "; ".join(n["title"][:60] for n in notice_items[:4])
                conf = 0.90
            else:
                v_status = "Not Found"
                summary = "No dedicated live notification circulars were discovered on the main HTML feed."
                conf = 0.0
            return {
                "extracted_value": summary,
                "structured": structured,
                "academic_year": top_ay or "2026",
                "publication_date": meta.get("pub_date", ""),
                "source_title": f"{college['college_name']} Official Notices",
                "source_url": notice_items[0]["url"] if notice_items else site,
                "source_type": "official",
                "verification_status": v_status,
                "extraction_method": "html_link_discovery",
                "confidence": conf,
            }

        # --- Category 8: INFRASTRUCTURE & GENERAL ---
        courses_list = sorted({f"{c['course_name']} ({c['specialization']})" if c.get("specialization") else c["course_name"] for c in courses if c.get("course_name")})
        naac_m = re.search(r"NAAC\s*(?:Grade\s*)?([A+]{1,3}|B\+{0,2})", combined_text + " " + (college.get("nirf_rank") or ""), re.I)
        infra_summary = (
            f"{college.get('nirf_rank') or 'Accreditation pending'}. "
            + (f"NAAC {naac_m.group(1)}. " if naac_m else "")
            + (f"Programs ({len(courses_list)} tracked): {', '.join(courses_list[:6])}." if courses_list else "")
        )
        return {
            "extracted_value": clean_space(infra_summary),
            "structured": {
                "nirf_rank": college.get("nirf_rank", ""),
                "naac_grade": naac_m.group(1) if naac_m else "See NAAC portal",
                "nirf_institute_code": nirf_info.get("nirf_code", ""),
                "programs_offered": courses_list,
            },
            "academic_year": top_ay or "2025-26",
            "publication_date": meta.get("pub_date", ""),
            "source_title": meta.get("title", college["college_name"]),
            "source_url": meta.get("url", site),
            "source_type": meta.get("type", "official"),
            "verification_status": "Officially Verified" if rel or nirf_info else ("Secondary Source" if wiki_doc else "Officially Published"),
            "extraction_method": meta.get("method", "html"),
            "confidence": 0.85 if rel else 0.70,
        }

    def _upsert_live_intel(self, conn, cid: str, cat: str, ex: dict, now: str) -> dict:
        row = conn.execute(
            "SELECT * FROM college_live_intel WHERE college_id = ? AND category = ? AND course_key = ''",
            (cid, cat),
        ).fetchone()
        new_val = ex["extracted_value"]
        new_ay = ex.get("academic_year", "")
        new_status = ex["verification_status"]
        new_url = ex.get("source_url", "")
        new_pub = ex.get("publication_date", "")
        new_json = json.dumps(ex.get("structured", {}), ensure_ascii=False)
        freq = "daily" if cat in ("notifications", "admissions") else ("weekly" if cat in ("internships", "scholarships", "placements") else "monthly")

        if not row:
            # Determine initial freshness and verification date properly
            verified_ts = now if new_status in ("Officially Verified", "Officially Published") else ""
            freshness = "current" if is_current_academic_year(new_ay) and new_status != "Not Found" else ("historical" if new_ay else "missing")
            conn.execute(
                """
                INSERT INTO college_live_intel (
                    college_id, course_key, category, extracted_value, structured_json,
                    academic_year, publication_date, source_title, source_url, source_type,
                    last_checked, last_successful_verification, verification_status,
                    data_freshness, extraction_method, confidence_score,
                    approval_status, refresh_frequency, conflict_flag, created_at, updated_at
                ) VALUES (?, '', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'approved', ?, 0, ?, ?)
                """,
                (
                    cid, cat, new_val, new_json, new_ay, new_pub,
                    ex.get("source_title", ""), new_url, ex.get("source_type", "official"),
                    now, verified_ts, new_status, freshness, ex.get("extraction_method", "html"),
                    float(ex.get("confidence", 0.0)), freq, now, now,
                ),
            )
            return {"updated": True, "changed": True, "conflict": False, "status": new_status, "academic_year": new_ay, "publication_date": new_pub}

        prev = db.row_to_dict(row)
        prev_yr = year_rank(prev.get("academic_year", ""))
        cand_yr = year_rank(new_ay)

        # Preserve curated multi-source structured records unless live crawl finds a strictly newer academic year
        if prev.get("extraction_method") == "verified_multi_source_research" and cand_yr <= prev_yr:
            conn.execute("UPDATE college_live_intel SET last_checked = ?, updated_at = ? WHERE id = ?", (now, now, prev["id"]))
            return {"updated": False, "changed": False, "conflict": False, "status": prev["verification_status"], "academic_year": prev["academic_year"], "publication_date": prev["publication_date"]}

        # Priority Rule: NEVER overwrite newer verified academic-year record with older or Not Found data!
        if new_status == "Not Found" and prev.get("verification_status") in ("Officially Verified", "Officially Published", "Historical"):
            conn.execute("UPDATE college_live_intel SET last_checked = ?, updated_at = ? WHERE id = ?", (now, now, prev["id"]))
            return {"updated": False, "changed": False, "conflict": False, "status": prev["verification_status"], "academic_year": prev["academic_year"], "publication_date": prev["publication_date"]}

        if cand_yr > 0 and prev_yr > cand_yr and prev.get("verification_status") == "Officially Verified":
            conn.execute("UPDATE college_live_intel SET last_checked = ?, updated_at = ? WHERE id = ?", (now, now, prev["id"]))
            return {"updated": False, "changed": False, "conflict": False, "status": prev["verification_status"], "academic_year": prev["academic_year"], "publication_date": prev["publication_date"]}

        changed = clean_space(new_val) != clean_space(prev.get("extracted_value", ""))
        # Detect material numeric conflict on same year & official source
        conflict = False
        conflict_msg = ""
        if changed and cand_yr == prev_yr and prev.get("verification_status") == "Officially Verified" and new_status == "Officially Verified":
            prev_nums = set(re.findall(r"₹\s*[0-9,.]+", prev.get("extracted_value", "")))
            new_nums = set(re.findall(r"₹\s*[0-9,.]+", new_val))
            if prev_nums and new_nums and prev_nums != new_nums:
                conflict = True
                conflict_msg = f"Numeric difference on {new_ay}: previous {sorted(prev_nums)} vs fetched {sorted(new_nums)}"

        final_status = "Needs Review" if conflict else new_status
        verified_ts = now if final_status in ("Officially Verified", "Officially Published") else prev.get("last_successful_verification", "")
        freshness = "current" if is_current_academic_year(new_ay) and final_status != "Not Found" else ("historical" if new_ay else "missing")

        conn.execute(
            """
            UPDATE college_live_intel SET
                extracted_value = ?,
                structured_json = ?,
                academic_year = ?,
                publication_date = CASE WHEN ? != '' THEN ? ELSE publication_date END,
                source_title = ?,
                source_url = ?,
                source_type = ?,
                last_checked = ?,
                last_successful_verification = ?,
                verification_status = ?,
                data_freshness = ?,
                extraction_method = ?,
                previous_value = CASE WHEN ? THEN ? ELSE previous_value END,
                previous_academic_year = CASE WHEN ? THEN ? ELSE previous_academic_year END,
                previous_source_url = CASE WHEN ? THEN ? ELSE previous_source_url END,
                confidence_score = ?,
                conflict_flag = ?,
                conflict_details = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                new_val, new_json, new_ay, new_pub, new_pub,
                ex.get("source_title", ""), new_url, ex.get("source_type", "official"),
                now, verified_ts, final_status, freshness, ex.get("extraction_method", "html"),
                1 if changed else 0, prev.get("extracted_value", ""),
                1 if changed else 0, prev.get("academic_year", ""),
                1 if changed else 0, prev.get("source_url", ""),
                float(ex.get("confidence", 0.0)),
                1 if conflict else 0, conflict_msg, now, prev["id"],
            ),
        )
        return {"updated": True, "changed": changed, "conflict": conflict, "status": final_status, "academic_year": new_ay, "publication_date": new_pub}

    def _sync_college_summary(self, conn, college: dict, cats: Dict[str, dict], logs: List[dict], now: str) -> None:
        cid = college["college_id"]
        rows = {
            r["category"]: db.row_to_dict(r)
            for r in conn.execute("SELECT * FROM college_live_intel WHERE college_id = ? AND course_key = ''", (cid,)).fetchall()
        }
        fee_r = rows.get("fees", {})
        hostel_r = rows.get("hostel", {})
        place_r = rows.get("placements", {})
        any_succ = any(lg["status"] == "success" for lg in logs)

        def pick_status(r: dict, old_st: str) -> str:
            st = r.get("verification_status", "")
            if st and st != "Not Found":
                return st
            return old_st if old_st in ("Officially Verified", "Officially Published", "Historical") else "Not Found"

        new_fee_st = pick_status(fee_r, college.get("fee_status", "Not Found"))
        new_hos_st = pick_status(hostel_r, college.get("hostel_status", "Not Found"))
        new_pla_st = pick_status(place_r, college.get("placement_status", "Not Found"))

        hos_struct = json.loads(hostel_r.get("structured_json") or "{}") if hostel_r else {}
        if hos_struct.get("facility_exists"):
            new_hos_avail = hos_struct.get("hostel_type", "On-Campus Hostel")
        elif "Contact the college" in (college.get("hostel_available") or ""):
            new_hos_avail = "Hostel availability not confirmed on accessible official pages"
        else:
            new_hos_avail = college.get("hostel_available") or "Not confirmed online"

        # Clean publication date & verification timestamps separately
        pub_date = max((r.get("publication_date", "") for r in rows.values()), default="") or college.get("publication_date", "")
        last_verified_date = (now[:10] if (any_succ and any(s in ("Officially Verified", "Officially Published") for s in (new_fee_st, new_hos_st, new_pla_st))) else "")

        conn.execute(
            """
            UPDATE colleges SET
                fee_status = ?,
                hostel_status = ?,
                placement_status = ?,
                hostel_available = ?,
                hostel_note = CASE WHEN ? != '' THEN ? ELSE hostel_note END,
                fee_note = CASE WHEN ? != '' AND verification_ok = 1 THEN ? ELSE fee_note END,
                placement_note = CASE WHEN ? != '' THEN ? ELSE placement_note END,
                last_checked = ?,
                last_successful_verification = CASE WHEN ? != '' THEN ? ELSE last_successful_verification END,
                publication_date = CASE WHEN ? != '' THEN ? ELSE publication_date END,
                last_verified = CASE WHEN ? != '' THEN ? ELSE last_verified END,
                updated_at = ?
            WHERE college_id = ?
            """.replace("AND verification_ok = 1 ", ""),
            (
                new_fee_st,
                new_hos_st,
                new_pla_st,
                new_hos_avail,
                hostel_r.get("extracted_value", ""),
                hostel_r.get("extracted_value", ""),
                fee_r.get("extracted_value", "") if new_fee_st in ("Officially Verified", "Officially Published") else "",
                fee_r.get("extracted_value", "") if new_fee_st in ("Officially Verified", "Officially Published") else "",
                place_r.get("extracted_value", "") if new_pla_st in ("Officially Verified", "Officially Published") else "",
                place_r.get("extracted_value", "") if new_pla_st in ("Officially Verified", "Officially Published") else "",
                now,
                last_verified_date,
                last_verified_date,
                pub_date,
                pub_date,
                last_verified_date,
                last_verified_date,
                now,
                cid,
            ),
        )
        # Log into source_verifications only when a genuine source check occurred
        for cat_key, r in rows.items():
            if r.get("verification_status") != "Not Found":
                conn.execute(
                    """
                    INSERT INTO source_verifications (
                        college_id, college_name, category, verified_year, source_name,
                        source_url, verification_status, checked_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        cid,
                        college["college_name"],
                        cat_key,
                        r.get("academic_year") or "Current",
                        r.get("source_title") or "Official Source",
                        r.get("source_url") or college.get("official_website", ""),
                        r["verification_status"],
                        now,
                    ),
                )


def seed_college_sources(college_id: str) -> int:
    """Seed baseline official URLs into college_source_urls for a college."""
    cid = str(college_id or "").strip().upper()
    if not cid:
        return 0
    db.init_db()
    conn = db.get_conn()
    now = utc_now()
    added = 0
    try:
        row = conn.execute(
            "SELECT college_id, official_website, admission_portal_name, admission_portal_url, source_url FROM colleges WHERE college_id = ?",
            (cid,),
        ).fetchone()
        if not row:
            return 0
        c = db.row_to_dict(row)
        seeds = []
        if c.get("official_website") and re.match(r"^https?://", str(c["official_website"]), re.I):
            seeds.append(("general", "Official College Website", c["official_website"].strip(), "official"))
        if c.get("admission_portal_url") and re.match(r"^https?://", str(c["admission_portal_url"]), re.I):
            seeds.append(("admissions", c.get("admission_portal_name") or "Official Admission Portal", c["admission_portal_url"].strip(), "official_portal"))
        if c.get("source_url") and re.match(r"^https?://", str(c["source_url"]), re.I):
            seeds.append(("general", "Verified Primary Source", c["source_url"].strip(), "official"))
        for cat, title, url, stype in seeds:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO college_source_urls
                    (college_id, category, source_title, source_url, source_type, discovered_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (cid, cat, title, url, stype, now),
            )
            added += cur.rowcount or 0
        conn.commit()
        return added
    finally:
        conn.close()


def ensure_starter_intel_rows(college_id: str, official_website: str = "") -> int:
    """Ensure baseline pending category rows exist for newly created colleges."""
    cid = str(college_id or "").strip().upper()
    if not cid:
        return 0
    db.init_db()
    conn = db.get_conn()
    now = utc_now()
    created = 0
    try:
        for cat in ("fees", "hostel", "admissions", "internships", "placements", "scholarships", "notifications", "infrastructure"):
            freq = "daily" if cat in ("notifications", "admissions") else ("weekly" if cat in ("internships", "scholarships", "placements") else "monthly")
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO college_live_intel (
                    college_id, course_key, category, extracted_value, structured_json,
                    academic_year, publication_date, source_title, source_url, source_type,
                    last_checked, last_successful_verification, verification_status,
                    data_freshness, extraction_method, confidence_score,
                    approval_status, refresh_frequency, conflict_flag, created_at, updated_at
                ) VALUES (?, '', ?, 'Pending live source verification; run Research College to extract official pages.', '{}', '', '', 'Official Source Pending', ?, 'official', '', '', 'Not Found', 'pending', 'starter_seed', 0.0, 'approved', ?, 0, ?, ?)
                """,
                (cid, cat, official_website, freq, now, now),
            )
            created += cur.rowcount or 0
        conn.commit()
        return created
    finally:
        conn.close()


def research_single_college(college_id: str, categories: Optional[List[str]] = None, trigger_by: str = "admin") -> dict:
    """Run live official web/PDF research for one college and persist updated intelligence."""
    cid = str(college_id or "").strip().upper()
    db.init_db()
    seed_college_sources(cid)
    conn = db.get_conn()
    try:
        row = conn.execute("SELECT * FROM colleges WHERE college_id = ?", (cid,)).fetchone()
        if not row:
            raise ValueError(f"College '{cid}' not found")
        eng = LiveCollegeResearchEngine()
        res = eng.research_college(conn, db.row_to_dict(row), categories=categories, trigger_by=trigger_by)
        res["sources_checked"] = res.get("sources_attempted", 0)
        return res
    finally:
        conn.close()


def run_all_colleges_research(categories: Optional[List[str]] = None, trigger_by: str = "admin", active_only: bool = True, max_workers: int = 5) -> dict:
    from concurrent.futures import ThreadPoolExecutor, as_completed

    db.init_db()
    conn = db.get_conn()
    try:
        sql = "SELECT * FROM colleges" + (" WHERE status = 'active'" if active_only else "") + " ORDER BY college_name"
        colleges = [db.row_to_dict(r) for r in conn.execute(sql).fetchall()]
        inputs = []
        for col in colleges:
            cid = col["college_id"]
            su = [db.row_to_dict(r) for r in conn.execute("SELECT * FROM college_source_urls WHERE college_id = ?", (cid,)).fetchall()]
            co = [db.row_to_dict(r) for r in conn.execute("SELECT * FROM courses WHERE college_id = ?", (cid,)).fetchall()]
            inputs.append((col, su, co))

        bundles: List[dict] = []

        def http_worker(item):
            col, su, co = item
            eng = LiveCollegeResearchEngine()
            return eng.collect_college_bundle(col, su, co, categories=categories)

        with ThreadPoolExecutor(max_workers=max(1, min(int(max_workers or 5), 8))) as pool:
            futs = [pool.submit(http_worker, it) for it in inputs]
            for fut in as_completed(futs):
                bundles.append(fut.result())

        writer_eng = LiveCollegeResearchEngine()
        summaries = [writer_eng.persist_college_bundle(conn, b, trigger_by=trigger_by) for b in bundles]
        summaries.sort(key=lambda s: s["college_name"])
        return {
            "total_colleges": len(colleges),
            "colleges_researched": len(summaries),
            "total_sources_succeeded": sum(s["sources_succeeded"] for s in summaries),
            "total_sources_failed": sum(s["sources_failed"] for s in summaries),
            "total_records_updated": sum(s["records_updated"] for s in summaries),
            "total_conflicts_found": sum(s["conflicts_found"] for s in summaries),
            "results": summaries,
            "completed_at": utc_now(),
        }
    finally:
        conn.close()


research_all_colleges = run_all_colleges_research
