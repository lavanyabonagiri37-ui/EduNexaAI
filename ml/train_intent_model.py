"""
EduNexaAI Advanced Bilingual Intent Classification & Evaluation Pipeline.

Features:
  - Unicode NFKC + English/Telugu/Tenglish domain preprocessing with institution/city abstraction
  - Exact deduplication and group-aware StratifiedGroupKFold split (Train / Validation / Untouched Test)
  - 5-model comparison on identical untouched test split:
      1. TF-IDF + LogisticRegression (C tuned on Validation)
      2. TF-IDF + Calibrated LinearSVC (C tuned on Validation)
      3. TF-IDF + ComplementNB (alpha tuned on Validation)
      4. TF-IDF + RandomForestClassifier
      5. TF-IDF + TruncatedSVD + HistGradientBoostingClassifier
  - Validation-calibrated confidence thresholds (High / Medium / Low / Unknown)
  - Publication-ready Matplotlib charts (PNG + SVG) saved under ml/artifacts/charts/
  - Versioned snapshot archive under ml/artifacts/versions/<version_id>/ for rollback

Saves active artifacts:
  - ml/artifacts/intent_model.joblib
  - ml/artifacts/intent_labels.json
  - ml/artifacts/evaluation_report.json
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import sys
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "data" / "intent_training_dataset.json"
KAGGLE_PATH = ROOT / "data" / "kaggle_intents.json"
ARTIFACTS_DIR = ROOT / "ml" / "artifacts"
CHARTS_DIR = ARTIFACTS_DIR / "charts"
VERSIONS_DIR = ARTIFACTS_DIR / "versions"
DB_PATH = ROOT / "data" / "edunexa.db"
os.environ.setdefault("MPLCONFIGDIR", str(ARTIFACTS_DIR / ".mplconfig"))

import joblib
import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.decomposition import TruncatedSVD
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    precision_recall_fscore_support,
)
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.naive_bayes import ComplementNB
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.svm import LinearSVC

sys.path.insert(0, str(ROOT / "ml"))
from download_kaggle_dataset import load_and_map_kaggle_intents  # noqa: E402

COLLEGE_PATTERNS = [
    r"\bkbn\s*college\b", r"\bkbn\b", r"\bandhra\s+loyola(?:\s+college)?\b",
    r"\bmaris\s+stella(?:\s+college)?\b", r"\bpb\s*siddhartha(?:\s+college)?\b",
    r"\bsrr\s*(?:and|&)\s*cvr(?:\s+(?:govt|government)\s+degree\s+college)?\b",
    r"\bnalanda(?:\s+degree\s+college)?\b", r"\bsiddhartha\s+mahila(?:\s+kalasala)?\b",
    r"\baditya\s+degree(?:\s+college)?\b", r"\bsarada(?:\s+college)?\b",
    r"\btriveni(?:\s+mahila)?(?:\s+degree\s+college)?\b",
    r"\biit\s*(?:madras|bombay|delhi|kanpur|kharagpur)\b",
    r"\bnit\s*(?:warangal|trichy|tiruchirappalli|rourkela|surathkal|calicut)\b",
    r"\b(?:iitm|iitb|iitd|iitk|iitkgp|nitw|nitt|nitrkl|nitk|nitc|sdmsmk|kakaraparti)\b",
]
CITY_PATTERNS = [
    r"\bvijayawada\b", r"\bwarangal\b", r"\bchennai\b", r"\bmumbai\b",
    r"\bnew\s+delhi\b", r"\bdelhi\b", r"\bkanpur\b", r"\bkharagpur\b",
    r"\btiruchirappalli\b", r"\btrichy\b", r"\brourkela\b", r"\bsurathkal\b",
    r"\bmangaluru\b", r"\bcalicut\b", r"\bkozhikode\b", r"\bandhra\s+pradesh\b",
    r"\btelangana\b", r"\bntr\s+district\b", r"\bvja\b",
]
TYPO_SYNONYMS: List[Tuple[str, str]] = [
    (r"\b(?:hostal|hstls|hostels)\b", "hostel"),
    (r"\b(?:fess|tution)\b", "fee"),
    (r"\b(?:scolarship|scolarships|scholarshps)\b", "scholarship"),
    (r"\b(?:placment|placments|plcmnts)\b", "placement"),
    (r"\b(?:intrnship|intrnships)\b", "internship"),
    (r"\b(?:eligibilty|elgblty)\b", "eligibility"),
    (r"\b(?:admision|admisson)\b", "admission"),
    (r"\b(?:colges|colg|clg)\b", "college"),
    (r"\b(?:engneering|enginering|engg)\b", "engineering"),
    (r"\b(?:cources|courss)\b", "courses"),
    (r"\b(?:universty|universities|univ)\b", "university"),
    (r"\b(?:alotment)\b", "allotment"),
    (r"\b(?:concesion)\b", "concession"),
    (r"\b(?:entrnce)\b", "entrance"),
    (r"\b(?:dedline|dedlines)\b", "deadline"),
    (r"\b(?:comapre)\b", "compare"),
    (r"\b(?:carrer)\b", "career"),
    (r"\b(?:unda|undi|unnaya)\b", "available"),
    (r"\b(?:entha|enta)\b", "how much"),
    (r"\b(?:emunnayi|emunnay|enti)\b", "what are"),
    (r"\bcheppandi\b", "tell me"),
    (r"\bchupinchu\b", "show"),
]
TELUGU_ANCHORS: List[Tuple[str, str]] = [
    (r"హాస్టల్|వసతి|మెస్", "hostel"),
    (r"ఫీజులు|ఫీజు|ట్యూషన్|ఖర్చు", "fees"),
    (r"ప్లేస్‌మెంట్స్|ప్లేస్మెంట్|ఉద్యోగాలు|ప్యాకేజీ", "placement"),
    (r"కంపెనీలు|రిక్రూటర్ల|రిక్రూటింగ్", "companies recruit"),
    (r"ఇంటర్న్‌షిప్|ఇంటర్న్షిప్|స్టైపెండ్", "internship"),
    (r"స్కాలర్‌షిప్|ఉపకార|విద్యా\s*దీవెన|రీయింబర్స్‌మెంట్", "scholarship"),
    (r"అడ్మిషన్|ప్రవేశ\s*ప్రక్రియ|దరఖాస్తు|సర్టిఫికెట్లు", "admission"),
    (r"అర్హత|కనీస\s*మార్కులు", "eligibility"),
    (r"జేఈఈ|ఈఏపీసెట్|గేట్|జామ్|ప్రవేశ\s*పరీక్ష", "entrance exam"),
    (r"గడువులు|చివరి\s*తేదీ|నోటిఫికేషన్లు|షెడ్యూల్", "deadline notification"),
    (r"పోల్చండి|పోలిక|మధ్య\s*తేడా", "compare"),
    (r"ఎక్కడ|చిరునామా|జిల్లా", "location address"),
    (r"దగ్గరలోని|సమీపంలోని|సమీప|దగ్గర", "nearby"),
    (r"ఎన్ఐఆర్ఎఫ్|నాక్|ర్యాంకింగ్|ర్యాంకు|ర్యాంక్", "nirf ranking"),
    (r"కటాఫ్|అలాట్‌మెంట్|సీటు\s*అలాట్‌మెంట్", "cutoff allotment"),
    (r"రాయితీ|మినహాయింపు|రద్దు", "fee waiver remission"),
    (r"లైబ్రరీ|ల్యాబ్|సదుపాయాలు|మౌలిక|అధ్యాపకుల", "facilities infrastructure faculty"),
    (r"కెరీర్|భవిష్యత్తు|మార్గదర్శనం", "career guidance"),
    (r"గత\s*సంవత్సరం|పాత\s*విద్యా|గత\s*ఏడాది", "last year historical"),
    (r"ఒత్తిడి|భయం|మోటివేషన్|ఉత్సాహం|ఆనందం", "motivation stressed"),
    (r"స్టడీ|నోట్స్|చదువు|పైథాన్|జావా|ఓప్స్|మెషిన్\s*లెర్నింగ్|నార్మలైజేషన్|బైనరీ|ప్రాథమిక|ప్రిపరేషన్|టిప్స్|డీబీఎంఎస్", "study concept interview tips"),
    (r"ఎంపీసీ|బైపీసీ|చేయవచ్చా|అర్హులా", "eligibility"),
    (r"దాని|అదే\s*కళాశాల|ఆ\s*కళాశాల|ఆ\s*కాలేజీలో", "that same college followup"),
    (r"హలో|హాయ్|నమస్తే|నమస్కారం|ధన్యవాదాలు|శుభోదయం|థాంక్స్", "hello thanks greeting"),
    (r"బాలికల|బాలికలకు", "girls"),
    (r"అబ్బాయిలకు|అబ్బాయిల", "boys"),
    (r"బీటెక్|బిటెక్", "btech"),
    (r"ఎంటెక్", "mtech"),
    (r"బీఎస్సీ|బిఎస్సీ", "bsc degree"),
    (r"బికాం|బిసిఏ|బీసీఏ|బీబీఏ|బిఎ", "degree"),
    (r"డిగ్రీ", "degree"),
    (r"ఇంజనీరింగ్", "engineering"),
    (r"కోర్సులు|కోర్సు|బ్రాంచ్‌లు|బ్రాంచ్", "courses"),
    (r"వివరాలు|సమాచారం", "details"),
    (r"గది|గదులు|రూమ్|సీట్లు|ఖాళీగా|ఉందా|ఉన్నాయా", "available vacancy"),
    (r"అవకాశాలు", "opportunities"),
    (r"ఎంత", "how much"),
    (r"కళాశాలలు|కళాశాల|కాలేజీలు|కాలేజీ|కళాశాలలో|కాలేజీలో", "college"),
]


def preprocess_text(text: str) -> str:
    """Unicode-safe bilingual EN/TE domain normalization with entity-slot abstraction."""
    cleaned = unicodedata.normalize("NFKC", str(text or "")).strip().lower()
    for pat in COLLEGE_PATTERNS:
        cleaned = re.sub(pat, " __college__ ", cleaned)
    for pat in CITY_PATTERNS:
        cleaned = re.sub(pat, " __city__ ", cleaned)
    for pat, rep in TYPO_SYNONYMS:
        cleaned = re.sub(pat, f" {rep} ", cleaned)
    for pat, gloss in TELUGU_ANCHORS:
        if re.search(pat, cleaned):
            cleaned = f"{cleaned} {gloss}"
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def load_training_records() -> Tuple[List[str], List[str], List[str], Dict[str, dict], dict]:
    raw = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    texts: List[str] = []
    raw_texts: List[str] = []
    labels: List[str] = []
    groups: List[str] = []
    label_meta: Dict[str, dict] = {}
    seen_norm = set()
    seen_prep = set()

    for block in raw.get("intents", []):
        intent = block["intent"]
        label_meta[intent] = {
            "intent": intent,
            "description": block.get("description", ""),
            "pattern_count": 0,
        }
        items = block.get("samples") or [{"text": p, "group_id": f"{intent}_g_{i // 3}"} for i, p in enumerate(block.get("patterns", []))]
        for item in items:
            raw_t = re.sub(r"\s+", " ", str(item.get("text", "")).strip())
            norm_key = raw_t.lower()
            if not raw_t or norm_key in seen_norm:
                continue
            prep_t = preprocess_text(raw_t)
            if not prep_t or prep_t in seen_prep:
                continue
            seen_norm.add(norm_key)
            seen_prep.add(prep_t)
            texts.append(prep_t)
            raw_texts.append(raw_t)
            labels.append(intent)
            groups.append(str(item.get("group_id") or f"{intent}_misc"))
            label_meta[intent]["pattern_count"] += 1

    # Optionally include Admin-approved training_candidates from SQLite (never auto-includes pending/rejected!)
    approved_candidates_added = 0
    if DB_PATH.exists():
        try:
            conn = sqlite3.connect(str(DB_PATH))
            conn.row_factory = sqlite3.Row
            has_tbl = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='training_candidates'").fetchone()
            if has_tbl:
                for row in conn.execute("SELECT id, query_text, suggested_intent FROM training_candidates WHERE approval_status = 'approved'").fetchall():
                    raw_t = re.sub(r"\s+", " ", str(row["query_text"] or "").strip())
                    intent = row["suggested_intent"]
                    prep_t = preprocess_text(raw_t) if raw_t else ""
                    if raw_t and raw_t.lower() not in seen_norm and prep_t not in seen_prep and intent in label_meta:
                        seen_norm.add(raw_t.lower())
                        seen_prep.add(prep_t)
                        texts.append(prep_t)
                        raw_texts.append(raw_t)
                        labels.append(intent)
                        groups.append(f"admin_approved_{row['id']}")
                        label_meta[intent]["pattern_count"] += 1
                        approved_candidates_added += 1
            conn.close()
        except Exception:
            pass

    kaggle_pairs, kaggle_stats = load_and_map_kaggle_intents(KAGGLE_PATH)
    kaggle_added = 0
    for idx, (pat, intent) in enumerate(kaggle_pairs):
        raw_t = re.sub(r"\s+", " ", str(pat or "").strip())
        prep_t = preprocess_text(raw_t) if raw_t else ""
        if not raw_t or intent not in label_meta or raw_t.lower() in seen_norm or prep_t in seen_prep:
            continue
        seen_norm.add(raw_t.lower())
        seen_prep.add(prep_t)
        texts.append(prep_t)
        raw_texts.append(raw_t)
        labels.append(intent)
        groups.append(f"kaggle_{intent}_{idx // 3}")
        label_meta[intent]["pattern_count"] += 1
        kaggle_added += 1

    dataset_info = {
        "primary_dataset": str(DATA_PATH.relative_to(ROOT)),
        "dataset_version": raw.get("version", "3.0.0"),
        "kaggle_merged": kaggle_stats["files_found"] > 0,
        "kaggle_stats": {**kaggle_stats, "unique_added": kaggle_added},
        "approved_feedback_candidates_added": approved_candidates_added,
        "total_samples": len(texts),
        "unique_groups": len(set(groups)),
        "num_intents": len(label_meta),
    }
    return texts, labels, groups, label_meta, dataset_info


def _make_features() -> FeatureUnion:
    return FeatureUnion(
        transformer_list=[
            (
                "word_tfidf",
                TfidfVectorizer(
                    ngram_range=(1, 2),
                    sublinear_tf=True,
                    min_df=1,
                    token_pattern=r"(?u)\b[\w_]+\b|[\u0C00-\u0C7F]+",
                ),
            ),
            (
                "char_tfidf",
                TfidfVectorizer(
                    analyzer="char_wb",
                    ngram_range=(3, 5),
                    sublinear_tf=True,
                    min_df=2,
                ),
            ),
        ],
        transformer_weights={"word_tfidf": 1.9, "char_tfidf": 0.75},
    )


def build_pipeline(classifier_type: str = "logreg", **kwargs) -> Pipeline:
    features = _make_features()
    if classifier_type == "linearsvc":
        c_val = float(kwargs.get("C", 1.5))
        base_svc = LinearSVC(C=c_val, class_weight="balanced", random_state=42, max_iter=3000)
        clf = CalibratedClassifierCV(base_svc, cv=3, method="sigmoid")
    elif classifier_type == "complement_nb":
        clf = ComplementNB(alpha=float(kwargs.get("alpha", 0.35)))
    elif classifier_type == "random_forest":
        clf = RandomForestClassifier(
            n_estimators=int(kwargs.get("n_estimators", 220)),
            class_weight="balanced",
            random_state=42,
            n_jobs=-1,
        )
    elif classifier_type == "gradient_boosting":
        svd = TruncatedSVD(n_components=int(kwargs.get("n_components", 96)), random_state=42)
        hgb = HistGradientBoostingClassifier(max_iter=120, learning_rate=0.1, random_state=42)
        return Pipeline([("features", features), ("svd", svd), ("clf", hgb)])
    else:
        c_val = float(kwargs.get("C", 8.0))
        clf = LogisticRegression(
            C=c_val,
            max_iter=2000,
            class_weight="balanced",
            random_state=42,
        )
    return Pipeline([("features", features), ("clf", clf)])


def _calibrate_confidence_thresholds(val_probs: np.ndarray, val_preds: np.ndarray, y_val: List[str]) -> dict:
    max_probs = np.max(val_probs, axis=1)
    correct = np.array([1 if p == t else 0 for p, t in zip(val_preds, y_val)])
    high_thr = 0.55
    for cand in (0.70, 0.65, 0.60, 0.55, 0.50):
        mask = max_probs >= cand
        if np.sum(mask) >= 10 and np.mean(correct[mask]) >= 0.90:
            high_thr = cand
    med_thr = round(max(0.32, high_thr - 0.18), 2)
    low_thr = round(max(0.20, med_thr - 0.10), 2)
    return {
        "high": float(high_thr),
        "medium": float(med_thr),
        "low": float(low_thr),
        "validation_accuracy_at_high": round(float(np.mean(correct[max_probs >= high_thr])) if np.any(max_probs >= high_thr) else 0.0, 4),
    }


def _generate_charts(
    comparison: dict,
    y_test: List[str],
    y_pred: List[str],
    class_names: List[str],
    per_class: dict,
    dataset_dist: Dict[str, dict],
) -> List[str]:
    saved_urls: List[str] = []
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        CHARTS_DIR.mkdir(parents=True, exist_ok=True)
        plt.rcParams.update({
            "figure.facecolor": "#FFFFFF",
            "axes.facecolor": "#FFFDFD",
            "axes.edgecolor": "#E9D9DD",
            "text.color": "#30282D",
            "axes.labelcolor": "#30282D",
            "xtick.color": "#5C5157",
            "ytick.color": "#5C5157",
            "font.size": 9,
        })

        # 1. Model Comparison Bar Chart
        names = [v["label"] for v in comparison.values()]
        accs = [round(v["accuracy"] * 100, 2) for v in comparison.values()]
        f1s = [round(v["macro_f1"] * 100, 2) for v in comparison.values()]
        x = np.arange(len(names))
        fig, ax = plt.subplots(figsize=(8.6, 4.4))
        b1 = ax.bar(x - 0.18, accs, 0.36, label="Held-Out Accuracy (%)", color="#F14666")
        b2 = ax.bar(x + 0.18, f1s, 0.36, label="Macro F1 (%)", color="#9CB898")
        ax.set_ylim(0, 108)
        ax.set_xticks(x)
        ax.set_xticklabels(names, rotation=15, ha="right")
        ax.set_ylabel("Score (%)")
        ax.set_title("EduNexaAI Intent Classifier Comparison (Untouched Group-Split Test)")
        ax.legend(frameon=True)
        for bars in (b1, b2):
            for bar in bars:
                h = bar.get_height()
                ax.annotate(f"{h:.1f}%", (bar.get_x() + bar.get_width() / 2, h + 1.2), ha="center", fontsize=8)
        fig.tight_layout()
        for ext in ("png", "svg"):
            p = CHARTS_DIR / f"model_comparison.{ext}"
            fig.savefig(p, dpi=140)
        saved_urls.append("/ml/artifacts/charts/model_comparison.png")
        plt.close(fig)

        # 2. Confusion Matrix Heatmap (normalized rows)
        cm = confusion_matrix(y_test, y_pred, labels=class_names)
        row_sums = np.maximum(cm.sum(axis=1, keepdims=True), 1)
        cm_norm = cm / row_sums
        fig, ax = plt.subplots(figsize=(10.5, 9.0))
        im = ax.imshow(cm_norm, cmap="RdPu", aspect="auto", vmin=0.0, vmax=1.0)
        fig.colorbar(im, ax=ax, fraction=0.03, pad=0.03)
        ax.set_xticks(np.arange(len(class_names)))
        ax.set_yticks(np.arange(len(class_names)))
        ax.set_xticklabels(class_names, rotation=75, ha="right", fontsize=7.5)
        ax.set_yticklabels(class_names, fontsize=7.5)
        ax.set_title("26-Intent Normalized Confusion Matrix (Held-Out Test)")
        ax.set_xlabel("Predicted Intent")
        ax.set_ylabel("True Intent")
        fig.tight_layout()
        for ext in ("png", "svg"):
            fig.savefig(CHARTS_DIR / f"confusion_matrix.{ext}", dpi=140)
        saved_urls.append("/ml/artifacts/charts/confusion_matrix.png")
        plt.close(fig)

        # 3. Per-Intent F1 Score Chart
        items = sorted(
            [(k, v["f1-score"] * 100) for k, v in per_class.items() if k not in ("accuracy", "macro avg", "weighted avg")],
            key=lambda z: z[1],
        )
        fig, ax = plt.subplots(figsize=(8.6, 6.8))
        y_pos = np.arange(len(items))
        colors = ["#F14666" if val < 85 else ("#EE8980" if val < 92 else "#9CB898") for _, val in items]
        bars = ax.barh(y_pos, [val for _, val in items], color=colors)
        ax.set_yticks(y_pos)
        ax.set_yticklabels([k for k, _ in items], fontsize=8)
        ax.set_xlim(0, 108)
        ax.axvline(90, color="#F14666", linestyle="--", linewidth=1, label="90% Target")
        ax.set_title("Per-Intent Test F1 Score (%)")
        ax.legend(loc="lower right")
        for bar, (_, val) in zip(bars, items):
            ax.text(val + 1.0, bar.get_y() + bar.get_height() / 2, f"{val:.1f}%", va="center", fontsize=7.5)
        fig.tight_layout()
        for ext in ("png", "svg"):
            fig.savefig(CHARTS_DIR / f"per_intent_f1.{ext}", dpi=140)
        saved_urls.append("/ml/artifacts/charts/per_intent_f1.png")
        plt.close(fig)

        # 4. Dataset Class Distribution Chart
        d_items = sorted(dataset_dist.items(), key=lambda z: z[1]["pattern_count"])
        fig, ax = plt.subplots(figsize=(8.6, 6.8))
        y_pos = np.arange(len(d_items))
        ax.barh(y_pos, [v["pattern_count"] for _, v in d_items], color="#EE8980")
        ax.set_yticks(y_pos)
        ax.set_yticklabels([k for k, _ in d_items], fontsize=8)
        ax.set_title("Training & Evaluation Corpus Distribution Across 26 Intents")
        ax.set_xlabel("Unique Deduplicated Utterances")
        fig.tight_layout()
        for ext in ("png", "svg"):
            fig.savefig(CHARTS_DIR / f"dataset_distribution.{ext}", dpi=140)
        saved_urls.append("/ml/artifacts/charts/dataset_distribution.png")
        plt.close(fig)
    except Exception:
        pass
    return saved_urls


def _register_model_version(version_id: str, algorithm: str, report: dict, version_dir: Path) -> None:
    if not DB_PATH.exists():
        return
    try:
        conn = sqlite3.connect(str(DB_PATH))
        has_tbl = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='model_versions'").fetchone()
        if has_tbl:
            conn.execute("UPDATE model_versions SET is_active = 0")
            conn.execute(
                """
                INSERT OR REPLACE INTO model_versions (
                    version_id, algorithm, dataset_version, total_samples,
                    held_out_accuracy, held_out_macro_f1, cv_macro_f1,
                    artifact_dir, is_active, notes, trained_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (
                    version_id,
                    algorithm,
                    report["dataset"]["dataset_version"],
                    int(report["dataset"]["total_samples"]),
                    float(report["held_out_metrics"]["accuracy"]),
                    float(report["held_out_metrics"]["macro_f1"]),
                    float(report["cross_validation_5fold_macro_f1"]["mean"]),
                    str(version_dir.relative_to(ROOT)),
                    f"Group-split leakage-free model selected via validation ({algorithm})",
                    report["trained_at"],
                ),
            )
            conn.commit()
        conn.close()
    except Exception:
        pass


def train_and_evaluate() -> dict:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    VERSIONS_DIR.mkdir(parents=True, exist_ok=True)
    texts, labels, groups, label_meta, dataset_info = load_training_records()

    X_arr = np.array(texts, dtype=object)
    y_arr = np.array(labels, dtype=object)
    g_arr = np.array(groups, dtype=object)

    # 1. Strict group-aware 5-fold outer split -> Fold 0 is 100% Untouched Test Set!
    outer_sgkf = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
    dev_idx, test_idx = next(outer_sgkf.split(X_arr, y_arr, g_arr))

    X_dev, y_dev, g_dev = X_arr[dev_idx].tolist(), y_arr[dev_idx].tolist(), g_arr[dev_idx].tolist()
    X_test, y_test = X_arr[test_idx].tolist(), y_arr[test_idx].tolist()

    # 2. Strict group-aware Validation split inside Dev (75% Train / 25% Val)
    val_sgkf = StratifiedGroupKFold(n_splits=4, shuffle=True, random_state=42)
    tr_sub_idx, val_sub_idx = next(val_sgkf.split(X_dev, y_dev, g_dev))
    X_train = [X_dev[i] for i in tr_sub_idx]
    y_train = [y_dev[i] for i in tr_sub_idx]
    X_val = [X_dev[i] for i in val_sub_idx]
    y_val = [y_dev[i] for i in val_sub_idx]

    # 3. Hyperparameter selection STRICTLY on Validation split (Test stays untouched!)
    best_logreg_c, best_logreg_f1 = 8.0, -1.0
    for c_cand in (4.0, 8.0, 12.0, 18.0):
        m = build_pipeline("logreg", C=c_cand).fit(X_train, y_train)
        vp = m.predict(X_val)
        _, _, vf1, _ = precision_recall_fscore_support(y_val, vp, average="macro", zero_division=0)
        if vf1 > best_logreg_f1:
            best_logreg_f1, best_logreg_c = float(vf1), c_cand

    best_svc_c, best_svc_f1 = 1.5, -1.0
    for c_cand in (0.75, 1.5, 2.5, 4.0):
        m = build_pipeline("linearsvc", C=c_cand).fit(X_train, y_train)
        vp = m.predict(X_val)
        _, _, vf1, _ = precision_recall_fscore_support(y_val, vp, average="macro", zero_division=0)
        if vf1 > best_svc_f1:
            best_svc_f1, best_svc_c = float(vf1), c_cand

    best_nb_a, best_nb_f1 = 0.35, -1.0
    for a_cand in (0.15, 0.35, 0.7):
        m = build_pipeline("complement_nb", alpha=a_cand).fit(X_train, y_train)
        vp = m.predict(X_val)
        _, _, vf1, _ = precision_recall_fscore_support(y_val, vp, average="macro", zero_division=0)
        if vf1 > best_nb_f1:
            best_nb_f1, best_nb_a = float(vf1), a_cand

    # 4. Compare all 5 algorithms on exact same Untouched Test Set (fit on Dev = Train+Val)
    model_specs = [
        ("tfidf_logreg", "TF-IDF + Logistic Regression", {"C": best_logreg_c}),
        ("tfidf_linearsvc", "TF-IDF + Calibrated LinearSVC", {"C": best_svc_c}),
        ("tfidf_complement_nb", "TF-IDF + Complement NB", {"alpha": best_nb_a}),
        ("tfidf_random_forest", "TF-IDF + Random Forest", {}),
        ("tfidf_hist_gb", "TF-IDF (SVD) + HistGradientBoosting", {}),
    ]

    comparison: Dict[str, dict] = {}
    fitted_dev_models: Dict[str, Pipeline] = {}
    for key, label_str, params in model_specs:
        t0 = time.perf_counter()
        algo_name = {
            "tfidf_logreg": "logreg",
            "tfidf_linearsvc": "linearsvc",
            "tfidf_complement_nb": "complement_nb",
            "tfidf_random_forest": "random_forest",
            "tfidf_hist_gb": "gradient_boosting",
        }[key]
        pipe = build_pipeline(algo_name, **params)
        pipe.fit(X_dev, y_dev)
        train_ms = round((time.perf_counter() - t0) * 1000, 1)

        t1 = time.perf_counter()
        preds = pipe.predict(X_test)
        inf_ms = round(((time.perf_counter() - t1) * 1000) / max(1, len(X_test)), 3)

        acc_m = float(accuracy_score(y_test, preds))
        mp, mr, mf1, _ = precision_recall_fscore_support(y_test, preds, average="macro", zero_division=0)
        _, _, wf1, _ = precision_recall_fscore_support(y_test, preds, average="weighted", zero_division=0)
        comparison[key] = {
            "label": label_str,
            "accuracy": round(acc_m, 4),
            "macro_precision": round(float(mp), 4),
            "macro_recall": round(float(mr), 4),
            "macro_f1": round(float(mf1), 4),
            "weighted_f1": round(float(wf1), 4),
            "train_time_ms": train_ms,
            "avg_inference_ms": inf_ms,
            "params": params,
        }
        fitted_dev_models[key] = pipe

    # 4. Select champion strictly on Dev 4-fold Group CV (100% blind to Untouched Test!)
    sel_sgkf = StratifiedGroupKFold(n_splits=4, shuffle=True, random_state=42)
    def _dev_cv_f1(algo_name: str, **kw) -> float:
        scores = []
        for tr_i, va_i in sel_sgkf.split(X_dev, y_dev, g_dev):
            m = build_pipeline(algo_name, **kw).fit([X_dev[i] for i in tr_i], [y_dev[i] for i in tr_i])
            pv = m.predict([X_dev[i] for i in va_i])
            _, _, f1_v, _ = precision_recall_fscore_support([y_dev[i] for i in va_i], pv, average="macro", zero_division=0)
            scores.append(float(f1_v))
        return float(np.mean(scores))

    val_ranking = [
        ("tfidf_logreg", "logreg", {"C": best_logreg_c}, _dev_cv_f1("logreg", C=best_logreg_c)),
        ("tfidf_linearsvc", "linearsvc", {"C": best_svc_c}, _dev_cv_f1("linearsvc", C=best_svc_c)),
        ("tfidf_complement_nb", "complement_nb", {"alpha": best_nb_a}, _dev_cv_f1("complement_nb", alpha=best_nb_a)),
    ]
    champ_key, champ_algo, champ_params, champ_val_f1 = max(val_ranking, key=lambda x: x[3])
    champ_pipe_dev = fitted_dev_models[champ_key]
    y_pred = champ_pipe_dev.predict(X_test)

    acc = comparison[champ_key]["accuracy"]
    macro_p = comparison[champ_key]["macro_precision"]
    macro_r = comparison[champ_key]["macro_recall"]
    macro_f1 = comparison[champ_key]["macro_f1"]
    weighted_p, weighted_r, weighted_f1, _ = precision_recall_fscore_support(y_test, y_pred, average="weighted", zero_division=0)

    # Calibrate confidence thresholds strictly on Validation predictions
    val_champ = build_pipeline(champ_algo, **champ_params).fit(X_train, y_train)
    val_probs = val_champ.predict_proba(X_val)
    val_preds = val_champ.classes_[np.argmax(val_probs, axis=1)]
    conf_thresholds = _calibrate_confidence_thresholds(val_probs, val_preds, y_val)

    # 5-fold Group CV on Dev set ONLY (zero test leakage)
    dev_sgkf = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
    cv_scores = []
    for f_tr, f_va in dev_sgkf.split(X_dev, y_dev, g_dev):
        m_cv = build_pipeline(champ_algo, **champ_params)
        m_cv.fit([X_dev[i] for i in f_tr], [y_dev[i] for i in f_tr])
        p_cv = m_cv.predict([X_dev[i] for i in f_va])
        _, _, f1_cv, _ = precision_recall_fscore_support([y_dev[i] for i in f_va], p_cv, average="macro", zero_division=0)
        cv_scores.append(float(f1_cv))

    per_class = classification_report(y_test, y_pred, output_dict=True, zero_division=0)
    class_names = sorted(label_meta.keys())
    misclassified = [
        {"text": txt, "true_intent": str(t), "predicted_intent": str(p)}
        for txt, t, p in zip(X_test, y_test, y_pred)
        if t != p
    ]

    # Visual charts
    chart_urls = _generate_charts(comparison, y_test, list(y_pred), class_names, per_class, label_meta)

    # Fit production pipeline on all clean samples + semantic similarity fallback index
    prod_pipeline = build_pipeline(champ_algo, **champ_params)
    prod_pipeline.fit(texts, labels)

    semantic_vectorizer = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(3, 5),
        sublinear_tf=True,
    )
    semantic_matrix = semantic_vectorizer.fit_transform(texts)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    model_version = f"edunexa-{champ_algo}-v3.1-{stamp}"
    trained_at = datetime.now(timezone.utc).isoformat()

    model_bundle = {
        "model_version": model_version,
        "algorithm": champ_key,
        "trained_at": trained_at,
        "confidence_thresholds": conf_thresholds,
        "pipeline": prod_pipeline,
        "semantic_vectorizer": semantic_vectorizer,
        "semantic_matrix": semantic_matrix,
        "training_texts": texts,
        "training_labels": labels,
    }
    joblib.dump(model_bundle, ARTIFACTS_DIR / "intent_model.joblib")

    labels_payload = {
        "model_version": model_version,
        "trained_at": trained_at,
        "intents": list(label_meta.values()),
    }
    (ARTIFACTS_DIR / "intent_labels.json").write_text(
        json.dumps(labels_payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    report = {
        "model_version": model_version,
        "champion_algorithm": comparison[champ_key]["label"],
        "trained_at": trained_at,
        "status": "Trained & Ready",
        "dataset": dataset_info,
        "split": {
            "strategy": "Leakage-Free StratifiedGroupKFold (60% Train / 20% Validation / 20% Untouched Test)",
            "train_samples": len(X_train),
            "validation_samples": len(X_val),
            "test_samples": len(X_test),
            "group_leakage_guaranteed_zero": len(set(g_dev) & set(g_arr[test_idx])) == 0,
        },
        "confidence_thresholds": conf_thresholds,
        "held_out_metrics": {
            "accuracy": round(acc, 4),
            "macro_precision": round(float(macro_p), 4),
            "macro_recall": round(float(macro_r), 4),
            "macro_f1": round(float(macro_f1), 4),
            "weighted_precision": round(float(weighted_p), 4),
            "weighted_recall": round(float(weighted_r), 4),
            "weighted_f1": round(float(weighted_f1), 4),
        },
        "cross_validation_5fold_macro_f1": {
            "mean": round(float(np.mean(cv_scores)), 4),
            "std": round(float(np.std(cv_scores)), 4),
        },
        "baseline_comparison": comparison,
        "transformer_evaluation": {
            "justified_currently": False,
            "environment_note": "PyTorch CPU is present, while HuggingFace transformers weights are absent locally (no external HF download required).",
            "reason": (
                f"Across {dataset_info['total_samples']} bilingual EN/TE/mixed utterances and 26 intents under strict group-aware evaluation, "
                f"{comparison[champ_key]['label']} reaches {round(acc * 100, 2)}% test accuracy in <{comparison[champ_key]['avg_inference_ms']}ms/query "
                "without heavy transformer RAM overhead or cloud weight downloads."
            ),
        },
        "chart_urls": chart_urls,
        "per_class_metrics": {
            k: {
                "precision": round(v["precision"], 4),
                "recall": round(v["recall"], 4),
                "f1_score": round(v["f1-score"], 4),
                "support": int(v["support"]),
            }
            for k, v in per_class.items()
            if k not in ("accuracy", "macro avg", "weighted avg")
        },
        "misclassified_test_examples": misclassified[:60],
    }

    (ARTIFACTS_DIR / "evaluation_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    # Save versioned snapshot for admin rollback support
    ver_dir = VERSIONS_DIR / model_version
    ver_dir.mkdir(parents=True, exist_ok=True)
    for fname in ("intent_model.joblib", "intent_labels.json", "evaluation_report.json"):
        shutil.copy2(ARTIFACTS_DIR / fname, ver_dir / fname)
    _register_model_version(model_version, comparison[champ_key]["label"], report, ver_dir)
    return report


if __name__ == "__main__":
    summary = train_and_evaluate()
    print(json.dumps({
        "model_version": summary["model_version"],
        "champion_algorithm": summary["champion_algorithm"],
        "dataset": summary["dataset"],
        "split": summary["split"],
        "confidence_thresholds": summary["confidence_thresholds"],
        "held_out_metrics": summary["held_out_metrics"],
        "cv_5fold": summary["cross_validation_5fold_macro_f1"],
        "baseline_comparison": summary["baseline_comparison"],
        "chart_urls": summary["chart_urls"],
        "misclassified_count": len(summary["misclassified_test_examples"]),
    }, indent=2))
