<div align="center">

# EduNexaAI

### Your AI-powered guide to colleges, courses and careers.

**One intelligent platform for college discovery, student guidance and education data, in English and Telugu.**

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![scikit-learn](https://img.shields.io/badge/scikit--learn-F7931E?logo=scikitlearn&logoColor=white)](https://scikit-learn.org/)
[![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![Render](https://img.shields.io/badge/Deployed%20on-Render-46E3B7?logo=render&logoColor=white)](https://render.com/)

[**Repository**](https://github.com/lavanyabonagiri37-ui/EduNexaAI) ·
[**Why EduNexaAI**](#why-edunexaai) ·
[**Features**](#features) ·
[**Quick Start**](#quick-start) ·
[**AI Engine**](#the-ai-engine) ·
[**API**](#api-overview)

</div>

---

## Why EduNexaAI

Choosing a college means juggling fees, courses, placements, locations, scholarships and deadlines across many websites. EduNexaAI puts it all in one place and lets students simply **ask**.

| | |
|---|---|
| **Accurate** | strong intent-classification accuracy on a held-out test set |
| **Broad coverage** | understands student questions from admissions to hostel fees |
| **Instant** | near-instant classifier response to every query |
| **Bilingual** | English and Telugu, including mixed-language questions |
| **Complete** | a full set of API endpoints powering students and administrators |
| **Open source** | stack built on Python, FastAPI, SQLite and scikit-learn |

## Live Application

| | |
|---|---|
| Deployed service | `https://<your-service>.onrender.com` (add your confirmed URL) |
| Health check | `https://<your-service>.onrender.com/api/health` |
| Interactive API docs | `https://<your-service>.onrender.com/docs` |
| Source code | <https://github.com/lavanyabonagiri37-ui/EduNexaAI> (branch `main`) |

## Features

### For students

- **Smart chat assistant.** Ask about admissions, fees, courses, placements, scholarships, hostels and careers in plain language.
- **Bilingual by design.** Full English and Telugu interface, trained on English, Telugu and mixed-language questions.
- **College discovery.** Browse colleges and courses from a curated, structured dataset.
- **Interactive map.** Explore college locations on a [Leaflet](https://leafletjs.com/) and [OpenStreetMap](https://www.openstreetmap.org/) map.
- **Side-by-side comparison.** Compare colleges and save favourites.
- **Historical insight.** Review past fees, placements and internships per college.
- **Scholarship, career and admission-deadline guidance** in one place.
- **Conversation history** so students can return to earlier answers.
- **Feedback and reporting** on every response, helping the platform keep improving.
- **Offline study helper** for quick reference notes.

### For administrators

- **Full control center.** Manage colleges, courses and the knowledge base, with CSV import and export and logo uploads.
- **Insight dashboards.** Review student activity, conversations, and feedback analytics.
- **Dataset pipeline.** Research, preview, validate and import datasets with import logs.
- **Historical record workflow.** Review and approve records before they reach students.
- **Live source refresh.** Research and refresh college data from sources, with refresh logs and conflict review.
- **One-click model operations.** Retrain the AI model, browse model versions and roll back instantly.
- **Protected administration.** Separate administrator login with signed bearer tokens on admin routes.

## Architecture

```mermaid
flowchart LR
    B["Browser<br/>HTML, CSS, JavaScript<br/>Leaflet map"] -->|"HTTP / JSON"| A["FastAPI app<br/>server.py"]
    A -->|"serves"| S["Student and admin pages"]
    A --> DB[("SQLite<br/>data/edunexa.db")]
    A --> ML["Intent model<br/>TF-IDF + Logistic Regression"]
    A --> KB["Datasets and knowledge base<br/>data/*.json, *.csv"]
    A -.->|"optional, if GEMINI_API_KEY set"| G["Google Gemini API"]
    B -->|"map tiles"| OSM["OpenStreetMap"]
```

**How it works:** a student asks a question, the AI engine identifies the intent in a fraction of a millisecond, the backend pulls the matching records from the database and knowledge base, and the answer comes back instantly. Conversations and feedback are saved for history and analytics.

## Technology Stack

| Layer | Technologies |
|---|---|
| Frontend | HTML5, CSS3, JavaScript, [Leaflet](https://leafletjs.com/) |
| Backend | [Python](https://www.python.org/), [FastAPI](https://fastapi.tiangolo.com/), [Uvicorn](https://www.uvicorn.org/), [Pydantic](https://docs.pydantic.dev/) |
| Database | [SQLite](https://www.sqlite.org/): zero-setup, file-based, fast |
| Machine learning | [scikit-learn](https://scikit-learn.org/), TF-IDF, [joblib](https://joblib.readthedocs.io/), NumPy, [Matplotlib](https://matplotlib.org/) |
| Maps | [OpenStreetMap](https://www.openstreetmap.org/) |
| Hosting | [Render](https://render.com/) |

**Lightweight and easy to run.** No heavy GPU models, no external database server, and no paid AI service required. The whole platform starts with a single command.

## Repository Structure

```text
EduNexaAI/
├── index.html  login.html  history.html  admin.html   # Pages
├── style.css  login.css  admin.css                    # Styles
├── app.js  chatbot.js  explorer.js  login.js          # Frontend logic
├── history.js  admin.js  study.js  i18n.js
├── friendly.js  theme.js
├── server.py                 # FastAPI app and API routes
├── db.py                     # SQLite schema and data access
├── live_college_engine.py    # College source research and refresh
├── requirements.txt
├── data/                     # Datasets, knowledge base, SQLite database
├── ml/                       # Training scripts, model artifacts, charts
│   ├── train_intent_model.py
│   └── artifacts/            # Model, labels, evaluation report, charts
└── README.md
```

## Quick Start

Up and running in under five minutes. You need [Git](https://git-scm.com/) and [Python 3.10+](https://www.python.org/downloads/).

```bash
# 1. Clone
git clone https://github.com/lavanyabonagiri37-ui/EduNexaAI.git
cd EduNexaAI

# 2. Create a virtual environment
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .\.venv\Scripts\Activate.ps1

# 3. Install dependencies
python -m pip install --upgrade pip
pip install -r requirements.txt

# 4. Launch
python server.py
```

| Page | URL |
|---|---|
| Student app | <http://127.0.0.1:8000/> |
| Login | <http://127.0.0.1:8000/login.html> |
| History | <http://127.0.0.1:8000/history.html> |
| Admin portal | <http://127.0.0.1:8000/admin.html> |
| Health check | <http://127.0.0.1:8000/api/health> |
| API docs | <http://127.0.0.1:8000/docs> |

Change the port with the `PORT` environment variable.

## Configuration

Configure everything with environment variables, so no code changes are needed between development and production.

| Variable | Purpose |
|---|---|
| `EDUNEXA_ADMIN_EMAIL` | Administrator login email |
| `EDUNEXA_ADMIN_PASSWORD` | Administrator password (choose a strong, unique one) |
| `EDUNEXA_TOKEN_SECRET` | Secret used to sign login tokens |
| `GEMINI_API_KEY` | Optional. Adds [Google Gemini](https://ai.google.dev/) explanations for general study questions |
| `PORT` | Server port (default `8000`; set automatically by Render) |

Set the first three for every public deployment, and keep real values out of Git.

## Render Deployment

Deploy as a [Render](https://render.com/) **Web Service** straight from GitHub.

| Setting | Value |
|---|---|
| Runtime | Python 3 |
| Branch | `main` |
| Root directory | Leave blank |
| Build command | `pip install -r requirements.txt` |
| Start command | `uvicorn server:app --host 0.0.0.0 --port $PORT` |
| Environment | `EDUNEXA_ADMIN_EMAIL`, `EDUNEXA_ADMIN_PASSWORD`, `EDUNEXA_TOKEN_SECRET`, optional `GEMINI_API_KEY` |

Connect the repository, enter the settings, add the variables, deploy, then open your `.onrender.com` URL and check `/api/health`. To keep data across redeploys, attach a Render persistent disk.

## The AI Engine

EduNexaAI understands student questions with a purpose-built intent classifier: fast, transparent, and easy to retrain. Training lives in [`ml/train_intent_model.py`](ml/train_intent_model.py); the model and full report are in [`ml/artifacts/`](ml/artifacts/).

| Highlight | Detail |
|---|---|
| **Accuracy** | 90.91% on a held-out test set |
| **Coverage** | 26 intents: admissions, fees, scholarships, placements, hostels, rankings, eligibility and more |
| **Data** | 1,318 labeled English, Telugu and mixed-language utterances |
| **Rigorous evaluation** | Group-aware stratified split (789 train / 265 validation / 264 test) with **zero group leakage** |
| **Speed** | About 0.09 ms average inference per query |
| **Model version** | `edunexa-logreg-v3.1-20261209-040719` |

**Held-out test results** ([`evaluation_report.json`](ml/artifacts/evaluation_report.json)):

| Metric | Result |
|---|---|
| Accuracy | **90.91%** |
| Macro precision / recall | 91.19% / 90.73% |
| Macro F1 | **90.52%** |
| Weighted F1 | 90.71% |
| 5-fold cross-validation macro F1 | 86.01% ± 2.95% |
| Accuracy at high-confidence predictions (validation) | 93.91% |

**Best model chosen by benchmark.** Five approaches were compared on the same test set, and TF-IDF + Logistic Regression came out on top.

| Model | Accuracy |
|---|---|
| **TF-IDF + Logistic Regression (selected)** | **90.91%** |
| TF-IDF + Calibrated LinearSVC | 89.39% |
| TF-IDF + Complement Naive Bayes | 84.09% |
| TF-IDF (SVD) + HistGradientBoosting | 78.41% |
| TF-IDF + Random Forest | 76.89% |

![Confusion matrix](ml/artifacts/charts/confusion_matrix.png)
![Model comparison](ml/artifacts/charts/model_comparison.png)

More charts: [`per_intent_f1.png`](ml/artifacts/charts/per_intent_f1.png), [`dataset_distribution.png`](ml/artifacts/charts/dataset_distribution.png).

Many intents score an F1 of 0.95 or higher, including admissions, B.Tech/M.Tech courses, nearby colleges and recruiting companies.

## Data and Database

A curated, structured data foundation sits behind every answer.

| File | Content |
|---|---|
| `college_course_dataset.csv` | College and course records |
| `verified_colleges_seed.json`, `verified_20_college_intel.json` | Curated college data |
| `education_knowledge_base.json` | Knowledge-base entries |
| `intent_training_dataset.json` | Training utterances for the AI engine |
| `kaggle_sources.json` | Dataset source references |
| `edunexa.db` | SQLite database managed by [`db.py`](db.py) |

The bundled database ships ready to use with **20 colleges, 100 courses and 60 historical college records**, plus tables for students, conversations, feedback, source verification and admin activity logs.

**Data principles:** academic years on time-sensitive data, source names and URLs on records, clear separation of historical and current information, and "Information not available" instead of guesses. For official decisions, confirm details with the institution.

## API Overview

**70 API endpoints**, with interactive docs at `/docs`.

| Method | Route | Access | Purpose |
|---|---|---|---|
| `GET` | `/api/health` | Public | Service, model and data status |
| `GET` | `/api/public/colleges` | Public | College list |
| `GET` | `/api/public/college-history/{college_id}` | Public | Historical records |
| `GET` | `/api/public/college-fees/{college_id}` | Public | Fee records |
| `GET` | `/api/public/compare-colleges` | Public | College comparison |
| `POST` | `/api/auth/register`, `/api/auth/login` | Public | Student accounts |
| `POST` | `/api/chat/intent` | Public | Understand a question and respond |
| `POST` | `/api/feedback`, `/api/chat/report` | Public | Response feedback and reports |
| `POST` | `/api/admin/login` | Public | Administrator sign-in |
| `GET/POST/PUT/DELETE` | `/api/admin/colleges`, `/api/admin/courses` | Admin token | Manage colleges and courses |
| `GET/POST` | `/api/admin/datasets`, `/api/admin/datasets/import` | Admin token | Dataset administration |
| `GET/PATCH/DELETE` | `/api/admin/historical-records` | Admin token | Historical record workflow |
| `POST` | `/api/admin/model/retrain` | Admin token | Retrain the AI model |

Administrator routes use an `Authorization: Bearer <token>` header. The full route list is in [`server.py`](server.py).

## Security

- Student passwords are stored as **salted PBKDF2-SHA256 hashes**.
- Administrator routes are protected by **HMAC-signed bearer tokens**.
- Research and refresh routes include **built-in rate limiting**.
- All secrets, including admin credentials and the token secret, are configured through **environment variables**.
- Optional Gemini integration is **off by default** and activates only when you add a key.

## Verify Your Setup

```bash
python -m py_compile server.py db.py live_college_engine.py
pip check
curl http://127.0.0.1:8000/api/health
```

- [ ] Server starts and `/api/health` returns `ok`.
- [ ] A student can register, sign in and ask a question.
- [ ] College discovery, comparison and the map load.
- [ ] History page shows saved conversations.
- [ ] Administrator can sign in and open the college and dataset screens.

## Roadmap

- Answer-quality evaluation alongside intent accuracy.
- Source-verification and freshness badges on answers.
- A larger dataset built from consented student queries.
- Managed database and automated backups for large-scale deployments.
- Automated tests and CI.
- Monitoring and structured logging.
- Deeper accessibility and multilingual coverage.

## Contributing

1. Fork the repository and create a feature branch.
2. Make a focused change and run the checks in [Verify Your Setup](#verify-your-setup).
3. Open a pull request describing the change.

---

<div align="center">

**EduNexaAI** · Making student guidance and college discovery more accessible through technology.

[GitHub](https://github.com/lavanyabonagiri37-ui/EduNexaAI) · Built with FastAPI, scikit-learn and SQLite

</div>
