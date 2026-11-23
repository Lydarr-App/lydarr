from __future__ import annotations
from typing import Any
from app.core.settings_store import get_app_settings


def outbound_options(transport: Any | None = None) -> dict[str, Any]:
    if transport is not None:
        return {"transport": transport}
    settings = get_app_settings()
    options: dict[str, Any] = {"verify": settings.verify_certificates}
    if settings.outbound_proxy.strip():
        options["proxy"] = settings.outbound_proxy.strip()
    return options
