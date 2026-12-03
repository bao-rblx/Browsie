"""Detection use cases: text/image classification, global allowlist merge (BR-12),
ruleset reload and correction submission (BR-11).
"""
from __future__ import annotations

import logging
import time
from typing import Iterable, Optional

from .. import db
from ..config import settings
from ..domain.engine import DetectionEngine
from ..domain.exceptions import ConflictError, NotFoundError, ValidationError
from ..domain.models import (
    AllowlistEntry,
    DetectionRequest,
    Feedback,
    Label,
    SensitivityLevel,
    SensitivityProfile,
    SourceType,
    Verdict,
)
from ..llm import PROMPT_VERSION

log = logging.getLogger(__name__)


def _parse_local_allowlist(domains: Iterable[str]) -> list[AllowlistEntry]:
    out: list[AllowlistEntry] = []
    for d in domains:
        try:
            out.append(AllowlistEntry(d))
        except ValueError:
            pass
    return out


class DetectionService:
    def __init__(self, engine: DetectionEngine) -> None:
        self.engine = engine

    def _merged_allowlist(self, local_domains: Iterable[str]) -> list[AllowlistEntry]:
        """BR-12: admin-managed global allowlist is merged ahead of the browser's local list."""
        global_entries = db.load_allowlist_entries()
        local_entries = _parse_local_allowlist(local_domains)
        seen = {e.domain for e in global_entries}
        merged = list(global_entries)
        for e in local_entries:
            if e.domain not in seen:
                seen.add(e.domain)
                merged.append(e)
        return merged

    def analyze_text(
        self,
        text: str,
        *,
        url: str = "",
        sensitivity: SensitivityLevel = SensitivityLevel.MEDIUM,
        lang: str = "vi",
        local_allowlist: Iterable[str] = (),
    ) -> tuple[DetectionRequest, Verdict, float]:
        t0 = time.perf_counter()
        req = DetectionRequest(SourceType.TEXT, text[: settings.max_text_chars], url=url)
        profile = SensitivityProfile.for_level(sensitivity)
        verdict = self.engine.analyze(req, profile, self._merged_allowlist(local_allowlist), lang=lang)
        ms = (time.perf_counter() - t0) * 1000
        det_id = db.add_detection(
            req.source_type,
            verdict.label,
            verdict.confidence,
            req.domain,
            verdict.llm_called,
            verdict.cache_hit,
            ms,
            verdict.model_version,
        )
        verdict.detection_id = det_id
        return req, verdict, ms

    def analyze_image(
        self,
        digest: str,
        *,
        image_bytes: Optional[bytes],
        mime_type: str = "image/png",
        ocr_text: str = "",
        url: str = "",
        sensitivity: SensitivityLevel = SensitivityLevel.MEDIUM,
        lang: str = "vi",
        local_allowlist: Iterable[str] = (),
    ) -> tuple[DetectionRequest, Verdict, float]:
        t0 = time.perf_counter()
        req = DetectionRequest(SourceType.IMAGE, digest, ocr_text=ocr_text, url=url, user_initiated=True)
        profile = SensitivityProfile.for_level(sensitivity)
        verdict = self.engine.analyze(
            req,
            profile,
            self._merged_allowlist(local_allowlist),
            image_bytes=image_bytes,
            mime_type=mime_type,
            lang=lang,
        )
        ms = (time.perf_counter() - t0) * 1000
        det_id = db.add_detection(
            req.source_type,
            verdict.label,
            verdict.confidence,
            req.domain,
            verdict.llm_called,
            verdict.cache_hit,
            ms,
            verdict.model_version,
        )
        verdict.detection_id = det_id
        return req, verdict, ms

    def reload_rules(self) -> str:
        """Reload enabled rules from DB and clear the verdict cache so changes take effect immediately."""
        ruleset = db.load_ruleset()
        self.engine.ruleset = ruleset
        self.engine.cache.clear()
        return ruleset.version

    def get_public_config(self) -> dict:
        eng = self.engine
        return {
            "rulesetVersion": eng.ruleset.version,
            "promptVersion": PROMPT_VERSION,
            "maxTextChars": settings.max_text_chars,
            "maxImageBytes": settings.max_image_bytes,
            "sensitivity": {
                lvl.value: {"ruleThreshold": p.rule_threshold, "llmThreshold": p.llm_threshold}
                for lvl in SensitivityLevel
                for p in [SensitivityProfile.for_level(lvl)]
            },
            "globalAllowlist": [e["domain"] for e in db.list_allowlist()],
            "rules": [
                {"id": r.id, "pattern": r.pattern, "weight": r.weight, "category": r.category.value}
                for r in eng.ruleset.rules
                if r.enabled
            ],
        }

    def submit_feedback(self, detection_id: int, suggested_label: str, note: str = "") -> Feedback:
        record = db.get_detection(detection_id)
        if record is None:
            raise NotFoundError("That detection does not exist", field="detectionId")
        try:
            suggested = Label(str(suggested_label).upper())
        except ValueError as exc:
            raise ValidationError(
                "Suggested label must be BENIGN, SPAM, FAKE_NEWS or GAMBLING_AD",
                field="suggestedLabel",
            ) from exc
        if suggested in (Label.UNKNOWN,):
            raise ValidationError("Suggested label cannot be UNKNOWN", field="suggestedLabel")
        if db.has_open_feedback(detection_id):
            raise ConflictError(
                "This detection has already been reported; an analyst will review it.",
                field="detectionId",
            )
        try:
            feedback = db.add_feedback(detection_id, record.label, suggested, note)
        except ValueError as exc:
            raise ValidationError(str(exc), field="suggestedLabel") from exc
        log.info(
            "feedback %s recorded for detection %s: %s -> %s",
            feedback.id,
            detection_id,
            record.label.value,
            suggested.value,
        )
        return feedback
