"""FastAPI entrypoint: wires domain engine, services, public API, admin API and Jinja2 console.

Run:  uvicorn app.main:app --reload --port 8000
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import db
from .api.admin import router as admin_api_router
from .api.public import router as public_api_router
from .config import settings
from .domain.engine import DetectionEngine
from .domain.exceptions import AppError
from .llm import build_llm
from .services.admin_service import AdminService
from .services.auth_service import AuthService
from .services.detection_service import DetectionService
from .state import container
from .web.console import router as console_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def _wire_services() -> None:
    db.init_db()
    engine = DetectionEngine(db.load_ruleset(), build_llm())
    detection = DetectionService(engine)
    container.detection = detection
    container.auth = AuthService()
    container.admin = AdminService(detection)


@asynccontextmanager
async def lifespan(_: FastAPI):
    _wire_services()
    yield


app = FastAPI(title="Browsie API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o for o in settings.cors_origins if "*" not in o],
    allow_origin_regex=r"^chrome-extension://[a-p]{32}$",
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "X-Browsie-Token", "X-CSRF-Token"],
)


@app.exception_handler(AppError)
async def handle_app_error(_: Request, exc: AppError):
    return JSONResponse(status_code=exc.status_code, content=exc.to_envelope())


@app.exception_handler(RequestValidationError)
async def handle_validation_error(_: Request, exc: RequestValidationError):
    errs = exc.errors()
    first = errs[0] if errs else {}
    loc = [str(p) for p in first.get("loc", ()) if p not in ("body", "query", "path")]
    field = loc[-1] if loc else ""
    msg = first.get("msg", "Invalid request payload")
    return JSONResponse(
        status_code=422,
        content={"error": {"code": "validation_error", "message": msg, "field": field}},
    )


static_dir = Path(__file__).resolve().parent / "web" / "static"
app.mount("/admin/static", StaticFiles(directory=str(static_dir)), name="admin_static")

app.include_router(public_api_router)
app.include_router(admin_api_router)
app.include_router(console_router)
