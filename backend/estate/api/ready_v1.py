"""GET /api/estate/ready: publik; hanya kode masalah dan angka peringatan (R6)."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

router = APIRouter(prefix="/api/estate", tags=["estate"])


@router.get("/ready", openapi_extra={"x-authz": "public", "x-money": False, "x-scope": "none"})
async def ready() -> JSONResponse:
    from estate import public_api  # malas: public_api memuat router ini

    body = await public_api.ready()
    return JSONResponse(status_code=200 if body["ready"] else 503, content=body)
