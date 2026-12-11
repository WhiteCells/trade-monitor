"""Admin settings: inspect and change what the collector tracks.

Reads are public (the admin page must render before a token is entered).
Writes require a Bearer token when ADMIN_TOKEN is set; without it they are
disabled entirely so an exposed deployment cannot be reconfigured remotely.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status

from trade.application.services.settings_service import SettingsError, SettingsService
from trade.interfaces.api.auth import require_admin
from trade.interfaces.api.dependencies import app_config, settings_service
from trade.interfaces.api.schemas import AdminWriteStatus, SettingsResponse, SettingsUpdate

logger = logging.getLogger("trade.admin")
router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/settings", response_model=SettingsResponse, summary="Current collection settings")
def read_settings(request: Request, service: SettingsService = Depends(settings_service)) -> dict[str, Any]:
    config = app_config(request)
    payload = service.public()
    payload["write_enabled"] = bool(config.server.admin_write and config.server.admin_token)
    return payload


@router.put("/settings", response_model=SettingsResponse, summary="Save and hot-apply settings")
def update_settings(
    request: Request,
    body: SettingsUpdate,
    service: SettingsService = Depends(settings_service),
) -> dict[str, Any]:
    config = app_config(request)
    require_admin(request, config)
    try:
        payload = service.update(body.model_dump(exclude_unset=True), config)
    except SettingsError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    request.app.state.config = service.config
    payload["write_enabled"] = True
    return payload


@router.get("/write", response_model=AdminWriteStatus, summary="Whether writes are enabled")
def write_status(request: Request) -> dict[str, Any]:
    config = app_config(request)
    return {
        "write_enabled": bool(config.server.admin_write and config.server.admin_token),
        "token_required": bool(config.server.admin_token),
    }
