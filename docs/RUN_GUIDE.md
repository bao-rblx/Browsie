# Browsie — Run Guide

This guide covers running the Browsie backend, Chrome (Manifest V3) extension, back-office Trust Console, Docker stack, and evaluation harness from a fresh clone.

---

## 1. Prerequisites

- **Python** 3.11+ (tested with 3.12 / 3.14)
- **Node.js** 20+ and **npm**
- **Chromium** 116+ (Chrome, Edge, or Brave) for loading the unpacked extension
- **Docker** + **Docker Compose** (optional, for the PostgreSQL stack)

---

## 2. Backend Setup (Local SQLite)

```bash
cd backend
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
copy .env.example .env    # macOS/Linux: cp .env.example .env
```

Edit `backend/.env`:
- Leave `GEMINI_API_KEY` blank to use the deterministic offline `mock-1` model, or set a valid Gemini API key (`LLM_PROVIDER=gemini`).
- Set `ADMIN_PASSWORD` (default dev seed is `ChangeMe123!`).
- Optionally set `BROWSIE_API_TOKEN` if you want `X-Browsie-Token` enforcement.

Run tests, lint, and start the server:

```bash
ruff check app tests
pytest -q                                  # 80 passed
uvicorn app.main:app --reload --port 8000
```

Verify:
- Health: `http://localhost:8000/health`
- Config: `http://localhost:8000/config`
- Trust Console: `http://localhost:8000/admin` (sign in with `admin` / `ChangeMe123!`)

---

## 3. Chrome Extension Setup

```bash
cd extension
npm install    # vendors Tesseract.js into extension/vendor/
npm run lint   # syntax-checks extension JS modules
npm test       # 13 passed
```

Load in Chrome / Edge:
1. Open `chrome://extensions`.
2. Enable **Developer mode**.
3. Click **Load unpacked** and select `extension/`.
4. Accept the first-run privacy notice (`consent/consent.html`).
5. Browse any page, or right-click an image and choose **"Analyze with AI Filter"**.

UI preview without Chrome (`dev/serve.mjs`):
```bash
cd extension
node dev/serve.mjs
# Open http://localhost:4173/dev/
```

---

## 4. Docker Stack (FastAPI + PostgreSQL)

From the repository root:

```bash
docker compose up --build
```

Services:
- `backend`: FastAPI on `http://localhost:8000` (health check on `/health`)
- `db`: PostgreSQL 16 on port `5432` with `QueuePool` (`pool_size=10`, `max_overflow=20`)

---

## 5. Demo Seed (Optional)

To populate realistic 30-day detection logs, three operator accounts (`admin`, `analyst`, `reviewer`), global allowlist entries, feedback reports, and audit events:

```bash
cd backend
.venv\Scripts\python.exe ..\docs\tools\seed_demo.py
```

Sample accounts created by `seed_demo.py`:
- `admin` / `ChangeMe123!` (`ADMIN`)
- `analyst` / `AnalystPass123` (`ANALYST` — read-only)
- `reviewer` / `ReviewerPass123` (`ADMIN`)

---

## 6. Evaluation Harness (120 Samples)

Rebuild the 120-sample dataset & 26 PNGs (if needed):
```bash
backend\.venv\Scripts\python.exe eval\dataset\build_dataset.py
```

Run evaluation at `MEDIUM`, `HIGH`, and `LOW` sensitivity:
```bash
cd backend
.venv\Scripts\python.exe ..\eval\run_eval.py --sensitivity MEDIUM --json ..\eval\report_medium.json
.venv\Scripts\python.exe ..\eval\run_eval.py --sensitivity HIGH --configs HYBRID --json ..\eval\report_high.json
.venv\Scripts\python.exe ..\eval\run_eval.py --sensitivity LOW --configs HYBRID --json ..\eval\report_low.json
```

All predictions are saved in `evaluation_results` with `run_id`, `ruleset_version`, `prompt_version`, `model_version`, and `latency_ms`.
