import threading
from datetime import date, datetime, timedelta
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import gmail, jev, store, reminders, deals, feedback, lookout
from .settings import CREDENTIALS_FILE, ROOT, SETTINGS, save_accounts, save_detection, save_reminders, save_deals, save_local_ai, valid_email

app = FastAPI(title="Bills & Notices", docs_url=None, redoc_url=None)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type"],
)
@app.middleware("http")
async def protect_cross_origin_writes(request: Request, call_next):
    """Reject cross-origin browser writes; CLI and same-origin requests continue to work."""
    from urllib.parse import urlsplit
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        if origin:
            try:
                parsed = urlsplit(origin)
                host = request.headers.get("host", "").lower()
                dev = origin == "http://127.0.0.1:5173" and host in ("127.0.0.1:8767", "localhost:8767")
                if parsed.scheme not in ("http", "https") or not parsed.netloc or (parsed.netloc.lower() != host and not dev):
                    return JSONResponse({"detail":"Cross-origin request denied."},status_code=403)
            except ValueError:
                return JSONResponse({"detail":"Invalid request origin."},status_code=403)
        if request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail":"Cross-site request denied."},status_code=403)
    return await call_next(request)

scan_state = {"state": "idle", "started_at": None, "finished_at": None, "message": "No scan has run."}


class ItemUpdate(BaseModel):
    status: str = Field(pattern="^(upcoming|paid|dismissed|observed)$")


class AccountInput(BaseModel):
    key: str = Field(pattern="^(personal|other|third)$")
    label: str = Field(min_length=1, max_length=40)
    email: str = Field(default="", max_length=254)


class AccountList(BaseModel):
    accounts: list[AccountInput] = Field(min_length=3, max_length=3)


class AppPasswordInput(BaseModel):
    password: str = Field(min_length=16, max_length=40)


class DetectionConfig(BaseModel):
    sensitivity: int = Field(default=3, ge=1, le=5)


class ReminderConfig(BaseModel):
    macos_notifications_enabled: bool = False


class DealsConfig(BaseModel):
    enabled: bool = False
    interval_hours: int = Field(default=2, ge=1, le=4)
    label: str = Field(default="SlickDeals", pattern=r"^[A-Za-z0-9_-]{1,60}$")


class LocalAIConfig(BaseModel):
    enabled: bool = True

class JevConfig(BaseModel):
    enabled: bool = False
    api_key: str | None = Field(default=None, max_length=500)


def _scan_worker(days_override: int | None = None):
    scan_state.update(state="running", started_at=datetime.now().astimezone().isoformat(), message="Deep scanning the last 15 days." if days_override else "Reading authorized inboxes.", mode="deep_15" if days_override else "regular")
    try:
        result = gmail.run_scan(days_override=days_override, include_lookouts=days_override is None)
        reminders.dispatch_due_notifications()
        errors = sum(1 for item in result if item.get("status") == "error")
        scan_state.update(state="error" if errors else "complete", message="One or more accounts need attention." if errors else "15-day deep scan finished." if days_override else "Scan finished.", result=result)
    except Exception:
        scan_state.update(state="error", message="The scan could not finish. Check Gmail setup and try again.")
    finally:
        scan_state["finished_at"] = datetime.now().astimezone().isoformat()


@app.on_event("startup")
def startup():
    store.initialize()


@app.patch("/api/detection")
def update_detection(body: DetectionConfig):
    save_detection(body.model_dump())
    return {"sensitivity": body.sensitivity}


@app.patch("/api/reminders/config")
def update_reminder_config(body: ReminderConfig):
    save_reminders(body.model_dump())
    return {"macos_notifications_enabled": body.macos_notifications_enabled}


@app.patch("/api/local-ai/config")
def update_local_ai_config(body: LocalAIConfig):
    save_local_ai(body.model_dump())
    return {"enabled": body.enabled, "model": SETTINGS.get("local_ai", {}).get("model", "qwen3.5:4b")}

@app.patch("/api/deals/config")
def update_deals_config(body: DealsConfig):
    if body.enabled and not SETTINGS.get("app", {}).get("gmail_enabled", False):
        raise HTTPException(status_code=409, detail="Deal scanning will be available after Version 1 verification.")
    save_deals(body.model_dump())
    return body.model_dump()


@app.get("/api/lookouts")
def list_lookouts():
    result = []
    for row in store.rows("""SELECT l.*, (SELECT COUNT(*) FROM lookout_evaluations e WHERE e.lookout_id=l.id) AS checked,
        (SELECT COUNT(*) FROM lookout_matches m WHERE m.lookout_id=l.id AND m.state='match') AS matches
        FROM email_lookouts l ORDER BY l.name"""):
        result.append({**row, "definition": json.loads(row["definition"])})
    return result

@app.post("/api/lookouts")
def save_lookout(profile: dict):
    try:
        validated = lookout.validate(profile)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    definition = json.dumps(validated, separators=(",", ":"), ensure_ascii=False)
    if len(definition) > 6000:
        raise HTTPException(status_code=413, detail="Lookout definition is too large.")
    identifier, now = lookout.key(validated), datetime.now().astimezone().isoformat()
    with store.connect() as db:
        old = db.execute("SELECT definition FROM email_lookouts WHERE id=?", (identifier,)).fetchone()
        if old and old["definition"] != definition:
            db.execute("DELETE FROM lookout_evaluations WHERE lookout_id=?", (identifier,))
            db.execute("DELETE FROM lookout_matches WHERE lookout_id=?", (identifier,))
        db.execute("""INSERT INTO email_lookouts(id,name,definition,enabled,created_at,updated_at) VALUES(?,?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET name=excluded.name,definition=excluded.definition,enabled=excluded.enabled,updated_at=excluded.updated_at""",
            (identifier,validated["name"],definition,validated["enabled"],now,now))
    return {"id":identifier,"name":validated["name"]}

@app.delete("/api/lookouts/{lookout_id}")
def delete_lookout(lookout_id: str):
    with store.connect() as db:
        db.execute("DELETE FROM lookout_matches WHERE lookout_id=?", (lookout_id,))
        db.execute("DELETE FROM lookout_evaluations WHERE lookout_id=?", (lookout_id,))
        db.execute("DELETE FROM email_lookouts WHERE id=?", (lookout_id,))
    return {"deleted":True}

@app.get("/api/lookout-matches")
def list_lookout_matches():
    return store.rows("""SELECT m.*,l.name FROM lookout_matches m JOIN email_lookouts l ON l.id=m.lookout_id
        ORDER BY m.found_at DESC LIMIT 200""")

@app.get("/api/lookout-matches/{match_id}/open-email")
def open_lookout_email(match_id: str):
    from urllib.parse import quote
    match = store.rows("SELECT account_key,message_id FROM lookout_matches WHERE id=?", (match_id,))
    if not match:
        raise HTTPException(status_code=404, detail="Email match not found.")
    try:
        account = gmail._account(match[0]["account_key"])
        secret = gmail.imap_gmail.password(account["key"])
        if not secret:
            raise ValueError("This Gmail account is not connected.")
        thread = gmail.imap_gmail.gmail_thread_id(account["email"], secret, match[0]["message_id"])
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Could not open this Gmail message.") from exc
    return RedirectResponse("https://mail.google.com/mail/u/?authuser=" + quote(account["email"], safe="") + "#all/" + thread)

@app.get("/api/deal-searches")
def list_deal_searches():
    results = []
    for row in store.rows("SELECT id,name,definition,enabled,updated_at FROM deal_searches ORDER BY name"):
        item = dict(row)
        item["definition"] = json.loads(item["definition"])
        results.append(item)
    return results


@app.post("/api/deal-searches")
def save_deal_search(profile: dict):
    try:
        validated = deals.validate_profile(profile)
    except (ValueError, TypeError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    serialized = json.dumps(validated, separators=(",", ":"), ensure_ascii=False)
    if len(serialized) > 6000:
        raise HTTPException(status_code=413, detail="A deal search definition must be 6 KB or smaller.")
    key = deals.profile_key(validated)
    now = datetime.now().astimezone().isoformat()
    with store.connect() as db:
        db.execute("""INSERT INTO deal_searches(id,name,definition,enabled,created_at,updated_at)
            VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,
            definition=excluded.definition,enabled=excluded.enabled,updated_at=excluded.updated_at""",
            (key, validated["name"], serialized, validated["enabled"], now, now))
    return {"id": key, "name": validated["name"], "enabled": validated["enabled"]}


@app.delete("/api/deal-searches/{search_id}")
def delete_deal_search(search_id: str):
    store.execute("DELETE FROM deal_searches WHERE id=?", (search_id,))
    return {"deleted": True}


@app.get("/api/deals")
def list_deals(limit: int = 100):
    if not 1 <= limit <= 500:
        raise HTTPException(status_code=400, detail="limit must be between 1 and 500.")
    return store.rows("SELECT * FROM deals ORDER BY received_date DESC, created_at DESC LIMIT ?", (limit,))


@app.post("/api/deals/scan")
def start_deals_scan():
    if not SETTINGS.get("app", {}).get("gmail_enabled", False):
        raise HTTPException(status_code=409, detail="Deal scans are paused until Version 1 verification is complete.")
    if not SETTINGS.get("deals", {}).get("enabled", False):
        raise HTTPException(status_code=409, detail="Enable the separate deal scan schedule first.")
    if not any(gmail.is_connected(a.get("key", "")) for a in SETTINGS.get("gmail_accounts", [])):
        raise HTTPException(status_code=400, detail="Connect a Gmail account first.")
    if deals.scan_lock.locked():
        return {"state": "running", "message": "A deal scan is already running."}
    threading.Thread(target=deals.scan_deals, daemon=True).start()
    return {"state": "running", "message": "Deal scan started for the configured Gmail label."}


bill_review_state = {"state": "idle", "checked": 0, "changed": 0, "remaining_review": 0, "errors": 0}

def _review_existing_bills():
    from . import bill_ai, imap_gmail
    import threading
    budget = threading.local()
    try:
        rows = store.rows("SELECT id, account_key, message_id, subject, sender FROM items WHERE kind=? AND confidence=? AND status=? AND (evidence=? OR evidence LIKE ?)", ("bill", "needs-review", "upcoming", "AI could not resolve whether this is a bill. Please review.", "%scan limit reached%"))
        budget.remaining = None
        budget.jev_remaining = 20
        for account in SETTINGS.get("gmail_accounts", []):
            candidates = [row for row in rows if row["account_key"] == account.get("key")]
            if not candidates:
                continue
            try:
                secret = imap_gmail.password(account["key"])
                if not secret:
                    bill_review_state["errors"] += len(candidates)
                    continue
                by_mid = {r["message_id"]: r for r in candidates}
                found = 0
                for message in imap_gmail.selected_messages(account["email"], secret, list(by_mid)):
                    row = by_mid[message["id"]]
                    body = gmail._body_text(message["payload"])
                    decision, source = bill_ai.classify(row["subject"], row["sender"], body, budget)
                    with store.connect() as db:
                        if decision == "not_bill":
                            db.execute("UPDATE items SET evidence=? WHERE id=? AND kind=? AND confidence=? AND status=?", ("AI suggests this may not be a bill (" + source + "); please review before dismissing.", row["id"], "bill", "needs-review", "upcoming"))
                            bill_review_state["remaining_review"] += 1
                        elif decision == "bill":
                            db.execute("UPDATE items SET evidence=? WHERE id=? AND kind=? AND confidence=? AND status=?", ("Identified as a possible bill by " + source + "; amount or due date is not clear. Review the source.", row["id"], "bill", "needs-review", "upcoming"))
                        else:
                            db.execute("UPDATE items SET evidence=? WHERE id=? AND kind=? AND confidence=? AND status=?", ("AI could not resolve whether this is a bill (" + source + "). Please review.", row["id"], "bill", "needs-review", "upcoming"))
                            bill_review_state["remaining_review"] += 1
                    bill_review_state["checked"] += 1
                    found += 1
                bill_review_state["errors"] += len(candidates) - found
            except Exception:
                bill_review_state["errors"] += len(candidates)
        bill_review_state["state"] = "complete"
    except Exception:
        bill_review_state["state"] = "error"

@app.post("/api/bill-review/start")
def start_bill_review():
    if bill_review_state["state"] == "running":
        return bill_review_state
    bill_review_state.update(state="running", checked=0, changed=0, remaining_review=0, errors=0)
    threading.Thread(target=_review_existing_bills, daemon=True).start()
    return bill_review_state

@app.get("/api/bill-review/status")
def bill_review_status():
    return bill_review_state

@app.get("/api/health")
def health():
    return {"ok": True, "mode": "local", "gmail_credentials_ready": CREDENTIALS_FILE.exists()}


@app.get("/api/setup")
def setup_status():
    accounts = []
    for item in SETTINGS.get("gmail_accounts", []):
        key = item.get("key", "")
        oauth = gmail.connection_status.get(key, {})
        accounts.append({
            "key": key,
            "label": item.get("label", key),
            "email": item.get("email", ""),
            "connected": gmail.is_connected(key),
            "connection_state": oauth.get("state", "connected" if gmail.is_connected(key) else "disconnected"),
            "message": oauth.get("message", ""),
        })
    with store.connect() as db:
        scans = db.execute("SELECT account_key,last_scan FROM sync_state ORDER BY last_scan DESC").fetchall()
    return {
        "credentials_ready": CREDENTIALS_FILE.exists(),
        "gmail_enabled": bool(SETTINGS.get("app", {}).get("gmail_enabled", False)),
        "jev": jev.status(),
        "detection": {"sensitivity": SETTINGS.get("detection", {}).get("sensitivity", 3)},
        "reminders": SETTINGS.get("reminders", {"days_before": [7, 2, 0], "repeat_overdue_daily": True, "macos_notifications_enabled": False}),
        "accounts": accounts,
        "scan": scan_state,
        "last_scan": scans[0]["last_scan"] if scans else None,
        "schedule": SETTINGS.get("schedule", {}).get("times", ["09:00", "15:00"]),
        "schedule_enabled": SETTINGS.get("schedule", {}).get("enabled", False),
        "deals": SETTINGS.get("deals", {"enabled": False, "interval_hours": 2, "label": "SlickDeals"}),
        "deal_scan": (store.rows("SELECT last_scan,state,checked,matched FROM deal_scan_state WHERE id=1") or [None])[0],
        "local_ai": SETTINGS.get("local_ai", {"enabled": True, "model": "qwen3.5:4b"}),
        "data_dir": str(SETTINGS.get("app", {}).get("data_dir", "~/Library/Application Support/BillsDashboard")),
    }


class DashboardPasswordInput(BaseModel):
    password: str = Field(min_length=16, max_length=200)

@app.post("/api/dashboard-password")
def set_dashboard_password(body: DashboardPasswordInput, request: Request):
    from urllib.parse import urlsplit
    import keyring, os, subprocess
    host = request.headers.get("host", "").lower()
    origin = request.headers.get("origin")
    if request.client.host not in ("127.0.0.1", "::1") or host not in ("127.0.0.1:8767", "localhost:8767"):
        raise HTTPException(status_code=403, detail="Set your password on the Studio using http://127.0.0.1:8767.")
    if origin and (urlsplit(origin).netloc.lower() != host or urlsplit(origin).scheme != "http"):
        raise HTTPException(status_code=403, detail="Set your password from the Studio dashboard.")
    try:
        keyring.set_password("Bat Dashboard HTTPS", "dashboard", body.password)
        result = subprocess.run(["/bin/launchctl", "kickstart", "-k", "gui/" + str(os.getuid()) + "/com.local.billsdashboard.https"], capture_output=True, timeout=15)
        if result.returncode:
            raise HTTPException(status_code=500, detail="Password saved, but the HTTPS gateway could not restart.")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Could not save the password in the Studio Keychain.") from exc
    return {"saved": True}

@app.get("/api/jev/status")
def jev_status():
    return jev.status()


@app.post("/api/jev/test")
def test_jev_connection():
    try:
        return jev.test_connection()
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Could not read the Jev key from the Studio Keychain.") from exc


@app.post("/api/jev/config")
def configure_jev(body: JevConfig, request: Request):
    if body.api_key and request.client.host not in ("127.0.0.1", "::1"):
        raise HTTPException(status_code=403, detail="Enter the Jev key on the Studio.")
    try:
        return jev.configure(body.enabled, body.api_key)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Could not save Jev settings in the local keychain.") from exc


@app.delete("/api/jev/key")
def delete_jev_key():
    try:
        return jev.remove_key()
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Could not remove the Jev key from the local keychain.") from exc


@app.patch("/api/accounts")
def update_accounts(body: AccountList):
    if {a.key for a in body.accounts} != {"personal", "other", "third"}:
        raise HTTPException(status_code=400, detail="Configure all three account slots.")
    emails = [a.email.strip().lower() for a in body.accounts if a.email.strip()]
    if len(emails) != len(set(emails)):
        raise HTTPException(status_code=400, detail="Each account slot must use a different email address.")
    for item in body.accounts:
        email = item.email.strip()
        if email and not valid_email(email):
            raise HTTPException(status_code=400, detail=f"Enter a valid email address for {item.label}.")
        if gmail.is_connected(item.key):
            current = next((a.get("email", "") for a in SETTINGS["gmail_accounts"] if a.get("key") == item.key), "")
            if current.lower() != email.lower():
                gmail.disconnect(item.key)
    save_accounts([a.model_dump() for a in body.accounts])
    return {"saved": True}


@app.post("/api/accounts/{account_key}/connect")
def connect_account(account_key: str):
    if not SETTINGS.get("app", {}).get("gmail_enabled", False):
        raise HTTPException(status_code=409, detail="Gmail connection will open after Version 1 verification.")
    try:
        gmail.start_oauth(account_key)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Could not start Google sign-in. Check that macOS Keychain is available.") from exc
    return {"state": "connecting", "message": "Google sign-in is opening in your browser."}


@app.post("/api/accounts/{account_key}/app-password")
def connect_app_password(account_key: str, body: AppPasswordInput, request: Request):
    if request.client.host not in ("127.0.0.1", "::1"):
        raise HTTPException(status_code=403, detail="Enter App Passwords on the Studio at http://127.0.0.1:8767.")
    try:
        account = gmail._account(account_key)
        address = account.get("email", "").strip()
        if not valid_email(address):
            raise ValueError("Save this Gmail address first.")
        gmail.imap_gmail.store_password(account_key, address, body.password)
        gmail.connection_status.pop(account_key, None)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Gmail could not sign in. Check the App Password and account address.") from exc
    return {"state": "connected"}

@app.post("/api/accounts/{account_key}/disconnect")
def disconnect_account(account_key: str):
    try:
        gmail.disconnect(account_key)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Unknown Gmail account") from exc
    return {"state": "disconnected", "message": "Access removed from this Mac. Existing dashboard records were kept."}


@app.post("/api/scan")
def start_scan():
    if not SETTINGS.get("app", {}).get("gmail_enabled", False):
        raise HTTPException(status_code=409, detail="Gmail scans are paused until Version 1 verification is complete.")
    if scan_state.get("state") == "running":
        return {"state": "running", "message": "A scan is already running."}
    if not any(gmail.is_connected(a.get("key", "")) for a in SETTINGS.get("gmail_accounts", [])):
        raise HTTPException(status_code=400, detail="Connect a Gmail account first.")
    threading.Thread(target=_scan_worker, daemon=True).start()
    return {"state": "running", "message": "Scan started."}


@app.post("/api/scan/deep-15")
def start_deep_scan():
    if not SETTINGS.get("app", {}).get("gmail_enabled", False):
        raise HTTPException(status_code=409, detail="Gmail scanning is disabled.")
    if scan_state.get("state") == "running" or gmail.scan_lock.locked():
        raise HTTPException(status_code=409, detail="An inbox scan is already running. Wait for it to finish before starting the 15-day scan.")
    if not any(gmail.is_connected(a.get("key", "")) for a in SETTINGS.get("gmail_accounts", [])):
        raise HTTPException(status_code=400, detail="Connect a Gmail account first.")
    scan_state.update(state="running", mode="deep_15", message="Starting the 15-day deep scan.")
    threading.Thread(target=_scan_worker, args=(15,), daemon=True).start()
    return {"state": "running", "message": "15-day deep scan started."}

@app.get("/api/items")
def list_items(kind: str | None = None, include_dismissed: bool = False):
    sql = "SELECT * FROM items"
    clauses = []
    values = []
    if kind:
        clauses.append("kind=?")
        values.append(kind)
    if not include_dismissed:
        clauses.append("status != 'dismissed'")
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY COALESCE(due_date, message_date), message_date DESC"
    return store.rows(sql, tuple(values))


@app.get("/api/metrics/purchases")
def purchase_metrics(start_date: date | None = None, end_date: date | None = None):
    if start_date and end_date and end_date < start_date:
        raise HTTPException(status_code=400, detail="End date must be on or after start date.")
    clauses = ["kind='charge'", "activity_type='purchase'", "status != 'dismissed'"]
    values = []
    if start_date:
        clauses.append("message_date >= ?")
        values.append(start_date.isoformat())
    if end_date:
        clauses.append("message_date < ?")
        values.append((end_date + timedelta(days=1)).isoformat())
    where = " AND ".join(clauses)
    return store.rows(f"""WITH ranked AS (
        SELECT merchant, lower(trim(merchant)) AS merchant_key, currency, amount,
               message_date, COALESCE(NULLIF(purchase_ref,''), id) AS purchase_key,
               ROW_NUMBER() OVER (
                   PARTITION BY lower(trim(merchant)), currency, COALESCE(NULLIF(purchase_ref,''), id)
                   ORDER BY message_date, id
               ) AS duplicate_rank
        FROM items WHERE {where}
      ), deduped AS (SELECT * FROM ranked WHERE duplicate_rank=1)
      SELECT MIN(merchant) AS merchant, currency, COUNT(*) AS purchase_count,
             ROUND(SUM(amount)::numeric,2) AS observed_total,
             MIN(message_date) AS first_seen, MAX(message_date) AS last_seen
      FROM deduped GROUP BY merchant_key, currency
      ORDER BY purchase_count DESC, observed_total DESC""", tuple(values))


@app.get("/api/items/{item_id}/open-email")
def open_source_email(item_id: str):
    from urllib.parse import quote
    with store.connect() as db:
        item = db.execute("SELECT account_key,message_id FROM items WHERE id=?", (item_id,)).fetchone()
    if not item:
        raise HTTPException(status_code=404, detail="Email record not found.")
    try:
        account = gmail._account(item["account_key"])
        secret = gmail.imap_gmail.password(item["account_key"])
        if not secret:
            raise ValueError("This account is not connected with an App Password.")
        thread = gmail.imap_gmail.gmail_thread_id(account["email"], secret, item["message_id"])
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Could not find this email in Gmail. Check the account connection.") from exc
    return RedirectResponse("https://mail.google.com/mail/u/?authuser=" + quote(account["email"], safe="") + "#all/" + thread)

@app.patch("/api/items/{item_id}")
def update_item(item_id: str, body: ItemUpdate):
    with store.connect() as db:
        item = db.execute("SELECT id,sender,subject,kind,status FROM items WHERE id=? FOR UPDATE", (item_id,)).fetchone()
        if not item:
            raise HTTPException(status_code=404, detail="Item not found")
        if body.status == "paid" and item["kind"] == "bill" and item["status"] != "paid":
            db.execute("UPDATE items SET status=?,paid_on=?,paid_date_basis=? WHERE id=?", (body.status, date.today().isoformat(), "user_marked_date", item_id))
        elif body.status != "paid" and item["status"] == "paid":
            db.execute("UPDATE items SET status=?,paid_on=NULL,paid_date_basis=NULL WHERE id=?", (body.status, item_id))
        else:
            db.execute("UPDATE items SET status=? WHERE id=?", (body.status, item_id))
        feedback.remember(db, item, body.status)
    return {"id": item_id, "status": body.status}

class AutoPayInput(BaseModel):
    enabled: bool

@app.patch("/api/items/{item_id}/autopay")
def update_autopay(item_id: str, body: AutoPayInput):
    with store.connect() as db:
        item = db.execute("SELECT id,account_key,sender,subject,kind FROM items WHERE id=? FOR UPDATE", (item_id,)).fetchone()
        if not item:
            raise HTTPException(status_code=404, detail="Item not found.")
        if item["kind"] != "bill":
            raise HTTPException(status_code=400, detail="AutoPay can be set on bills.")
        sig = feedback.autopay_signature(item["sender"],item["subject"])
        if body.enabled and not sig:
            raise HTTPException(status_code=400, detail="This sender or subject is too unclear to save a safe pattern.")
        db.execute("UPDATE items SET autopay=?,autopay_user_confirmed=?,autopay_user_override=?,autopay_evidence=? WHERE id=?",
            (body.enabled,body.enabled,1 if body.enabled else 0,
             "AutoPay confirmed by you." if body.enabled else "AutoPay removed by you.",item_id))
        if sig and body.enabled:
            db.execute("""INSERT INTO autopay_patterns(account_key,sender,subject_pattern,example_subject,created_at)
                VALUES(?,?,?,?,?) ON CONFLICT(account_key,sender,subject_pattern) DO NOTHING""",
                (item["account_key"],sig[0],sig[1],item["subject"],datetime.now().astimezone().isoformat()))
        elif sig:
            db.execute("DELETE FROM autopay_patterns WHERE account_key=? AND sender=? AND subject_pattern=?",
                       (item["account_key"],sig[0],sig[1]))
    return {"id":item_id,"autopay":body.enabled,"pattern_saved":bool(sig and body.enabled)}

@app.get("/api/autopay-patterns")
def list_autopay_patterns():
    return store.rows("SELECT account_key,sender,subject_pattern,example_subject FROM autopay_patterns ORDER BY sender,subject_pattern")

class AutoPayPatternDelete(BaseModel):
    account_key: str = Field(pattern="^(personal|other|third)$")
    sender: str = Field(max_length=254)
    subject_pattern: str = Field(max_length=240)

@app.post("/api/autopay-patterns/remove")
def remove_autopay_pattern(body: AutoPayPatternDelete):
    store.execute("DELETE FROM autopay_patterns WHERE account_key=? AND sender=? AND subject_pattern=?",
                  (body.account_key,body.sender,body.subject_pattern))
    return {"removed":True}

@app.get("/api/feedback-patterns")
def feedback_patterns():
    return store.rows("""SELECT sender, subject_pattern, decision, count(*) AS examples
        FROM feedback_patterns GROUP BY sender,subject_pattern,decision ORDER BY sender,subject_pattern,decision""")

class FeedbackPatternDelete(BaseModel):
    sender: str = Field(max_length=254)
    subject_pattern: str = Field(max_length=240)
    decision: str = Field(pattern="^(paid|dismissed)$")

@app.post("/api/feedback-patterns/remove")
def remove_feedback_pattern(body: FeedbackPatternDelete):
    store.execute("DELETE FROM feedback_patterns WHERE sender=? AND subject_pattern=? AND decision=?",
                  (body.sender, body.subject_pattern, body.decision))
    return {"removed": True}

@app.post("/api/items/{item_id}/hide-sender")
def hide_sender(item_id: str):
    with store.connect() as db:
        item = db.execute("SELECT sender FROM items WHERE id=?", (item_id,)).fetchone()
        if not item:
            raise HTTPException(status_code=404, detail="Item not found")
        db.execute("INSERT OR IGNORE INTO hidden_senders(sender) VALUES(?)", (item["sender"],))
    return {"sender": item["sender"], "hidden": True}


@app.get("/api/hidden-senders")
def hidden_senders():
    return [row["sender"] for row in store.rows("SELECT sender FROM hidden_senders ORDER BY sender")]


@app.delete("/api/hidden-senders/{sender:path}")
def restore_sender(sender: str):
    store.execute("DELETE FROM hidden_senders WHERE sender=?", (sender,))
    return {"sender": sender, "hidden": False}


@app.delete("/api/data")
def delete_local_data():
    with store.connect() as db:
        db.execute("DELETE FROM items")
        db.execute("DELETE FROM sync_state")
        db.execute("DELETE FROM hidden_senders")
        db.execute("DELETE FROM feedback_patterns")
        db.execute("DELETE FROM autopay_patterns")
        db.execute("DELETE FROM lookout_matches")
        db.execute("DELETE FROM lookout_evaluations")
        db.execute("DELETE FROM email_lookouts")
    return {"deleted": True}


WEB_DIST = ROOT / "dist"
ASSETS = WEB_DIST / "assets"
if ASSETS.exists():
    app.mount("/assets", StaticFiles(directory=ASSETS), name="assets")


@app.get("/{path:path}")
def spa(path: str):
    requested = WEB_DIST / path
    if requested.is_file() and requested.resolve().is_relative_to(WEB_DIST.resolve()):
        return FileResponse(requested)
    index = WEB_DIST / "index.html"
    if index.exists():
        return FileResponse(index)
    return {"message": "Frontend isn't built yet. Start it with npm run dev."}
