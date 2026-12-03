# Browsie — Multimodal AI Browser Extension for Text & Image Spam Detection

Chrome (Manifest V3) extension + FastAPI backend and Trust Console that detects spam, fake news, and image-embedded gambling ads using a local rule pre-filter, on-device OCR (Tesseract.js), and Google Gemini.

## Team & Roles (72ITSE41704 · Group 261_72ITSE41704_01)

| Member | Student ID | Role & Owned Modules | Share |
|---|---|---|---|
| **Lưu Gia Bảo** (Leader) | `2474802010028` | Architecture, domain engine (`BR-01…BR-08`), services, Trust Console, evaluation harness, documentation | 40% |
| **Trần Quang Minh** | `2474802010241` | Content script & reversible interventions, popup, options, consent, VI/EN i18n, accessibility | 33% |
| **Nguyễn Trung Đức** | `2474802010092` | Public & admin API endpoints, 9-table DB & pooling, offscreen Tesseract OCR, Docker, CI, test setup | 27% |

## Repository Structure

```text
backend/       FastAPI app (domain/, services/, api/, web/ Jinja2 console, db.py) + 80 pytest tests
extension/     Chrome MV3 extension (content/, background.js, offscreen/, popup/, options/, consent/, lib/) + 13 node tests
eval/          120-sample balanced dataset (EN/VI, 26 PNGs) + evaluation harness (RULE_ONLY vs LLM_ONLY vs HYBRID)
docs/          Run guide (RUN_GUIDE.md), full test log (TEST_CASES.md), Week-7 self-check, demo seeder
Dockerfile     Multi-stage Python 3.12 container image
compose.yaml   FastAPI + PostgreSQL 16 stack with health check
```

## Quick Start

### 1. Backend & Trust Console

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate              # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env              # set GEMINI_API_KEY (leave blank to use offline mock-1)
ruff check app tests
pytest -q                           # 80 passed
uvicorn app.main:app --reload --port 8000
```

- **Public API**: `GET /health`, `GET /config`, `GET /stats`, `POST /analyze-text`, `POST /analyze-image`, `POST /feedback`
- **Trust Console**: `http://localhost:8000/admin`
- **Sample local accounts** (after running `docs/tools/seed_demo.py`):
  - `admin` / `ChangeMe123!` (`ADMIN`)
  - `analyst` / `AnalystPass123` (`ANALYST` — read-only)
  - `reviewer` / `ReviewerPass123` (`ADMIN`)

### 2. Extension

```bash
cd extension
npm install                         # vendors Tesseract.js into extension/vendor/
npm run lint
npm test                            # 13 passed
```

Load in Chrome/Edge: `chrome://extensions` → **Developer mode** → **Load unpacked** → select `extension/`.

### 3. Docker Stack (PostgreSQL)

```bash
docker compose up --build
```

### 4. Evaluation (120 Samples)

```bash
cd backend
.venv\Scripts\python.exe ..\eval\run_eval.py --sensitivity MEDIUM --json ..\eval\report_medium.json
```

See [docs/RUN_GUIDE.md](docs/RUN_GUIDE.md) for detailed setup, [docs/TEST_CASES.md](docs/TEST_CASES.md) for `TC-01…TC-43`, and [WAVES.md](WAVES.md) for the 5-wave delivery breakdown across all three team members.
