"""
Centralized logging configuration for the trading bot.

Design goals:
- Every API request and response is recorded to a log FILE (not just console),
  so there is always an audit trail of what was sent to Binance and what came back.
- Console output stays clean (INFO+ human-readable messages only); full request/response
  payloads and stack traces go to the file so the log is useful, not noisy.
- Log file rotates so it doesn't grow unbounded during repeated use.
"""

import logging
import os
from logging.handlers import RotatingFileHandler

LOG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "logs")
LOG_FILE = os.path.join(LOG_DIR, "trading_bot.log")


def setup_logger(name: str = "trading_bot") -> logging.Logger:
    """
    Configure and return a logger that writes:
      - DEBUG and above -> log file (rotating, keeps last 5 files x 2MB)
      - INFO and above  -> console (concise)

    Calling this multiple times (e.g. once per module) is safe; handlers
    are only attached once per logger name.
    """
    os.makedirs(LOG_DIR, exist_ok=True)

    logger = logging.getLogger(name)

    if logger.handlers:
        # Already configured (e.g. imported from multiple modules) - don't duplicate handlers.
        return logger

    logger.setLevel(logging.DEBUG)

    file_formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    console_formatter = logging.Formatter("%(levelname)-8s | %(message)s")

    file_handler = RotatingFileHandler(
        LOG_FILE, maxBytes=2 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(file_formatter)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(console_formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    logger.propagate = False

    return logger
