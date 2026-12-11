"""Optional bearer-token protection for write endpoints.

Read endpoints are open; the admin page's save action requires a token when
server.admin_token (config.toml) is configured. Without a token the API
refuses write calls unless the operator explicitly opted into open admin
access, so a public deployment cannot be reconfigured by anyone.
"""

from __future__ import annotations

import hmac

from fastapi import HTTPException, Request, status

from trade.infrastructure.config import AppConfig


def require_admin(request: Request, config: AppConfig) -> None:
    if not config.server.admin_write:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="后台写操作已关闭：server.admin_write = false",
        )
    configured = config.server.admin_token
    if not configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="后台设置保存功能未启用",
        )
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="请输入管理口令",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not hmac.compare_digest(token.strip(), configured):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="管理口令无效")
