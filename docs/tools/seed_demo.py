"""Seed a realistic 30-day demo database for Browsie Trust Console screenshots and manual QA.

Usage (from backend/):
    .venv/Scripts/python.exe ../docs/tools/seed_demo.py
"""
from __future__ import annotations

import hashlib
import random
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app import db  # noqa: E402
from app.domain.models import Label, Role, RuleCategory, SourceType  # noqa: E402
from app.domain.security import hash_password  # noqa: E402


def main() -> None:
    db.init_db()
    now = time.time()
    rng = random.Random(42)

    # 1. Seed accounts (admin already exists from init_db)
    for username, display_name, pw, role in [
        ("analyst", "Tran Quang Minh", "AnalystPass123", Role.ANALYST),
        ("reviewer", "Nguyen Trung Duc", "ReviewerPass123", Role.ADMIN),
    ]:
        if db.get_user_by_username(username) is None:
            db.create_user(username, display_name, hash_password(pw), role, actor="admin", ip="127.0.0.1")

    # 2. Seed global allowlist
    for domain, reason in [
        ("gov.vn", "Government domain"),
        ("vnexpress.net", "Verified news publisher"),
        ("wikipedia.org", "Reference material"),
    ]:
        db.add_allowlist_entry(domain, reason, actor="admin", ip="127.0.0.1")

    # 3. Seed 120 detection logs across 30 days
    domains = ["kenh-tin-nong.example", "forum.example.com", "blog.example.org", "news-daily.example"]
    with db.session_scope() as session:
        if session.query(db.DetectionLog).count() == 0:
            dist = (
                [(Label.BENIGN, 58)]
                + [(Label.SPAM, 22)]
                + [(Label.FAKE_NEWS, 18)]
                + [(Label.GAMBLING_AD, 22)]
            )
            entries = [lbl for lbl, n in dist for _ in range(n)]
            rng.shuffle(entries)
            for i, lbl in enumerate(entries):
                is_img = (i % 4 == 0) and i < 136
                src = SourceType.IMAGE if is_img else SourceType.TEXT
                llm_called = lbl in (Label.SPAM, Label.FAKE_NEWS) and (i % 3 != 0)
                cache_hit = (i % 17 == 0)
                lat = round(rng.uniform(110.0, 740.0), 1) if llm_called else round(rng.uniform(0.4, 2.5), 1)
                session.add(
                    db.DetectionLog(
                        timestamp=now - rng.uniform(1800, 29 * 86400),
                        source_type=src.value,
                        label=lbl.value,
                        confidence=round(rng.uniform(0.68, 0.98), 2),
                        url_hash=hashlib.sha256(domains[i % len(domains)].encode()).hexdigest(),
                        llm_called=llm_called,
                        cache_hit=cache_hit,
                        latency_ms=lat,
                        model_version="mock-1" if llm_called else "rules",
                    )
                )

    # 4. Seed 3 open feedback rows
    detections = db.list_detections(limit=20)
    positives = [d for d in detections if d.label in (Label.SPAM, Label.FAKE_NEWS)]
    for det in positives[:3]:
        if not db.has_open_feedback(det.id):
            db.add_feedback(det.id, det.label, Label.BENIGN, "This is a quoted news article about scams, not an advert.")

    # 5. Bump ruleset version via a real rule update so audit trail & version match 1.0.x
    db.upsert_rule(
        "s-crypto",
        r"(x\d{2,}\s*l[oợ]i\s*nhu[aậ]n|guaranteed\s+returns?|double\s+your\s+(money|bitcoin))",
        0.6,
        RuleCategory.SPAM,
        True,
        "Guaranteed return investment spam",
        actor="admin",
        ip="127.0.0.1",
    )
    print("Demo database seeded cleanly.")


if __name__ == "__main__":
    main()
