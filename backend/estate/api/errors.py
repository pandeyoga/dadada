"""PDError -> application/problem+json. Hanya PDError; penanganan galat legacy tidak berubah."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from platform_data.errors import PDError


def problem_response(err: PDError) -> JSONResponse:
    return JSONResponse(
        status_code=err.status,
        media_type="application/problem+json",
        content={
            "type": f"urn:estora:problem:{err.code}",
            "title": type(err).message,
            "status": err.status,
            "code": err.code,
            "detail": err.detail,
        },
    )


async def _handle(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, PDError)
    return problem_response(exc)


def install(app: FastAPI) -> None:
    app.add_exception_handler(PDError, _handle)
