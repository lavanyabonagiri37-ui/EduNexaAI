# 🎓 EduNexaAI – Intelligent Student Guidance Platform

EduNexaAI is a full-stack bilingual (English & Telugu) Student Guidance Platform featuring a FastAPI + SQLite backend, a 26-intent Scikit-Learn ML classifier (`90.91%` held-out accuracy), multi-source verified college intelligence across 20 institutions (`100` courses), interactive Leaflet campus mapping, side-by-side comparison, scholarship & deadline tracking, and an Administrator Control Center.

---

## 🛠️ Tech Stack

- **Backend:** FastAPI, Uvicorn, SQLite (`WAL` mode), Python 3.12
- **Machine Learning:** Scikit-Learn TF-IDF (`LogisticRegression`), 26 intents, confidence thresholds, and visual charts (`ml/artifacts/charts/`)
- **Frontend:** Vanilla HTML5, CSS3 (Strawberry Pastel Light/Dark theme), ES6 JavaScript, Leaflet + OpenStreetMap
- **Data:** SQLite (`data/edunexa.db`), curated multi-source intelligence (`data/verified_20_college_intel.json`), historical records, and Kaggle dataset catalog

---

## ⚙️ Running Locally

```bash
pip install -r requirements.txt
uvicorn server:app --host 127.0.0.1 --port 8000
```

Visit:
- Student Dashboard: `http://127.0.0.1:8000/`
- Student Login: `http://127.0.0.1:8000/login.html`
- Admin Control Center: `http://127.0.0.1:8000/admin.html`
- Health Check: `http://127.0.0.1:8000/api/health`

Copy `.env.example` to `.env` if overriding `EDUNEXA_ADMIN_EMAIL`, `EDUNEXA_ADMIN_PASSWORD`, `EDUNEXA_TOKEN_SECRET`, or optional API keys (`GEMINI_API_KEY`, `KAGGLE_USERNAME`, `KAGGLE_KEY`).

---

## ☁️ Deploying on Render (Single Web Service)

Repository: `https://github.com/lavanyabonagiri37-ui/EduNexaAI` (`main` branch, root directory contains `server.py`, `requirements.txt`, and `render.yaml`)

- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `uvicorn server:app --host 0.0.0.0 --port $PORT`
- **Health Check Path:** `/api/health`
- **Environment Variables:**
  - `PYTHON_VERSION=3.12.8`
  - `EDUNEXA_PERSIST_DIR=/var/data` (binds runtime SQLite database, `.token_secret`, and `uploads/logos/` to the mounted disk)
  - `EDUNEXA_TOKEN_SECRET` (auto-generated secret)
  - `EDUNEXA_ADMIN_EMAIL` / `EDUNEXA_ADMIN_PASSWORD` (set in Render Dashboard)
  - `GEMINI_API_KEY` (optional)

### Database Persistence Note (SQLite vs Render Disk / PostgreSQL)
- On first startup with `EDUNEXA_PERSIST_DIR=/var/data`, `db.py` automatically seeds `/var/data/data/edunexa.db` from the repository's `data/edunexa.db` so all 20 colleges, 100 courses, historical records, and live intelligence load immediately while persisting new student registrations, chats, feedback, uploaded logos, and admin edits across deploys.
- **Important:** Render Free Web Services use ephemeral storage (changes reset on spin-down/redeploy) and do not support Persistent Disks. A paid Render plan with a Persistent Disk (`render.yaml` uses `plan: starter` with `1 GB` disk at `/var/data`) — or migrating to PostgreSQL if scaling across multiple instances — is required for durable persistence in production.
