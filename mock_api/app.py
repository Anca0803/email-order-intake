"""Mock inbox API: stands in for the shared sales mailbox."""
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

DATA_DIR = Path(__file__).parent / "data"
EMAILS_FILE = DATA_DIR / "emails.json"
ATTACHMENTS_DIR = DATA_DIR / "attachments"

app = FastAPI(title="Mock inbox API")


def load_emails() -> list[dict]:
    with EMAILS_FILE.open(encoding="utf-8") as f:
        return json.load(f)


@app.get("/emails")
def list_emails() -> list[dict]:
    return load_emails()


@app.get("/emails/{email_id}")
def get_email(email_id: str) -> dict:
    for email in load_emails():
        if email.get("email_id") == email_id:
            return email
    raise HTTPException(status_code=404, detail=f"email {email_id} not found")


@app.get("/attachments/{email_id}/{filename}")
def get_attachment(email_id: str, filename: str) -> FileResponse:
    path = (ATTACHMENTS_DIR / email_id / filename).resolve()
    if ATTACHMENTS_DIR.resolve() not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="attachment not found")
    return FileResponse(path)

from fastapi.responses import RedirectResponse

@app.get("/")
def home():
    return RedirectResponse("/emails")
