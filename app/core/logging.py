"""
CaloriAI — Structured Logging Module
======================================
Uses structlog for production-ready, structured JSON logging.
Includes request context, correlation IDs, and automatic
filtering of sensitive values (API keys, passwords).

Usage:
    from app.core.logging import get_logger
    logger = get_logger(__name__)
    logger.info("food_analyzed", food_name="köfte", calories=380)
"""

import logging
import sys
from typing import Any, Dict

import structlog

from app.core.config import settings

# Fields that should never appear in log output
_SENSITIVE_FIELDS = frozenset({
    "api_key", "password", "secret", "token", "authorization",
    "openai_api_key", "gemini_api_key", "jwt_secret_key",
    "postgres_password",
})


def _filter_sensitive_data(
    logger: Any, method: str, event_dict: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Structlog processor that redacts sensitive fields from log output.
    Prevents accidental logging of API keys or passwords.
    """
    for field in _SENSITIVE_FIELDS:
        if field in event_dict:
            event_dict[field] = "***REDACTED***"
    return event_dict


def _add_service_context(
    logger: Any, method: str, event_dict: Dict[str, Any]
) -> Dict[str, Any]:
    """Add service-level metadata to every log entry."""
    event_dict.setdefault("service", settings.APP_NAME)
    event_dict.setdefault("env", settings.APP_ENV)
    return event_dict


def configure_logging() -> None:
    """
    Configure structlog and stdlib logging to work together.
    Call this once at application startup (in main.py lifespan).
    """
    import sys
    if sys.platform.startswith("win"):
        if hasattr(sys.stdout, "reconfigure"):
            try:
                sys.stdout.reconfigure(encoding="utf-8")
            except Exception:
                pass
        if hasattr(sys.stderr, "reconfigure"):
            try:
                sys.stderr.reconfigure(encoding="utf-8")
            except Exception:
                pass

    log_level = getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)

    # Configure standard library logging to route through structlog
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=log_level,
    )

    # Suppress noisy third-party loggers
    for noisy_logger in ("uvicorn.access", "httpx", "httpcore", "openai"):
        logging.getLogger(noisy_logger).setLevel(logging.WARNING)

    # Choose renderer based on environment
    if settings.LOG_JSON_FORMAT or settings.is_production:
        renderer = structlog.processors.JSONRenderer()
    else:
        renderer = structlog.dev.ConsoleRenderer(colors=True)

    shared_processors = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        _filter_sensitive_data,
        _add_service_context,
    ]

    structlog.configure(
        processors=shared_processors + [
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    # Wire structlog into stdlib's formatter
    formatter = structlog.stdlib.ProcessorFormatter(
        processor=renderer,
        foreign_pre_chain=shared_processors,
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(log_level)


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """
    Factory function to obtain a named, bound structlog logger.

    Args:
        name: Typically __name__ of the calling module.

    Returns:
        A bound structlog logger with the module name pre-set.
    """
    return structlog.get_logger(name)
