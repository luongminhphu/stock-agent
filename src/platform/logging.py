"""Structured logging via structlog.

Owner: platform segment.
"""

from __future__ import annotations

import logging
from typing import Any

import structlog
from structlog.typing import EventDict

# Loggers cần suppress ở WARNING+ để không nhấn chìm business logs
_NOISY_LOGGERS = [
    "sqlalchemy.engine",  # SQL echo — controlled separately via DB_ECHO
    "sqlalchemy.engine.Engine",
    "sqlalchemy.pool",
    "httpx",  # HTTP request/response — quá verbose ở INFO
]


_SECRET_FIELDS = ("discord_token", "perplexity_api_key", "dashboard_api_key")
_secret_cache: tuple[str, ...] | None = None


def _secrets() -> tuple[str, ...]:
    global _secret_cache
    if _secret_cache is None:
        from src.platform.config import settings  # noqa: PLC0415 — avoid import cycle

        vals = []
        for name in _SECRET_FIELDS:
            v = getattr(settings, name, "")
            v = v.get_secret_value() if hasattr(v, "get_secret_value") else str(v or "")
            if len(v) >= 8:  # short placeholders ("x", "test") would redact everything
                vals.append(v)
        _secret_cache = tuple(vals)
    return _secret_cache


def redact_text(text: str) -> str:
    """Replace every configured secret in ``text`` with ``***`` (for persisted error text)."""
    for sec in _secrets():
        if sec in text:
            text = text.replace(sec, "***")
    return text


def redact_secrets(_logger: Any, _method: str, event_dict: EventDict) -> EventDict:
    """structlog processor: never let a configured secret reach the log sink."""
    secrets = _secrets()
    if not secrets:
        return event_dict
    for k, v in event_dict.items():
        if isinstance(v, str):
            for sec in secrets:
                if sec in v:
                    v = v.replace(sec, "***")
            event_dict[k] = v
    return event_dict


def configure_logging(level: str = "INFO") -> None:
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(level=numeric_level)

    # Suppress noisy third-party loggers — chỉ WARNING+ mới hiện
    for name in _NOISY_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            redact_secrets,
            structlog.processors.JSONRenderer(),
        ],
        # FilteringBoundLogger hỗ trợ positional args (`logger.info("x=%s", x)`) —
        # structlog.BoundLogger thuần thì raise TypeError ngay trong except-block của agent
        # (mypy M2 phát hiện qua tests/core/test_engine_agent_contracts.py).
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
    )


def get_logger(name: str) -> structlog.BoundLogger:
    return structlog.get_logger(name)
