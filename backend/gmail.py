"""Read-only Gmail OAuth and local message classification."""
import base64
import json
import re
import threading
from datetime import date, datetime, timedelta
from email.utils import parseaddr, parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

import keyring
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from . import jev, imap_gmail, bill_ai, feedback, lookout
from .settings import CREDENTIALS_FILE, SETTINGS
from .store import connect, upsert_item

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
SERVICE_NAME = "BillsDashboard-Gmail-OAuth"
connection_status: dict[str, dict] = {}
status_lock = threading.Lock()
scan_lock = threading.Lock()
ai_budget = threading.local()
MAX_JEV_BILL_CALLS_PER_SCAN = 20


def _account(account_key: str) -> dict:
    for item in SETTINGS.get("gmail_accounts", []):
        if item.get("key") == account_key:
            return item
    raise ValueError("Unknown Gmail account")


def is_connected(account_key: str) -> bool:
    return bool(imap_gmail.password(account_key) or keyring.get_password(SERVICE_NAME, account_key))


def start_oauth(account_key: str) -> None:
    account = _account(account_key)
    email = account.get("email", "").strip()
    if not email or "_GMAIL_ADDRESS" in email:
        raise ValueError("Add this Gmail address to settings.toml first.")
    if not CREDENTIALS_FILE.exists():
        raise ValueError("Add your Google Desktop OAuth file as credentials.json first.")
    with status_lock:
        current = connection_status.get(account_key, {})
        if current.get("state") == "connecting":
            return
        connection_status[account_key] = {"state": "connecting", "message": "Google sign-in is opening in your browser."}
    threading.Thread(target=_finish_oauth, args=(account_key, email), daemon=True).start()


def _finish_oauth(account_key: str, expected_email: str) -> None:
    try:
        flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES)
        credentials = flow.run_local_server(
            host="127.0.0.1", port=0, open_browser=True,
            authorization_prompt_message="Opening Google sign-in in your browser…",
            success_message="Gmail access connected. You can close this tab and return to the dashboard.",
        )
        service = build("gmail", "v1", credentials=credentials, cache_discovery=False)
        profile = service.users().getProfile(userId="me").execute()
        actual_email = profile.get("emailAddress", "").lower()
        if actual_email != expected_email.lower():
            with status_lock:
                connection_status[account_key] = {"state": "error", "message": "Google signed in to a different address than the one saved in settings."}
            return
        keyring.set_password(SERVICE_NAME, account_key, credentials.to_json())
        with status_lock:
            connection_status[account_key] = {"state": "connected", "message": "Connected. You can run the first scan."}
    except Exception:
        with status_lock:
            connection_status[account_key] = {"state": "error", "message": "Google sign-in did not finish. Check the setup details and try again."}


def get_service(account_key: str):
    raw = keyring.get_password(SERVICE_NAME, account_key)
    if not raw:
        raise ValueError("This Gmail account is not connected.")
    credentials = Credentials.from_authorized_user_info(json.loads(raw), SCOPES)
    if credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
        keyring.set_password(SERVICE_NAME, account_key, credentials.to_json())
    return build("gmail", "v1", credentials=credentials, cache_discovery=False)


def disconnect(account_key: str) -> None:
    try:
        keyring.delete_password(SERVICE_NAME, account_key)
    except keyring.errors.PasswordDeleteError:
        pass
    try:
        keyring.delete_password(imap_gmail.SERVICE, account_key)
    except keyring.errors.PasswordDeleteError:
        pass
    with status_lock:
        connection_status.pop(account_key, None)


class TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def _body_text(payload: dict) -> str:
    plain: list[str] = []
    html: list[str] = []

    def walk(part):
        data = part.get("body", {}).get("data")
        mime = part.get("mimeType", "")
        if data:
            try:
                decoded = base64.urlsafe_b64decode(data + "==").decode("utf-8", errors="replace")
                if mime == "text/plain":
                    plain.append(decoded)
                elif mime == "text/html":
                    html.append(decoded)
            except (ValueError, UnicodeError):
                pass
        for child in part.get("parts", []):
            walk(child)

    walk(payload)
    if plain:
        return "\n".join(plain)[:30000]
    parser = TextExtractor()
    parser.feed("\n".join(html))
    return "\n".join(parser.parts)[:30000]


MONTHS = {name.lower(): index for index, name in enumerate(
    ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"], 1)}
MONTHS.update({name[:3]: index for name, index in list(MONTHS.items())})


def _explicit_due_date(text: str) -> str | None:
    context = re.search(r"(?:due(?:\s+date)?|payment\s+due|pay\s+by|payable\s+by|renew(?:s|al)?\s+on)\D{0,28}([A-Za-z]{3,9}\s+\d{1,2}(?:,?\s+\d{4})?|\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?)", text, re.I)
    if not context:
        return None
    value = context.group(1).replace(",", " ").strip()
    month_match = re.match(r"([A-Za-z]{3,9})\s+(\d{1,2})(?:\s+(\d{4}))?$", value)
    if month_match:
        month = MONTHS.get(month_match.group(1).lower()) or MONTHS.get(month_match.group(1)[:3].lower())
        if not month:
            return None
        year = int(month_match.group(3)) if month_match.group(3) else date.today().year
        day = int(month_match.group(2))
        if not month_match.group(3) and (month, day) < (date.today().month, date.today().day):
            year += 1
        try:
            return date(year, month, day).isoformat()
        except ValueError:
            return None
    numeric = re.match(r"(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?$", value)
    if numeric:
        month, day = int(numeric.group(1)), int(numeric.group(2))
        year = int(numeric.group(3)) if numeric.group(3) else date.today().year
        if year < 100:
            year += 2000
        if not numeric.group(3) and (month, day) < (date.today().month, date.today().day):
            year += 1
        try:
            return date(year, month, day).isoformat()
        except ValueError:
            return None
    return None


def _explicit_payment_date(text: str, received_date: str) -> str | None:
    match = re.search(
        r"(?:paid\s+on|payment\s+(?:was\s+)?(?:made|completed|processed)\s+on|processed\s+on)"
        r"\D{0,12}([A-Za-z]{3,9}\s+\d{1,2}(?:,?\s+\d{4})?|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}-\d{2}-\d{2})",
        text, re.I)
    if not match:
        return None
    value = match.group(1).replace(",", " ").strip()
    for pattern in ("%B %d %Y", "%b %d %Y", "%B %d", "%b %d", "%m/%d/%Y", "%m-%d-%Y", "%m/%d/%y", "%m-%d-%y", "%Y-%m-%d"):
        try:
            parsed = datetime.strptime(value, pattern).date()
            if "%Y" not in pattern and "%y" not in pattern:
                reference = date.fromisoformat(received_date)
                parsed = parsed.replace(year=reference.year)
                if parsed > reference:
                    parsed = parsed.replace(year=reference.year - 1)
            return parsed.isoformat()
        except ValueError:
            continue
    return None


def _amount(text: str) -> tuple[float | None, str | None]:
    pattern = r"(?:amount\s+(?:due|charged|paid)|balance\s+due|invoice\s+total|order\s+total|purchase\s+total|grand\s+total|total\s+paid|total|charged|payment\s+of)\s*(?:is|of|:)?\s*(USD\s*)?([€£$])?\s*(\d[\d,]*(?:\.\d{2})?)"
    match = re.search(pattern, text, re.I)
    if not match:
        match = re.search(r"\$\s*(\d[\d,]*\.\d{2})", text)
        if not match:
            return None, None
        return float(match.group(1).replace(",", "")), "USD"
    symbol = match.group(2)
    currency = "EUR" if symbol == "€" else "GBP" if symbol == "£" else "USD" if symbol == "$" or match.group(1) else None
    amount = match.group(3).replace(",", "")
    try:
        return float(amount), currency
    except ValueError:
        return None, currency


def _autopay_details(text: str) -> tuple[bool, str | None]:
    """Detect affirmative scheduling language; invitations or failures are not confirmation."""
    sentences = re.split(r"(?<=[.!?])\s+|[\r\n]+", text)
    negative = re.compile(r"\b(?:not\s+(?:enrolled|enabled|scheduled|active|set\s+up)|isn.t\s+(?:enabled|active|scheduled)|cancel(?:led|ed)|disabled|turned\s+off|failed|unsuccessful|sign\s+up|enroll\s+in|set\s+up|activate|enable\s+auto|learn\s+about)\b", re.I)
    affirmative = re.compile(r"\b(?:auto[ -]?pay(?:ment)?\s+(?:(?:is|has\s+been)\s+)?(?:scheduled|enabled|active|enrolled|set\s+up)|(?:you(?:'|’)ve\s+got|you\s+have|enrolled\s+in)\s+auto[ -]?pay|(?:will\s+be|is\s+scheduled\s+to\s+be)\s+(?:automatically\s+)?(?:paid|charged|withdrawn|drafted)|automatically\s+(?:be\s+)?(?:paid|charged|withdrawn|drafted))\b", re.I)
    for sentence in sentences:
        if negative.search(sentence):
            continue
        has_auto = re.search(r"\b(?:auto[ -]?pay(?:ment)?|automatic(?:ally)?|direct\s+debit)\b", sentence, re.I)
        if has_auto and affirmative.search(sentence):
            return True, "Email states that automatic payment is enabled or scheduled."
    return False, None


def classify_message(account: dict, message: dict) -> dict | None:
    headers = {h.get("name", "").lower(): h.get("value", "") for h in message.get("payload", {}).get("headers", [])}
    sender_name, sender_email = parseaddr(headers.get("from", ""))
    subject = headers.get("subject", "")[:500]
    body = _body_text(message.get("payload", {}))
    message_date_header = headers.get("date", "")
    forwarded_from = re.search(r"(?im)^From:\s*(.+)$", body)
    forwarded_subject = re.search(r"(?im)^Subject:\s*(.+)$", body)
    forwarded_date = re.search(r"(?im)^(?:Date|Sent):\s*(.+)$", body)
    if forwarded_from and forwarded_subject:
        original_name, original_email = parseaddr(forwarded_from.group(1).strip())
        if original_email and "@" in original_email:
            sender_name, sender_email = original_name, original_email
            subject = forwarded_subject.group(1).strip()[:500]
            if forwarded_date:
                message_date_header = forwarded_date.group(1).strip()
    combined = f"{subject}\n{body}"[:30000]
    sender_lower = sender_email.lower()
    payment_confirmation = bool(re.search(
        r"\b(payment\s+(?:has been|was|is)\s+(?:successfully\s+)?(?:received|completed|processed)|payment received|"
        r"successfully\s+paid|paid\s+in\s+full|we['’]ve\s+received\s+your\s+payment|"
        r"your\s+payment\s+went\s+through|thank\s+you\s+for\s+your\s+payment)\b", combined, re.I))
    purchase_confirmation = bool(re.search(
        r"\b(order confirmation|purchase confirmation|purchase receipt|receipt for (?:your )?order|"
        r"order placed|order (?:is|has been) confirmed|thanks for your order|thank you for your purchase|"
        r"you bought|purchase of|purchase complete|order total)\b", combined, re.I))
    detection = SETTINGS.get("detection", {})
    sensitivity = int(detection.get("sensitivity", 3))
    allowlist = detection.get("offer_allowlist", [])
    explicit_bill = re.search(r"\b(invoice|bill|statement|payment due|amount due|balance due|pay by|autopay|utility bill)\b", combined, re.I)
    broader_bill = re.search(r"\b(billing statement|medical bill|patient balance|patient responsibility|new statement available)\b", combined, re.I)
    sensitive_bill = re.search(r"\b(explanation of benefits|claim processed|account balance|billing notice|amount owed)\b", combined, re.I)
    if any(entry.lower() in sender_lower for entry in allowlist if entry):
        kind = "offer"
    elif payment_confirmation or purchase_confirmation or re.search(r"\b(receipt|payment received|charged your|transaction receipt|purchase complete)\b", combined, re.I):
        kind = "charge"
    elif explicit_bill or (sensitivity >= 3 and broader_bill) or (sensitivity >= 4 and sensitive_bill) or (sensitivity >= 5 and re.search(r"\b(patient|hospital|clinic|medical|insurance)\b", combined, re.I)):
        kind = "bill"
    elif re.search(r"\b(security alert|account alert|service outage|maintenance|delivery update|appointment reminder|verification code|service notice)\b", combined, re.I):
        kind = "notice"
    elif feedback.matches(sender_email, subject, f"{account.get('key')}:{message['id']}").get("paid"):
        kind = "bill"
    else:
        return None

    due_date = _explicit_due_date(combined)
    amount, currency = _amount(combined)
    confidence = "high" if kind == "bill" and due_date and amount else "medium" if due_date or amount else "needs-review"
    ai_reason = None
    if kind == "bill" and confidence == "needs-review" and hasattr(ai_budget, "remaining"):
        decision, source = bill_ai.classify(subject, sender_email, body, ai_budget)
        if decision == "not_bill":
            ai_reason = "AI suggests this may not be a bill; please review before dismissing."
        elif decision == "bill":
            ai_reason = "Identified as a possible bill by " + source + "; amount or due date is not clear."
        else:
            ai_reason = "AI could not resolve whether this is a bill (" + source + "). Please review."

    autopay, autopay_evidence = _autopay_details(combined) if kind == "bill" else (False, None)
    autopay_cancelled = bool(re.search(r"\b(?:auto[ -]?pay(?:ment)?\s+(?:is\s+|has\s+been\s+)?(?:cancelled|canceled|disabled|off|failed)|(?:cancelled|canceled|disabled|failed)\s+auto[ -]?pay)\b", combined, re.I))
    unpaid_notice = bool(kind == "bill" and re.search(r"\b(payment due|past due|overdue|unpaid|still outstanding|amount owed|balance due|payment reminder|not received your payment)\b", combined, re.I))
    try:
        message_date = parsedate_to_datetime(message_date_header).date().isoformat()
    except (TypeError, ValueError, OverflowError):
        message_date = date.today().isoformat()
    merchant = sender_name.strip() or sender_email.split("@", 1)[0]
    purchase_ref_match = re.search(r"\b(?:order|receipt|transaction)\s*(?:number|no\.?|#|id)\s*[:#-]?\s*([A-Z0-9-]{5,32})", combined, re.I)
    account_email = account.get("email", "")
    return {
        "id": f"{account.get('key')}:{message['id']}",
        "account_key": account.get("key"),
        "account_email": account_email,
        "message_id": message["id"],
        "kind": kind,
        "merchant": merchant[:140],
        "sender": sender_email[:254],
        "subject": subject,
        "amount": amount,
        "currency": currency,
        "due_date": due_date,
        "message_date": message_date,
        "confidence": confidence,
        "evidence": ai_reason or f"Matched {kind} language in the sender, subject, or message. Review dates and amounts before relying on them.",
        "payment_confirmation": payment_confirmation,
        "unpaid_notice": unpaid_notice,
        "payment_date": _explicit_payment_date(combined, message_date),
        "activity_type": "purchase" if purchase_confirmation else "payment" if payment_confirmation else "charge" if kind == "charge" else "",
        "purchase_ref": purchase_ref_match.group(1)[:32] if purchase_ref_match else None,
        "autopay": autopay,
        "autopay_evidence": autopay_evidence,
        "autopay_cancelled": autopay_cancelled,
    }


def _sender_domain(value: str) -> str:
    return value.rsplit("@", 1)[-1].strip().lower() if "@" in value else ""


def _merchant_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def _reconcile_payment(item: dict) -> None:
    """Auto-confirm only an explicit confirmation with a unique exact match."""
    if item.get("kind") != "charge" or not item.get("payment_confirmation"):
        return
    amount, currency = item.get("amount"), item.get("currency")
    if amount is None or not currency:
        return
    with connect() as db:
        bills = db.execute("SELECT * FROM items WHERE kind='bill' AND status='upcoming' AND amount IS NOT NULL AND currency=?", (currency,)).fetchall()
    matching = []
    domain = _sender_domain(item["sender"])
    merchant = _merchant_key(item["merchant"])
    subject = _merchant_key(item.get("subject", ""))
    for bill_row in bills:
        bill = dict(bill_row)
        if round(float(bill["amount"]) * 100) != round(float(amount) * 100):
            continue
        bill_merchant = _merchant_key(bill["merchant"])
        same_domain = bool(domain and domain == _sender_domain(bill["sender"]))
        same_merchant = bool(merchant and merchant == bill_merchant)
        named_in_subject = bool(len(bill_merchant) >= 4 and bill_merchant in subject)
        matching.append({**bill, "_direct_identity": same_domain or same_merchant or named_in_subject})
    if len(matching) != 1:
        if matching:
            with connect() as db:
                for candidate in matching:
                    db.execute("UPDATE items SET confidence='needs-review', evidence=? WHERE id=? AND status='upcoming'",
                               ("A payment confirmation matches this amount but more than one bill candidate exists. Review the source emails.", candidate["id"]))
        return

    bill = matching[0]
    direct_identity = bool(bill.pop("_direct_identity", False))
    jev_probability = None
    if not direct_identity and not jev.status()["enabled"]:
        with connect() as db:
            db.execute("UPDATE items SET confidence='needs-review', evidence=? WHERE id=?",
                       ("A payment confirmation has the exact amount and currency, but the merchant link is uncertain. Review before marking paid.", bill["id"]))
        return
    if not direct_identity and jev.status()["enabled"]:
        # Jev is reserved for low-confidence identity links and cached per email/bill pair.
        state = {
            "task": "Assess whether this email confirms a completed payment.",
            "merchant": item["merchant"][:80],
            "sender_domain": domain,
            "subject": item["subject"][:140],
            "amount_minor_units": round(float(amount) * 100),
            "currency": currency,
            "email_date": item["message_date"],
            "has_explicit_completed_payment_phrase": True,
            "candidate_bill_amount_minor_units": round(float(bill["amount"]) * 100),
            "candidate_bill_currency": bill["currency"],
            "candidate_bill_merchant": bill["merchant"][:80],
        }
        jev_probability, result = jev.assess_payment_confirmation(
            account_key=item["account_key"], message_id=item["message_id"],
            candidate_bill_id=bill["id"], state=state)
        if result != "confirm":
            with connect() as db:
                db.execute("UPDATE items SET confidence='needs-review', evidence=? WHERE id=?",
                           ("Possible payment email matches this bill, but confirmation was not strong enough to mark it paid. Review the source email.", bill["id"]))
            return

    with connect() as db:
        paid_on = item.get("payment_date") or item["message_date"]
        date_basis = "message_explicit" if item.get("payment_date") else "email_received"
        db.execute("""UPDATE items SET status='paid',paid_on=?,paid_date_basis=?,
            payment_message_id=?,jev_probability=?,evidence=? WHERE id=? AND status='upcoming'""",
            (paid_on, date_basis, item["message_id"], jev_probability,
             "Marked paid from an explicit confirmation with an exact amount and currency and a unique bill match across connected inboxes. The paid date came from the email body." if date_basis == "message_explicit" else "Payment confirmation received with an exact amount and currency and a unique bill match across connected inboxes; the email did not name a separate payment date, so this is the confirmation email date.", bill["id"]))


def _reconcile_saved_payments(account_key: str) -> None:
    with connect() as db:
        payments = db.execute("""SELECT * FROM items WHERE kind='charge'
            AND payment_confirmation=1 ORDER BY message_date DESC""").fetchall()
    for payment in payments:
        _reconcile_payment(dict(payment))


def _flag_payment_conflict(item: dict) -> None:
    """Flag a same-cycle unpaid reminder that follows a recent paid decision."""
    if (item.get("kind") != "bill" or item.get("payment_confirmation")
            or not item.get("unpaid_notice") or item.get("amount") is None
            or not item.get("currency")):
        return
    try:
        received = date.fromisoformat(item["message_date"])
    except (KeyError, TypeError, ValueError):
        return
    domain = _sender_domain(item.get("sender", ""))
    merchant = _merchant_key(item.get("merchant", ""))
    with connect() as db:
        paid_bills = db.execute("""SELECT id, merchant, sender, paid_on, due_date, purchase_ref
            FROM items WHERE kind='bill' AND status='paid' AND amount=? AND currency=? AND paid_on IS NOT NULL""",
            (item["amount"], item["currency"])).fetchall()
    for row in paid_bills:
        paid = dict(row)
        try:
            paid_on = date.fromisoformat(str(paid["paid_on"])[:10])
        except (TypeError, ValueError):
            continue
        if not 0 <= (received - paid_on).days <= 5:
            continue
        old_ref, new_ref = paid.get("purchase_ref"), item.get("purchase_ref")
        if old_ref and new_ref and old_ref != new_ref:
            continue
        due_date = item.get("due_date")
        if due_date:
            try:
                if (date.fromisoformat(due_date) - paid_on).days > 10:
                    continue
            except ValueError:
                pass
        old_merchant = _merchant_key(paid.get("merchant", ""))
        same_merchant = bool(merchant and old_merchant and (merchant == old_merchant or merchant in old_merchant or old_merchant in merchant))
        same_domain = bool(domain and domain == _sender_domain(paid.get("sender", "")))
        if not (same_merchant or same_domain):
            continue
        item["confidence"] = "payment-conflict"
        item["evidence"] = "This bill email reports an amount due within five days after a matching bill was marked paid. Check whether this is a delayed reminder or a payment issue; it has not been marked paid automatically."
        return


def _get_message(service, message_id: str, account: dict):
    message = service.users().messages().get(userId="me", id=message_id, format="full").execute()
    if getattr(ai_budget, "lookouts", None):
        try:
            lookout.process(account, message, ai_budget.lookouts, ai_budget.lookout_budget)
        except Exception:
            ai_budget.lookout_budget["errors"] += 1
    item = classify_message(account, message)
    if item:
        _flag_payment_conflict(item)
        feedback.apply(item)
        feedback.apply_autopay(item)
        upsert_item(item)
        _reconcile_payment(item)
        if item["kind"] == "bill":
            _reconcile_saved_payments(item["account_key"])


def _full_sync(service, account: dict, days_override: int | None = None) -> tuple[int, str]:
    profile = service.users().getProfile(userId="me").execute()
    cutoff = date.today() - timedelta(days=days_override if days_override is not None else int(SETTINGS.get("app", {}).get("initial_backfill_days", 60)))
    query = f"after:{cutoff.strftime('%Y/%m/%d')}"
    page = None
    count = 0
    messages = service.users().messages()
    while True:
        response = messages.list(userId="me", q=query, maxResults=100, pageToken=page).execute()
        for item in response.get("messages", []):
            _get_message(service, item["id"], account)
            count += 1
        page = response.get("nextPageToken")
        if not page:
            break
    latest = service.users().getProfile(userId="me").execute().get("historyId", profile.get("historyId", ""))
    return count, str(latest)


def scan_account(account_key: str, days_override: int | None = None) -> dict:
    account = _account(account_key)
    secret = imap_gmail.password(account_key)
    if secret:
        count = 0
        for message in imap_gmail.messages(account["email"], secret, days_override if days_override is not None else int(SETTINGS.get("app", {}).get("initial_backfill_days", 60))):
            if getattr(ai_budget, "lookouts", None):
                try:
                    lookout.process(account, message, ai_budget.lookouts, ai_budget.lookout_budget)
                except Exception:
                    ai_budget.lookout_budget["errors"] += 1
            item = classify_message(account, message)
            if item:
                _flag_payment_conflict(item)
                feedback.apply(item)
                feedback.apply_autopay(item)
                upsert_item(item)
                _reconcile_payment(item)
                if item["kind"] == "bill":
                    _reconcile_saved_payments(account_key)
            count += 1
        if days_override is None:
            with connect() as db:
                db.execute("""INSERT INTO sync_state(account_key, history_id, last_scan) VALUES(?,?,?)
                    ON CONFLICT(account_key) DO UPDATE SET history_id=excluded.history_id,last_scan=excluded.last_scan""",
                    (account_key, "imap", datetime.now().astimezone().isoformat()))
        return {"account": account.get("label", account_key), "messages_checked": count}
    service = get_service(account_key)
    if days_override is not None:
        count, _ = _full_sync(service, account, days_override)
        return {"account": account.get("label", account_key), "messages_checked": count}
    with connect() as db:
        row = db.execute("SELECT history_id FROM sync_state WHERE account_key=?", (account_key,)).fetchone()
    checkpoint = row["history_id"] if row else None
    if not checkpoint:
        count, new_history_id = _full_sync(service, account)
    else:
        count = 0
        messages = set()
        try:
            page = None
            latest = checkpoint
            while True:
                response = service.users().history().list(
                    userId="me", startHistoryId=checkpoint, historyTypes=["messageAdded"],
                    maxResults=500, pageToken=page,
                ).execute()
                latest = str(response.get("historyId", latest))
                for entry in response.get("history", []):
                    for added in entry.get("messagesAdded", []):
                        messages.add(added.get("message", {}).get("id"))
                page = response.get("nextPageToken")
                if not page:
                    break
            for message_id in messages - {None}:
                _get_message(service, message_id, account)
                count += 1
            new_history_id = latest
        except HttpError as exc:
            if getattr(getattr(exc, "resp", None), "status", None) != 404:
                raise
            count, new_history_id = _full_sync(service, account)
    with connect() as db:
        db.execute("""
            INSERT INTO sync_state(account_key, history_id, last_scan) VALUES(?,?,?)
            ON CONFLICT(account_key) DO UPDATE SET history_id=excluded.history_id,last_scan=excluded.last_scan
        """, (account_key, new_history_id, datetime.now().astimezone().isoformat()))
    return {"account": account.get("label", account_key), "messages_checked": count}


def run_scan(days_override: int | None = None, include_lookouts: bool = True) -> list[dict]:
    if not scan_lock.acquire(blocking=False):
        return [{"status": "already_running"}]
    try:
        ai_budget.remaining = None
        ai_budget.jev_remaining = MAX_JEV_BILL_CALLS_PER_SCAN
        ai_budget.lookouts = lookout.profiles() if include_lookouts else []
        results = []
        for account in SETTINGS.get("gmail_accounts", []):
            if is_connected(account.get("key", "")):
                try:
                    ai_budget.lookout_budget = {"remaining": None, "checked": 0, "unchecked": 0, "errors": 0, "jev_remaining": 5, "jev_attempts": 0, "unresolved": 0}
                    result = scan_account(account["key"], days_override=days_override)
                    if ai_budget.lookouts:
                        result["lookout"] = {**ai_budget.lookout_budget}
                    results.append(result)
                except Exception:
                    results.append({"account": account.get("label", "Gmail account"), "status": "error"})
        return results
    finally:
        scan_lock.release()
