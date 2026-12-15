"""Source client: calls the mock inbox API."""
import requests

from src.config import MAILBOX_API_URL


class SourceError(Exception):
    """The mock inbox could not be reached or sent something unexpected."""


def fetch_emails(timeout: float = 10) -> list[dict]:
    try:
        response = requests.get(f"{MAILBOX_API_URL}/emails", timeout=timeout)
        response.raise_for_status()
    except requests.RequestException as error:
        raise SourceError(f"mock inbox not reachable: {error}") from error
    data = response.json()
    if not isinstance(data, list):
        raise SourceError("mock inbox did not return a list of emails")
    return data