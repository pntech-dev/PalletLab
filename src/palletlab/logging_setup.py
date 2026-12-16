"""Local, bounded diagnostics shared by the desktop processes."""
from __future__ import annotations

import functools
import inspect
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import platform
import re
import sys
import threading
import time
from uuid import uuid4

from palletlab.core.storage import data_root, prune_logs
from palletlab.version import __version__


class _FileHandler(RotatingFileHandler):
    """Close between writes so the storage controls can remove active logs."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            super().emit(record)
        finally:
            if self.stream:
                self.stream.close()
                self.stream = None

    def handleError(self, record: logging.LogRecord) -> None:
        # A full or unavailable disk must never break the application.
        pass


def configure_logging(process: str, *, new_session: bool = False) -> str:
    """Set up one file per process; return the inherited or new session ID."""
    logger = logging.getLogger("palletlab")
    session = os.environ.get("PALLETLAB_LOG_SESSION", "")
    if any(getattr(handler, "_palletlab_file", False) for handler in logger.handlers):
        return session
    if new_session or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", session):
        session = uuid4().hex[:12]
        os.environ["PALLETLAB_LOG_SESSION"] = session
    try:
        root = data_root() / "logs" / session
        root.mkdir(parents=True, exist_ok=True)
        prune_logs()
        handler = _FileHandler(root / f"{session}-{process}-{os.getpid()}.log", maxBytes=1_000_000,
                               backupCount=2, encoding="utf-8", delay=True)
        handler.namer = lambda name: name.replace(".log.", ".") + ".log"
        handler._palletlab_file = True
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s [%(process)d:%(threadName)s] %(name)s: %(message)s"
        ))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
        logger.info("process.start role=%s session=%s version=%s platform=%s", process, session, __version__, platform.platform())
    except OSError:
        pass
    return session


def install_exception_hooks() -> None:
    """Record uncaught Python exceptions, preserving the default handlers."""
    old_sys_hook = sys.excepthook
    old_thread_hook = threading.excepthook

    def sys_hook(exc_type, exc, tb):
        logging.getLogger("palletlab").critical("uncaught exception", exc_info=(exc_type, exc, tb))
        old_sys_hook(exc_type, exc, tb)

    def thread_hook(args):
        logging.getLogger("palletlab").critical(
            "uncaught thread exception", exc_info=(args.exc_type, args.exc_value, args.exc_traceback)
        )
        old_thread_hook(args)

    sys.excepthook = sys_hook
    threading.excepthook = thread_hook


def log_operation(name: str):
    """Record an operation outcome without logging its arguments or payload."""
    def decorate(function):
        @functools.wraps(function)
        def wrapped(*args, **kwargs):
            logger = logging.getLogger("palletlab.operations")
            operation = uuid4().hex[:12]
            start = time.monotonic()
            logger.info("%s.start operation=%s", name, operation)
            try:
                result = function(*args, **kwargs)
            except Exception:
                logger.exception("%s.failed operation=%s", name, operation)
                raise
            outcome = "cancelled" if result.get("cancelled") else "completed" if result.get("ok") else "failed"
            logger.info("%s.%s operation=%s duration_ms=%d", name, outcome, operation,
                        round((time.monotonic() - start) * 1000))
            return result
        return wrapped
    return decorate


def log_edit_operation(name: str):
    """Record editing arguments and outcome, excluding the full project."""
    def decorate(function):
        signature = inspect.signature(function)

        @functools.wraps(function)
        def wrapped(*args, **kwargs):
            logger = logging.getLogger("palletlab.operations")
            operation = uuid4().hex[:12]
            bound = signature.bind(*args, **kwargs)
            parameters = {key: value for key, value in bound.arguments.items() if key not in {"self", "project"}}
            logger.info("%s.start operation=%s parameters=%s", name, operation,
                        json.dumps(parameters, ensure_ascii=False, default=str))
            started = time.monotonic()
            try:
                result = function(*args, **kwargs)
            except Exception:
                logger.exception("%s.failed operation=%s", name, operation)
                raise
            logger.info("%s.%s operation=%s duration_ms=%d error=%s", name,
                        "completed" if result.get("ok") else "failed", operation,
                        round((time.monotonic() - started) * 1000),
                        json.dumps(result.get("error"), ensure_ascii=False))
            return result
        return wrapped
    return decorate
