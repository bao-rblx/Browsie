# Delivery Plan — 5 Waves & 3-Member Package Split

Every wave corresponds to a milestone in the project lifecycle and ends with a PR review and release tag (`v0.1`, `v0.2`, `v1.0`). Each member works on a feature branch under their own Git account, opens a PR to `main`, and gets a review from a teammate.

- **Lưu Gia Bảo (`2474802010028` — 40%)**: Architecture, domain engine (`BR-01…BR-08`), services, Trust Console, evaluation harness, documentation
- **Trần Quang Minh (`2474802010241` — 33%)**: Content script & visual interventions, popup, options, consent, VI/EN i18n, accessibility
- **Nguyễn Trung Đức (`2474802010092` — 27%)**: Public/admin HTTP surface, 9-table DB & pooling, offscreen OCR host, Docker, CI, test infrastructure

---

## Wave 1 — Foundation, Domain Core & Database (`v0.1`)

| Member | Branch | Package / Files Owned | Verification |
|---|---|---|---|
| **Bảo** | `wave1/domain-core` | `backend/app/domain/models.py`, `default_rules.py`, `engine.py`, `cache.py`, `messages.py`, `exceptions.py`, `backend/tests/test_business_rules.py` | `pytest tests/test_business_rules.py` (26 passed) |
| **Đức** | `wave1/db-and-infra` | `backend/app/config.py`, `backend/app/db.py`, `backend/requirements.txt`, `backend/pyproject.toml`, `backend/.env.example`, `backend/tests/conftest.py`, `backend/tests/test_health_and_pool.py` | `pytest tests/test_health_and_pool.py` (3 passed) |
| **Minh** | `wave1/extension-lib` | `extension/manifest.json`, `extension/package.json`, `extension/eslint.config.js`, `extension/lib/rules.js`, `default-rules.js`, `policy.js`, `storage.js`, `i18n.js`, `extension/scripts/icons.mjs`, `icons/*` | `npm test` (core policy & parity tests pass) |

Tag after Wave 1 merges: `v0.1`

---

## Wave 2 — Extension Runtime, OCR & Public API (`v0.2`)

| Member | Branch | Package / Files Owned | Verification |
|---|---|---|---|
| **Minh** | `wave2/extension-ui` | `extension/content/content.js`, `content.css`, `extension/popup/*`, `extension/options/*`, `extension/consent/*`, `extension/shared/ui.css`, `extension/dev/*` | Preview via `node dev/serve.mjs` + manual DOM checks |
| **Đức** | `wave2/ocr-and-api` | `extension/offscreen/*`, `extension/scripts/vendor.mjs`, `extension/background.js`, `extension/lib/api.js`, `backend/app/llm.py`, `backend/app/api/public.py`, `backend/tests/test_api.py` | `pytest tests/test_api.py` (14 passed) + `npm run lint` |
| **Bảo** | `wave2/detection-service` | `backend/app/services/detection_service.py`, `backend/app/state.py`, `backend/app/main.py` | `GET /health`, `GET /config`, `/analyze-text`, `/analyze-image` pass |

Tag after Wave 2 merges: `v0.2`

---

## Wave 3 — Security, RBAC, Admin Console & Feedback Loop

| Member | Branch | Package / Files Owned | Verification |
|---|---|---|---|
| **Bảo** | `wave3/services-and-console` | `backend/app/domain/security.py`, `backend/app/services/auth_service.py`, `admin_service.py`, `backend/app/web/console.py`, `backend/app/web/templates/*`, `backend/app/web/static/console.css`, `backend/tests/test_admin_service.py`, `test_console.py` | `pytest tests/test_admin_service.py tests/test_console.py` (21 passed) |
| **Đức** | `wave3/admin-api-and-security` | `backend/app/api/admin.py`, `backend/tests/test_security.py`, `backend/tests/test_auth_rbac.py` | `pytest tests/test_security.py tests/test_auth_rbac.py` (16 passed) |
| **Minh** | `wave3/feedback-and-allowlist` | Update `popup/popup.js`, `popup.css`, `options/options.html`, `options.js`, `options.css`, `content/content.js`, `lib/i18n.js`, `lib/policy.js`, `dev/chrome-stub.js`, `extension/tests/policy.test.js`, `rules_extended.test.js` | `npm test` (13 passed) |

---

## Wave 4 — Evaluation Dataset, Containers & CI

| Member | Branch | Package / Files Owned | Verification |
|---|---|---|---|
| **Minh** | `wave4/eval-dataset` | `eval/dataset/build_dataset.py`, `eval/dataset/seed.jsonl`, `eval/dataset/images/*.png` (120 balanced samples, 26 PNGs) | Dataset counts verified: 30/class, 60 EN / 60 VI |
| **Đức** | `wave4/docker-and-ci` | `Dockerfile`, `compose.yaml`, `.dockerignore`, `.gitattributes`, `.github/workflows/ci.yml` | `ruff check`, `pytest`, `npm test`, Docker build check pass |
| **Bảo** | `wave4/eval-analysis` | `eval/run_eval.py`, `eval/report_low.json`, `eval/report_medium.json`, `eval/report_high.json`, `docs/tools/seed_demo.py` | `eval/run_eval.py` passes macro P/R/FPR targets at MEDIUM/HIGH |

---

## Wave 5 — Documentation, Final Verification & Release (`v1.0`)

| Member | Branch | Package / Files Owned | Verification |
|---|---|---|---|
| **Bảo** | `wave5/docs-and-report` | `README.md`, `WAVES.md`, `docs/RUN_GUIDE.md`, `docs/WEEK7_SELF_CHECK.md` | Fresh-clone walkthrough matches `RUN_GUIDE.md` |
| **Đức** | `wave5/test-log-and-release` | `docs/TEST_CASES.md` (`TC-01…TC-43`, `D-01…D-09`), full regression check | `ruff check` (0 errors), `pytest -q` (80 passed), `npm test` (13 passed) |
| **Minh** | `wave5/ui-final-polish` | Extension version bump (`manifest.json` 1.0.0), UI polish & accessibility check across popup/options/consent/content | All 4 extension surfaces verified |

Tag after Wave 5 merges: `v1.0`

---

## Standard Git Workflow per Wave

```bash
git checkout main && git pull
git checkout -b waveX/<your-task>
# stage only the files in your assigned package:
git add <your-files>
git commit -m "<imperative summary of change>"
git push -u origin waveX/<your-task>
gh pr create --base main
# teammate reviews and merges via GitHub PR
```

After Wave 1, Wave 2, and Wave 5 merge to `main`, the team leader tags the release:
```bash
git checkout main && git pull
git tag v0.1 && git push origin v0.1   # after Wave 1
git tag v0.2 && git push origin v0.2   # after Wave 2
git tag v1.0 && git push origin v1.0   # after Wave 5
```
