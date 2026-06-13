"""
CaloriAI — Global Exception Handlers
=======================================
Defines custom exception classes and FastAPI exception handlers
for consistent, structured error responses across the entire API.
"""

from typing import Any, Dict, Optional
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.logging import get_logger

logger = get_logger(__name__)


# ──────────────────────────────────────────────────────────────
# Custom Exception Classes
# ──────────────────────────────────────────────────────────────

class CaloriAIException(Exception):
    """Base exception for all CaloriAI-specific errors."""

    def __init__(
        self,
        message: str,
        error_code: str,
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
        details: Optional[Dict[str, Any]] = None,
    ):
        self.message = message
        self.error_code = error_code
        self.status_code = status_code
        self.details = details or {}
        super().__init__(self.message)


class ImageValidationError(CaloriAIException):
    """Raised when uploaded image fails validation checks."""

    def __init__(self, message: str, details: Optional[Dict] = None):
        super().__init__(
            message=message,
            error_code="IMAGE_VALIDATION_ERROR",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            details=details,
        )


class AIAnalysisError(CaloriAIException):
    """Raised when the AI pipeline fails after all retries."""

    def __init__(self, message: str, details: Optional[Dict] = None):
        super().__init__(
            message=message,
            error_code="AI_ANALYSIS_ERROR",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            details=details,
        )


class NutritionDatabaseError(CaloriAIException):
    """Raised when USDA/nutrition database lookups fail."""

    def __init__(self, message: str, details: Optional[Dict] = None):
        super().__init__(
            message=message,
            error_code="NUTRITION_DB_ERROR",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            details=details,
        )


class RateLimitExceededError(CaloriAIException):
    """Raised when a user exceeds their API rate limit."""

    def __init__(self, message: str = "Rate limit exceeded. Please try again later."):
        super().__init__(
            message=message,
            error_code="RATE_LIMIT_EXCEEDED",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )


class AuthenticationError(CaloriAIException):
    """Raised for invalid or missing authentication credentials."""

    def __init__(self, message: str = "Authentication required."):
        super().__init__(
            message=message,
            error_code="AUTHENTICATION_ERROR",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )


class TaskNotFoundError(CaloriAIException):
    """Raised when a requested analysis task ID does not exist."""

    def __init__(self, task_id: str):
        super().__init__(
            message=f"Analysis task '{task_id}' not found.",
            error_code="TASK_NOT_FOUND",
            status_code=status.HTTP_404_NOT_FOUND,
        )


# ──────────────────────────────────────────────────────────────
# Error Response Builder
# ──────────────────────────────────────────────────────────────

def _build_error_response(
    error_code: str,
    message: str,
    status_code: int,
    details: Optional[Dict] = None,
    request_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Builds a standardized JSON error response body."""
    return {
        "success": False,
        "error": {
            "code": error_code,
            "message": message,
            "details": details or {},
        },
        "request_id": request_id or str(uuid4()),
    }


# ──────────────────────────────────────────────────────────────
# Exception Handlers — Registered with FastAPI app
# ──────────────────────────────────────────────────────────────

async def calori_ai_exception_handler(
    request: Request, exc: CaloriAIException
) -> JSONResponse:
    """Handler for all custom CaloriAI exceptions."""
    request_id = getattr(request.state, "request_id", str(uuid4()))
    logger.warning(
        "calori_ai_exception",
        error_code=exc.error_code,
        message=exc.message,
        status_code=exc.status_code,
        path=str(request.url),
        request_id=request_id,
    )
    return JSONResponse(
        status_code=exc.status_code,
        content=_build_error_response(
            error_code=exc.error_code,
            message=exc.message,
            status_code=exc.status_code,
            details=exc.details,
            request_id=request_id,
        ),
    )


async def http_exception_handler(
    request: Request, exc: HTTPException
) -> JSONResponse:
    """Handler for standard FastAPI HTTP exceptions."""
    request_id = getattr(request.state, "request_id", str(uuid4()))
    return JSONResponse(
        status_code=exc.status_code,
        content=_build_error_response(
            error_code=f"HTTP_{exc.status_code}",
            message=exc.detail,
            status_code=exc.status_code,
            request_id=request_id,
        ),
    )


async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Handler for Pydantic request validation errors."""
    request_id = getattr(request.state, "request_id", str(uuid4()))
    errors = []
    for error in exc.errors():
        errors.append({
            "field": ".".join(str(loc) for loc in error["loc"]),
            "message": error["msg"],
            "type": error["type"],
        })
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content=_build_error_response(
            error_code="VALIDATION_ERROR",
            message="Request validation failed. Please check your input.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            details={"errors": errors},
            request_id=request_id,
        ),
    )


async def unhandled_exception_handler(
    request: Request, exc: Exception
) -> JSONResponse:
    """Catch-all handler for unexpected exceptions."""
    request_id = getattr(request.state, "request_id", str(uuid4()))
    logger.error(
        "unhandled_exception",
        exc_info=exc,
        path=str(request.url),
        request_id=request_id,
    )
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=_build_error_response(
            error_code="INTERNAL_SERVER_ERROR",
            message="An unexpected error occurred. Our team has been notified.",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            request_id=request_id,
        ),
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register all exception handlers with the FastAPI application."""
    app.add_exception_handler(CaloriAIException, calori_ai_exception_handler)
    app.add_exception_handler(HTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
