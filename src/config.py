"""Reads settings from .env. Never print secret values."""
import os

from dotenv import load_dotenv

load_dotenv()

MAILBOX_API_URL = os.getenv("MAILBOX_API_URL", "http://127.0.0.1:8000")


def require(name: str) -> str:
    """Return a required setting, or stop with a clear message."""
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"missing setting {name} in .env")
    return value