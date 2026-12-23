from __future__ import annotations
import os
from fastapi.responses import FileResponse
from starlette.types import Receive, Scope, Send


class DescriptorResponse(FileResponse):
    def __init__(self, fd: int, media_type: str, filename: str | None = None) -> None:
        super().__init__(
            f"/proc/self/fd/{fd}",
            media_type=media_type,
            headers={"Cache-Control": "private"},
            stat_result=os.fstat(fd),
            filename=filename,
        )
        self._fd = fd

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        extensiones = {
            clave: valor
            for clave, valor in scope.get("extensions", {}).items()
            if clave != "http.response.pathsend"
        }
        try:
            await super().__call__({**scope, "extensions": extensiones}, receive, send)
        finally:
            os.close(self._fd)
