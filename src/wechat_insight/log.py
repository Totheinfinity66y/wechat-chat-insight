"""Rotating local log file for Chat Journal.

Only paths, counts and exception types are recorded -- never database keys,
message bodies or contact names.  The diagnostics bundle redacts the home
directory before including the tail of this file.
"""
from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_DIR_ENV = 'CHATJOURNAL_LOG_DIR'
LOGGER_NAME = 'wechat_insight'
MAX_BYTES = 512 * 1024
BACKUPS = 2
MAX_TAIL = 100


def log_dir() -> Path:
    override = os.environ.get(LOG_DIR_ENV)
    if override:
        return Path(override).expanduser()
    local = os.environ.get('LOCALAPPDATA')
    if local:
        return Path(local) / 'ChatJournal' / 'logs'
    return Path.home() / '.chatjournal' / 'logs'


def log_path() -> Path:
    return log_dir() / 'chat-journal.log'


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    """Idempotently attach a 512KB x 2 rotating file handler."""
    logger = logging.getLogger(LOGGER_NAME)
    if getattr(logger, '_chat_journal_configured', False):
        return logger
    logger.setLevel(level)
    logger.propagate = False
    formatter = logging.Formatter('%(asctime)s %(levelname)s %(message)s')
    try:
        directory = log_dir()
        directory.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            directory / 'chat-journal.log', maxBytes=MAX_BYTES,
            backupCount=BACKUPS, encoding='utf-8', delay=False)
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    except OSError:
        # A read-only profile must never stop the local server from starting.
        pass
    if not getattr(sys, 'frozen', False):
        stream = logging.StreamHandler(sys.stderr)
        stream.setLevel(logging.WARNING)
        stream.setFormatter(formatter)
        logger.addHandler(stream)
    logger._chat_journal_configured = True
    return logger


def get_logger() -> logging.Logger:
    return configure_logging()


def info(message: str, *args) -> None:
    configure_logging().info(message, *args)


def warning(message: str, *args) -> None:
    configure_logging().warning(message, *args)


def error(message: str, *args) -> None:
    configure_logging().error(message, *args)


def exception(message: str, *args) -> None:
    configure_logging().exception(message, *args)


def tail(max_lines: int = MAX_TAIL) -> list[str]:
    """Last *max_lines* lines of the current log file (empty if unreadable)."""
    try:
        with log_path().open('r', encoding='utf-8', errors='replace') as handle:
            lines = handle.readlines()
    except OSError:
        return []
    return [line.rstrip('\n') for line in lines[-max_lines:]]
