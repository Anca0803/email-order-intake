"""Google Sheets client: read tabs, append to Orders with retries. Plus a safe local mock."""
import json
import time
from pathlib import Path

import gspread
import requests
from gspread.exceptions import APIError

from src.config import require

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
MOCK_FILE = Path("output/mock_orders.json")


class DestinationError(Exception):
    """Google Sheets could not be reached after all retries."""


def get_client() -> gspread.Client:
    """Log in as the service account (key file path comes from .env)."""
    return gspread.service_account(filename=require("GOOGLE_SERVICE_ACCOUNT_FILE"), scopes=SCOPES)


def read_records(sheet_id: str, tab: str) -> list[dict]:
    """Read one tab as a list of dicts; row 1 holds the column names."""
    worksheet = get_client().open_by_key(sheet_id).worksheet(tab)
    return worksheet.get_all_records()


class GoogleSheetsDestination:
    """The real destination: the Orders tab of the Order intake sheet. Append only."""

    def __init__(self, sheet_id: str, tab: str = "Orders", retries: int = 3):
        self.worksheet = get_client().open_by_key(sheet_id).worksheet(tab)
        self.retries = retries

    def existing_email_ids(self) -> set[str]:
        """email_ids already in column A, used for the duplicate check across runs."""
        return set(self.worksheet.col_values(1)[1:])

    def append_rows(self, rows: list[list]) -> None:
        for attempt in range(1, self.retries + 1):
            try:
                self.worksheet.append_rows(rows, value_input_option="USER_ENTERED")
                return
            except (APIError, requests.RequestException) as error:
                if attempt == self.retries:
                    raise DestinationError(
                        f"Google Sheets failed after {self.retries} tries: {error}"
                    ) from error
                time.sleep(2 ** attempt)  # wait 2 s, then 4 s


class MockDestination:
    """Safe mock: same methods, but writes to a local JSON file instead of Google."""

    def __init__(self, path: Path = MOCK_FILE):
        self.path = path

    def _load(self) -> list[list]:
        if not self.path.exists():
            return []
        return json.loads(self.path.read_text(encoding="utf-8"))

    def existing_email_ids(self) -> set[str]:
        return {row[0] for row in self._load()}

    def append_rows(self, rows: list[list]) -> None:
        self.path.parent.mkdir(exist_ok=True)
        self.path.write_text(json.dumps(self._load() + rows, indent=2), encoding="utf-8")