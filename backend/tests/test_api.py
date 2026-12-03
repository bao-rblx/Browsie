"""HTTP-level tests for the public FastAPI endpoints (14 tests)."""
import base64
import struct
import zlib

import pytest
from fastapi.testclient import TestClient

from app.main import app


def _png() -> bytes:
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00"))
        + chunk(b"IEND", b"")
    )


PNG_B64 = base64.b64encode(_png()).decode()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"
    assert "database" in r.json()


def test_text_gambling_flagged_without_llm(client):
    r = client.post("/analyze-text", json={"text": "Kèo bóng 88 – nhà cái uy tín, thắng lớn"})
    body = r.json()
    assert r.status_code == 200
    assert body["label"] == "GAMBLING_AD" and body["llmCalled"] is False
    assert isinstance(body.get("detectionId"), int)


def test_text_benign(client):
    r = client.post("/analyze-text", json={"text": "The city council approved the new park budget today."})
    assert r.status_code == 200 and r.json()["label"] == "BENIGN"


def test_text_allowlist(client):
    r = client.post(
        "/analyze-text",
        json={"text": "nhà cái fb88", "url": "https://news.example.com/a", "allowlist": ["example.com"]},
    )
    assert r.status_code == 200 and r.json()["label"] == "BENIGN"
    assert r.json()["modelVersion"] == "allowlist"


def test_image_without_ocr_still_analysed(client):
    r = client.post("/analyze-image", json={"imageBase64": PNG_B64, "ocrText": ""})
    assert r.status_code == 200 and r.json()["llmCalled"] is True


def test_image_data_url_accepted(client):
    r = client.post(
        "/analyze-image",
        json={"imageBase64": "data:image/png;base64," + PNG_B64, "ocrText": "Kèo bóng 88 - nhà cái"},
    )
    assert r.status_code == 200 and r.json()["label"] == "GAMBLING_AD"


def test_image_empty_rejected_422_naming_field(client):
    r = client.post("/analyze-image", json={"imageBase64": "", "ocrText": ""})
    assert r.status_code == 422
    assert r.json()["error"]["field"] == "imageBase64"


def test_image_bad_base64_rejected(client):
    r = client.post("/analyze-image", json={"imageBase64": "not base64!!"})
    assert r.status_code == 400
    assert r.json()["error"]["field"] == "imageBase64"


def test_image_wrong_mime_rejected(client):
    r = client.post("/analyze-image", json={"imageBase64": "data:text/html;base64," + PNG_B64})
    assert r.status_code == 415


def test_text_blank_and_overlong_rejected_422(client):
    r_blank = client.post("/analyze-text", json={"text": "   "})
    assert r_blank.status_code == 422
    assert r_blank.json()["error"]["field"] == "text"

    r_long = client.post("/analyze-text", json={"text": "x" * 8001})
    assert r_long.status_code == 422
    assert r_long.json()["error"]["field"] == "text"


def test_lang_param(client):
    vi = client.post("/analyze-text", json={"text": "nhà cái fb88 uy tín"}).json()
    en = client.post("/analyze-text", json={"text": "nhà cái fb88 uy tín", "lang": "en"}).json()
    assert "cờ bạc" in vi["rationale"]
    assert "Gambling" in en["rationale"]
    assert client.post("/analyze-text", json={"text": "x", "lang": "fr"}).status_code == 422


def test_feedback_valid_duplicate_same_label_and_missing(client):
    det = client.post("/analyze-text", json={"text": "Kiếm tiền online tại nhà 5 triệu/ngày, Zalo: 0901 234 567"})
    det_id = det.json()["detectionId"]

    same = client.post("/feedback", json={"detectionId": det_id, "suggestedLabel": "SPAM"})
    assert same.status_code == 422

    ok = client.post("/feedback", json={"detectionId": det_id, "suggestedLabel": "BENIGN", "note": "Quoted example"})
    assert ok.status_code == 200 and ok.json()["status"] == "OPEN"

    dup = client.post("/feedback", json={"detectionId": det_id, "suggestedLabel": "BENIGN"})
    assert dup.status_code == 409

    missing = client.post("/feedback", json={"detectionId": 999999, "suggestedLabel": "BENIGN"})
    assert missing.status_code == 404


def test_stats_endpoint(client):
    r = client.get("/stats")
    assert r.status_code == 200
    body = r.json()
    assert "total" in body and "byLabel" in body and "latencyP50Ms" in body


def test_config_includes_global_allowlist(client):
    r = client.get("/config")
    assert r.status_code == 200
    assert isinstance(r.json().get("globalAllowlist"), list)
