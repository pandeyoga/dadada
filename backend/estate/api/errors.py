"""PDError -> application/problem+json. Hanya PDError; penanganan galat legacy tidak berubah."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from platform_data.errors import PDError

log = logging.getLogger("estate.api.errors")


def problem_response(err: PDError) -> JSONResponse:
    # 5xx: pesan khusus (teks pengembang) tidak boleh sampai ke klien.
    detail = type(err).message if err.status >= 500 else err.detail
    base = {
        "type": f"urn:estora:problem:{err.code}",
        "title": type(err).message,
        "status": err.status,
        "code": err.code,
        "detail": detail,
    }
    # extra hanya untuk 4xx dan tidak boleh menimpa kunci dasar.
    extra = {} if err.status >= 500 else {k: v for k, v in err.extra.items() if k not in base}
    return JSONResponse(
        status_code=err.status,
        media_type="application/problem+json",
        content={**extra, **base},
        headers=dict(err.headers),
    )


async def _handle(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, PDError)
    if exc.status >= 500:
        log.error("estate: galat internal %s: %s %s", exc.code, exc.detail, exc.context, exc_info=exc)
    return problem_response(exc)


def install(app: FastAPI) -> None:
    app.add_exception_handler(PDError, _handle)
