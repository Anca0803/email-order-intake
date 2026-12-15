"""Input contract (contracts.md section 2): checks each email from the mock inbox."""
import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

EMAIL_ADDRESS = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class Attachment(BaseModel):
    filename: str
    url: str


class Email(BaseModel):
    # extra="ignore": unknown fields are ignored (contract rule)
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    email_id: str = Field(pattern=r"^EM-\d{4}$")
    sender: str = Field(alias="from")  # "from" is a reserved word in Python
    received_at: datetime
    subject: str
    body: str
    attachments: list[Attachment] = []

    @field_validator("received_at", mode="before")
    @classmethod
    def must_be_text(cls, value):
        if not isinstance(value, str):
            raise ValueError("must be an ISO 8601 string, not a number")
        return value

    @field_validator("received_at")
    @classmethod
    def must_have_time_zone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("must include a time zone, e.g. Z")
        return value

    @field_validator("sender")
    @classmethod
    def must_look_like_email(cls, value: str) -> str:
        if not EMAIL_ADDRESS.match(value):
            raise ValueError("not a valid email address")
        return value

    @field_validator("body")
    @classmethod
    def must_not_be_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("email body is empty")
        return value


def validate_email(raw: dict) -> tuple[Email | None, str | None]:
    """Return (email, None) if valid, or (None, reason) if rejected."""
    try:
        return Email.model_validate(raw), None
    except ValidationError as error:
        first = error.errors()[0]
        field = ".".join(str(part) for part in first["loc"])
        message = first["msg"].removeprefix("Value error, ")
        return None, f"rejected at input: {field}: {message}"

def split_duplicates(emails: list[dict], already_processed: set[str]) -> tuple[list[dict], list[str]]:
    """Keep the first copy of each email_id; return (new_emails, duplicate_ids)."""
    seen = set(already_processed)
    new_emails, duplicates = [], []
    for email in emails:
        email_id = email.get("email_id")
        if email_id in seen:
            duplicates.append(email_id)
        else:
            seen.add(email_id)
            new_emails.append(email)
    return new_emails, duplicates
    