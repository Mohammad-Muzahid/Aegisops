"""Turns domain errors into HTTP responses with a stable shape: {"detail": "...", "code": "..."}."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from aegisops.core.errors import AegisError, ConflictError, ForbiddenError, NotFoundError

_STATUS = {NotFoundError: 404, ConflictError: 409, ForbiddenError: 403}


def install(app: FastAPI) -> None:
    @app.exception_handler(AegisError)
    async def _domain(_: Request, exc: AegisError) -> JSONResponse:
        return JSONResponse({"detail": exc.message, "code": exc.code}, status_code=_STATUS.get(type(exc), 400))
