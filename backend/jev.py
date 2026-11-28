"""Small, cached TypeSafe Jev checks for payment confirmations only."""
import hashlib
import json
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import keyring

from .settings import SETTINGS, SETTINGS_FILE
from .store import connect

SERVICE_NAME = "BillsDashboard-TypeSafe-Jev"
API_URL = "https://api.typesafe.ai/v1/systemone"
MODEL = "jev-latest"
AUTO_CONFIRM_THRESHOLD = 0.98


def status() -> dict:
    return {"enabled": bool(SETTINGS.get("jev", {}).get("enabled", False)),
            "has_api_key": bool(keyring.get_password(SERVICE_NAME, "api_key")),
            "model": MODEL}


def configure(enabled: bool, api_key: str | None = None) -> dict:
    key = keyring.get_password(SERVICE_NAME, "api_key")
    if api_key and api_key.strip():
        key = api_key.strip()
        keyring.set_password(SERVICE_NAME, "api_key", key)
    if enabled and not key:
        raise ValueError("Add your Jev API key before enabling Jev.")
    SETTINGS.setdefault("jev", {})["enabled"] = bool(enabled)
    SETTINGS_FILE.write_text(__import__("tomli_w").dumps(SETTINGS), encoding="utf-8")
    return status()


def remove_key() -> dict:
    try:
        keyring.delete_password(SERVICE_NAME, "api_key")
    except keyring.errors.PasswordDeleteError:
        pass
    SETTINGS.setdefault("jev", {})["enabled"] = False
    SETTINGS_FILE.write_text(__import__("tomli_w").dumps(SETTINGS), encoding="utf-8")
    return status()


def assess_payment_confirmation(*, account_key: str, message_id: str,
                                candidate_bill_id: str, state: dict) -> tuple[float | None, str]:
    """Return a cached probability, or make one compact request for this exact pair."""
    api_key = keyring.get_password(SERVICE_NAME, "api_key")
    if not SETTINGS.get("jev", {}).get("enabled") or not api_key:
        return None, "disabled"

    fingerprint = hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()
    with connect() as db:
        cached = db.execute("""SELECT fingerprint,probability,result FROM jev_assessments
          WHERE account_key=? AND message_id=? AND candidate_bill_id=?""",
          (account_key, message_id, candidate_bill_id)).fetchone()
        if cached and cached["fingerprint"] == fingerprint:
            return cached["probability"], cached["result"]

    payload = {
        "model": MODEL,
        "state": state,
        "questions": {"paid_confirmation": {
            "type": "noul",
            "instructions": "Does this email clearly confirm that the stated merchant payment has already completed, rather than merely being scheduled, pending, requested, or due?",
            "criteria": {
                "true": "Explicitly completed or successfully paid.",
                "false": "Pending, scheduled, attempted, failed, a bill, or unclear.",
            },
        }},
    }
    probability = None
    result = "unavailable"
    try:
        request = Request(API_URL, data=json.dumps(payload).encode(), headers={
            "Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}, method="POST")
        with urlopen(request, timeout=10) as response:
            body = json.loads(response.read(30000))
        answer = body.get("answers", {}).get("paid_confirmation", {})
        probability = answer.get("noul") if answer.get("type") == "noul" else None
        if isinstance(probability, (float, int)) and 0 <= probability <= 1:
            probability = float(probability)
            result = "confirm" if probability >= AUTO_CONFIRM_THRESHOLD else "review"
        else:
            probability = None
    except (HTTPError, URLError, TimeoutError, ValueError, OSError, KeyError):
        probability = None
        result = "unavailable"

    with connect() as db:
        db.execute("""INSERT INTO jev_assessments
          (account_key,message_id,candidate_bill_id,fingerprint,probability,result,checked_at)
          VALUES(?,?,?,?,?,?,?) ON CONFLICT(account_key,message_id,candidate_bill_id)
          DO UPDATE SET fingerprint=excluded.fingerprint,probability=excluded.probability,
          result=excluded.result,checked_at=excluded.checked_at""",
          (account_key, message_id, candidate_bill_id, fingerprint, probability, result,
           datetime.now().astimezone().isoformat()))
    return probability, result


def test_connection() -> dict:
    """Validate the saved key with one synthetic request; no mailbox data."""
    api_key = keyring.get_password(SERVICE_NAME, "api_key")
    if not api_key:
        return {"ok": False, "message": "No Jev key is saved in the Studio Keychain."}
    if not SETTINGS.get("jev", {}).get("enabled"):
        return {"ok": False, "message": "Jev is disabled in Settings."}
    payload = {
        "model": MODEL,
        "state": {"task": "Synthetic API key check only; no real email or bill data.", "merchant": "Example Merchant", "sender_domain": "example.com", "subject": "Synthetic payment confirmation check", "amount_minor_units": 100, "currency": "USD", "email_date": "2026-11-27", "has_explicit_completed_payment_phrase": True, "candidate_bill_amount_minor_units": 100, "candidate_bill_currency": "USD", "candidate_bill_merchant": "Example Merchant"},
        "questions": {"paid_confirmation": {"type": "noul", "instructions": "Does this synthetic example describe a completed payment?", "criteria": {"true": "Synthetic example says payment completed.", "false": "Synthetic example does not say payment completed."}}}
    }
    request = Request(API_URL, data=json.dumps(payload).encode(), headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}, method="POST")
    try:
        with urlopen(request, timeout=20) as response:
            body = json.loads(response.read(30000))
            answer = body.get("answers", {}).get("paid_confirmation", {})
            valid = response.status == 200 and answer.get("type") == "noul" and isinstance(answer.get("noul"), (int, float))
            return {"ok": bool(valid), "message": "Jev accepted the key and returned a decision." if valid else "Jev responded but the expected decision was missing."}
    except HTTPError as error:
        return {"ok": False, "message": "Jev rejected the key." if error.code in (401, 403) else f"Jev returned HTTP {error.code}."}
    except (URLError, TimeoutError, ValueError, OSError):
        return {"ok": False, "message": "The Jev connection check could not complete."}
