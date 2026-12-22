"""
Logging configuration (standard library only, no extra packages).

Use it from settings.py:

    from .logging_config import LOGGING

Environment variables (all optional):
    LOG_LEVEL     DEBUG | INFO | WARNING | ERROR   (default INFO)
    LOG_TO_FILE   "1" to also write backend/logs/app.log (rotating, 5 x 2 MB)

Guidelines used in the code:
    DEBUG    prompts' raw LLM output, user message text, step-by-step flow
    INFO     one line per request outcome (no message text)
    WARNING  LLM output that was unusable and a fallback was used
    ERROR    unexpected failures (use logger.exception to keep the traceback)

User message text is only logged at DEBUG. Do not run production at DEBUG.
"""
import os
from pathlib import Path

LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").upper()
LOG_TO_FILE = os.environ.get("LOG_TO_FILE") == "1"
LOG_DIR = Path(__file__).resolve().parent.parent / "logs"

_handlers = ["console"]
_handler_config = {
    "console": {
        "class": "logging.StreamHandler",
        "formatter": "standard",
    },
}

if LOG_TO_FILE:
    LOG_DIR.mkdir(exist_ok=True)
    _handlers.append("file")
    _handler_config["file"] = {
        "class": "logging.handlers.RotatingFileHandler",
        "filename": str(LOG_DIR / "app.log"),
        "maxBytes": 2 * 1024 * 1024,
        "backupCount": 5,
        "encoding": "utf-8",
        "formatter": "standard",
    }

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {
            "format": "%(asctime)s %(levelname)s %(name)s: %(message)s",
        },
    },
    "handlers": _handler_config,
    "loggers": {
        # Covers chat, chat.views, chat.semantic_resolver, ...
        "chat": {"handlers": _handlers, "level": LOG_LEVEL, "propagate": False},
        "users": {"handlers": _handlers, "level": LOG_LEVEL, "propagate": False},
        "records": {"handlers": _handlers, "level": LOG_LEVEL, "propagate": False},
        # Django's own errors (e.g. unhandled exceptions in views)
        "django.request": {"handlers": _handlers, "level": "WARNING", "propagate": False},
    },
}
