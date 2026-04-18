from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class APIError(Exception):
    """Base class for domain errors with a structured JSON response."""
    code: str = "APIError"
    status_code: int = 500

    def __init__(
        self,
        message: str,
        details: dict[str, Any] | None = None,
        *,
        code: str | None = None,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code

    def to_response(self) -> JSONResponse:
        return JSONResponse(
            status_code=self.status_code,
            content={"error": {
                "code": self.code,
                "message": self.message,
                "details": self.details,
            }},
        )


class ValidationError(APIError):
    code = "ValidationError"
    status_code = 400


class SessionNotFoundError(APIError):
    code = "SessionNotFound"
    status_code = 404

    def __init__(self, session_id: str) -> None:
        super().__init__(
            message=f"Session {session_id} not found or expired",
            details={"session_id": session_id},
        )


class JobNotFoundError(APIError):
    code = "JobNotFound"
    status_code = 404

    def __init__(self, job_id: str) -> None:
        super().__init__(
            message=f"Job {job_id} not found or expired",
            details={"job_id": job_id},
        )


class ScenarioNotFoundError(APIError):
    code = "ScenarioNotFound"
    status_code = 404


class BranchNotFoundError(APIError):
    code = "BranchNotFound"
    status_code = 404


class OverloadedError(APIError):
    code = "Overloaded"
    status_code = 503


class ServerRestartError(APIError):
    code = "ServerRestart"
    status_code = 500


def install_exception_handlers(app: FastAPI) -> None:
    """Register an exception handler that returns our error schema for any APIError."""

    @app.exception_handler(APIError)
    async def _handle(_req: Request, exc: APIError):
        return exc.to_response()
