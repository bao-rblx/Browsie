"""Shared application service container initialised during FastAPI lifespan."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .services.admin_service import AdminService
from .services.auth_service import AuthService
from .services.detection_service import DetectionService


@dataclass
class AppContainer:
    detection: Optional[DetectionService] = None
    auth: Optional[AuthService] = None
    admin: Optional[AdminService] = None


container = AppContainer()


def get_detection_service() -> DetectionService:
    assert container.detection is not None, "Application not initialised"
    return container.detection


def get_auth_service() -> AuthService:
    assert container.auth is not None, "Application not initialised"
    return container.auth


def get_admin_service() -> AdminService:
    assert container.admin is not None, "Application not initialised"
    return container.admin
