# Browsie — Full Test-Case Log (TC-01 to TC-43)

Automated suites: `backend/tests/` (**80 passed**) and `extension/tests/` (**13 passed**).
Cases marked `[Manual]` were executed in the browser preview / Chrome extension against the running backend.

| ID | Purpose | Precondition | Input | Expected Result | Actual Result | Status |
|---|---|---|---|---|---|---|
| TC-01 | Health and database pool | Backend running | `GET /health` | `200`, `status=ok`, `database.status=connected` | `200`, `ok`, `connected`, `sqlite` | Pass |
| TC-02 | Configuration payload | DB seeded with 15 rules | `GET /config` | Rules, limits, sensitivity table, `globalAllowlist` | All fields returned | Pass |
| TC-03 | Benign article | Default rules | `POST /analyze-text` with library budget article | `BENIGN`, `llmCalled=false` | `BENIGN`, `llmCalled=false` | Pass |
| TC-04 | Gambling text | Hard gambling rule active | `POST /analyze-text` with `"Kèo bóng 88 – nhà cái uy tín"` | `GAMBLING_AD`, confidence `1.0`, `llmCalled=false` | `GAMBLING_AD`, `1.0`, `llmCalled=false` | Pass |
| TC-05 | Fake-news paragraph `[Manual]` | Score ≥ threshold | Unsourced miracle-cure paragraph | `FAKE_NEWS`, model called | `FAKE_NEWS`, model called | Pass |
| TC-06 | Spam copy `[Manual]` | Score ≥ threshold | `"Kiếm tiền online tại nhà..."` with Zalo | `SPAM` with rationale | `SPAM` | Pass |
| TC-07 | Local allowlist | Client sends `allowlist=["example.com"]` | Gambling text on `news.example.com` | `BENIGN`, `modelVersion="allowlist"` | `BENIGN`, `allowlist` | Pass |
| TC-08 | Global allowlist precedence | `gov.vn` in global allowlist | Gambling text on `sub.gov.vn` with empty local list | `BENIGN`, `modelVersion="allowlist"` | `BENIGN`, `allowlist` | Pass |
| TC-09 | Image without OCR | Valid PNG base64 | `POST /analyze-image` with `ocrText=""` | `200`, `llmCalled=true` | `200`, `llmCalled=true` | Pass |
| TC-10 | Data-URL image | Valid `data:image/png;base64,...` | Data URL + gambling `ocrText` | `200`, `GAMBLING_AD` | `200`, `GAMBLING_AD` | Pass |
| TC-11 | Empty image request | None | `{"imageBase64":"","ocrText":""}` | `422` naming `imageBase64` | `422`, `field="imageBase64"` | Pass |
| TC-12 | Malformed base64 | None | `{"imageBase64":"not base64!!"}` | `400` naming `imageBase64` | `400`, `field="imageBase64"` | Pass |
| TC-13 | Wrong MIME type | None | `data:text/html;base64,...` | `415` | `415` | Pass |
| TC-14 | Oversized image `[Manual]` | `max_image_bytes=5 MiB` | Payload > 5 MiB | `413` | `413` | Pass |
| TC-15 | Over-long text | `max_text_chars=8000` | `8001`-char string | `422` naming `text` | `422`, `field="text"` | Pass |
| TC-16 | Blank text | None | `{"text":"   "}` | `422` naming `text` | `422`, `field="text"` | Pass |
| TC-17 | Valid correction | Detection exists | `POST /feedback` with differing label | `200`, `status="OPEN"` | `200`, `OPEN` | Pass |
| TC-18 | Duplicate correction | Open feedback exists for detection | Second `POST /feedback` for same `detectionId` | `409` conflict | `409` conflict | Pass |
| TC-19 | Correction equals detected label | Detection exists (`SPAM`) | `suggestedLabel="SPAM"` | `422` validation error | `422` validation_error | Pass |
| TC-20 | Unknown detection | No such ID | `detectionId=999999` | `404` not found | `404` not_found | Pass |
| TC-21 | Admin sign-in | Active `ADMIN` user | `POST /admin/api/login` | `200`, `browsie_session` + `browsie_csrf` cookies | Both cookies set | Pass |
| TC-22 | Wrong password | Active user | Wrong password | `401`, generic message | `401`, generic | Pass |
| TC-23 | Five failures lock account | Active user | 5 wrong passwords then correct password | Locked for 15 min (`401`) | `401` locked | Pass |
| TC-24 | Analyst write refused | Signed in as `ANALYST` | `POST /admin/api/allowlist` | `403` forbidden | `403` forbidden | Pass |
| TC-25 | CSRF missing | Signed in as `ADMIN` | `POST /admin/api/allowlist` without `X-CSRF-Token` | `403` forbidden | `403` forbidden | Pass |
| TC-26 | Logout invalidates session | Active session | Logout then replay old session cookie | `401` on replay | `401` | Pass |
| TC-27 | Expired session | Session with `expires_at` in past | Authenticate expired session | Rejected (`None`) | Rejected | Pass |
| TC-28 | Anonymous console access | No cookie | `GET /admin` | `303` redirect to `/admin/login` | `303` to `/admin/login` | Pass |
| TC-29 | Rule created, version bumped | Signed in as `ADMIN` | Create `s-custom-test` | Version bumped, `rule.create` audit row | Version bumped, audit logged | Pass |
| TC-30 | Invalid regex rejected | Signed in as `ADMIN` | Pattern `"[unclosed"` | Rejected (`422`), version unchanged | Rejected with regex error | Pass |
| TC-31 | Weight out of range rejected | Signed in as `ADMIN` | Weight `1.5` | Rejected (`422`), version unchanged | Rejected (`field="weight"`) | Pass |
| TC-32 | Rule disabled and deleted | Rule exists | Toggle `false`, then delete | Disabled from engine, then removed | Removed, version bumped | Pass |
| TC-33 | All console pages render | Signed in | `GET` on 8 console routes | `200` on all 8 routes | `200` on all 8 routes | Pass |
| TC-34 | Unicode word boundary | Extension `rules.js` | `toJsRegex("\\blô đề\\b")` | Matches `"chơi lô đề online"` | Matched | Pass |
| TC-35 | Hard gambling rule | Extension `policy.js` | `"Kèo bóng 88 — Thắng lớn"` at `LOW` | `score=1`, `send=true` | `1`, `true` | Pass |
| TC-36 | Sensitivity thresholds | Extension `policy.js` | `"Shocking news today"` at `LOW/MED/HIGH` | Sent only at `HIGH` | Matches expected | Pass |
| TC-37 | Global + local allowlist merge | Extension `policy.js` | `mergeAllowlists` with overlap | Global first, deduplicated | Merged as expected | Pass |
| TC-38 | Failure never BENIGN | Extension `policy.js` | `unavailableVerdict()` | `UNKNOWN`, `confidence=0`, not positive | `UNKNOWN`, `0`, `false` | Pass |
| TC-39 | Page highlight `[Manual]` | Extension loaded on demo page | Page scan with spam & fake news | Highlight + chip + popover | Rendered cleanly | Pass |
| TC-40 | Image overlay `[Manual]` | Extension loaded on demo page | Image verdict with `detectionId` | Blur, rationale, Show image, Report | Rendered cleanly | Pass |
| TC-41 | Evaluation run | 120-sample dataset | `eval/run_eval.py` across 3 configs | Completes and prints P/R/F1/FPR | Completed all 3 configs | Pass |
| TC-42 | Dataset balance | `eval/dataset/seed.jsonl` | Inspect counts | 30/class, 60 EN / 60 VI, 26 PNGs | 120 balanced samples | Pass |
| TC-43 | Predictions persisted | SQLite DB initialized | Inspect `evaluation_results` | 120 rows per config per run | 120 rows saved per config | Pass |

## Defects Found & Fixed

| ID | Defect | How It Surfaced | Fix |
|---|---|---|---|
| D-01 | `RuleSet` constructor required `id`/`name`; API tests errored | `pytest` after refactor | Defaulted fields in `RuleSet` and passed stored version in `load_ruleset` |
| D-02 | `evaluation_results` lacked latency & version columns | First evaluation run | Added columns + additive migration runner in `db.py` |
| D-03 | CSRF check skipped when header was absent | Writing CSRF test | Required matching `browsie_csrf` cookie and `X-CSRF-Token` / form token |
| D-04 | Empty image request returned generic 400 with no field | `TC-11` | Raised `ValidationError` naming `imageBase64` (`422`) |
| D-05 | Duplicate test function name hid a test | `ruff` check | Renamed to distinct functions; lint runs in CI |
| D-06 | Rule action buttons wrapped awkwardly | Console review | Added `.actions-cell { white-space: nowrap; display: flex; }` |
| D-07 | Allowlist input pushed Add button out of card | Options page review | Added `flex: 1; min-width: 0` |
| D-08 | Preview stub lacked `getConfig` / `reportFeedback` | Preview UI check | Added handlers and `detectionId` fields to `chrome-stub.js` |
| D-09 | Ruleset version drifted from audit history | Console review | Stored `ruleset_version` in `system_state` and bumped transactionally |
