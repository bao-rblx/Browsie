"""Public JSON API consumed by the browser extension."""
from __future__ import annotations

import base64
import binascii
import hashlib
import threading
import time
from collections import defaultdict, deque
from typing import Literal

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, Field, field_validator

from .. import db
from ..config import settings
from ..domain.exceptions import AppError, AuthError, PayloadError, ValidationError
from ..domain.models import SensitivityLevel
from ..services.detection_service import DetectionService
from ..state import get_detection_service

router = APIRouter()

_hits: dict[str, deque[float]] = defaultdict(deque)
_hits_lock = threading.Lock()


def guard(request: Request, x_browsie_token: str = Header(default="")) -> None:
    if settings.api_token and x_browsie_token != settings.api_token:
        raise AuthError("Invalid or missing X-Browsie-Token")
    key = request.client.host if request.client else "unknown"
    now = time.monotonic()
    with _hits_lock:
        q = _hits[key]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= settings.rate_limit_per_min:
            raise AppError("Rate limit exceeded", code="rate_limited", status_code=429)
        q.append(now)


class Common(BaseModel):
    url: str = Field(default="", max_length=2048)
    sensitivity: SensitivityLevel = SensitivityLevel.MEDIUM
    lang: Literal["vi", "en"] = "vi"
    allowlist: list[str] = Field(default_factory=list, max_length=500)


class TextIn(Common):
    text: str

    @field_validator("text")
    @classmethod
    def _validate_text(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("text must not be empty or whitespace-only")
        if len(v) > settings.max_text_chars:
            raise ValueError(f"text must be at most {settings.max_text_chars} characters")
        return v


class ImageIn(Common):
    imageBase64: str = Field(default="", description="Raw base64 or a data: URL")
    mimeType: str = "image/png"
    ocrText: str = Field(default="", max_length=8000)


class FeedbackIn(BaseModel):
    detectionId: int = Field(ge=1)
    suggestedLabel: str = Field(min_length=1, max_length=32)
    note: str = Field(default="", max_length=500)


def _decode_image(b64: str, mime: str) -> tuple[bytes | None, str]:
    if not b64:
        return None, mime
    if b64.startswith("data:"):
        header, _, b64 = b64.partition(",")
        mime = header[5:].split(";")[0] or mime
    if not mime.startswith("image/"):
        raise AppError("Only image/* payloads are accepted", field="mimeType", code="unsupported_media_type", status_code=415)
    try:
        data = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise PayloadError("imageBase64 is not valid base64", field="imageBase64") from exc
    if len(data) > settings.max_image_bytes:
        raise AppError("Image exceeds the 5 MiB limit", field="imageBase64", code="payload_too_large", status_code=413)
    return data, mime


@router.get("/health")
def health(svc: DetectionService = Depends(get_detection_service)):
    eng = svc.engine
    db_status = db.check_db_health()
    is_healthy = db_status.get("status") == "connected"
    return {
        "status": "ok" if is_healthy else "degraded",
        "llm": getattr(eng.llm, "model", "unknown"),
        "rulesetVersion": eng.ruleset.version,
        "database": db_status,
    }


@router.get("/config")
def config(svc: DetectionService = Depends(get_detection_service)):
    return svc.get_public_config()


@router.get("/stats")
def public_stats():
    return db.compute_stats(window_hours=24 * 30)


@router.post("/analyze-text", dependencies=[Depends(guard)])
def analyze_text(body: TextIn, svc: DetectionService = Depends(get_detection_service)):
    req, verdict, ms = svc.analyze_text(
        body.text,
        url=body.url,
        sensitivity=body.sensitivity,
        lang=body.lang,
        local_allowlist=body.allowlist,
    )
    return {**verdict.to_dict(), "requestId": req.id, "latencyMs": round(ms, 1)}


@router.post("/analyze-image", dependencies=[Depends(guard)])
def analyze_image(body: ImageIn, svc: DetectionService = Depends(get_detection_service)):
    image, mime = _decode_image(body.imageBase64, body.mimeType)
    if image is None and not body.ocrText.strip():
        raise ValidationError("Provide imageBase64 and/or ocrText", field="imageBase64")
    digest = hashlib.sha256(image or b"").hexdigest()
    req, verdict, ms = svc.analyze_image(
        digest,
        image_bytes=image,
        mime_type=mime,
        ocr_text=body.ocrText,
        url=body.url,
        sensitivity=body.sensitivity,
        lang=body.lang,
        local_allowlist=body.allowlist,
    )
    return {**verdict.to_dict(), "requestId": req.id, "latencyMs": round(ms, 1)}


@router.post("/feedback", dependencies=[Depends(guard)])
def submit_feedback(body: FeedbackIn, svc: DetectionService = Depends(get_detection_service)):
    fb = svc.submit_feedback(body.detectionId, body.suggestedLabel, body.note)
    return fb.to_dict()
