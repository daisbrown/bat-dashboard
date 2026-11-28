"""Gmail IMAP access using a per-account app password."""
import base64
import email
import imaplib
from datetime import date, timedelta
from email import policy
import keyring

SERVICE = "BillsDashboard-Gmail-IMAP"

def password(key):
    return keyring.get_password(SERVICE, key)

def connect(address, secret):
    client = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=30)
    try:
        client.login(address, secret.replace(" ", ""))
        return client
    except Exception:
        client.logout()
        raise

def store_password(key, address, secret):
    client = connect(address, secret)
    try:
        status, _ = client.select('"[Gmail]/All Mail"', readonly=True)
        if status != "OK":
            raise ValueError("Could not open Gmail All Mail.")
    finally:
        client.logout()
    keyring.set_password(SERVICE, key, secret.replace(" ", ""))

def messages(address, secret, days=60):
    client = connect(address, secret)
    try:
        status, _ = client.select('"[Gmail]/All Mail"', readonly=True)
        if status != "OK":
            raise ValueError("Could not open Gmail All Mail.")
        since = (date.today() - timedelta(days=days)).strftime("%d-%b-%Y")
        status, data = client.uid("search", None, "SINCE", since)
        if status != "OK":
            raise ValueError("Gmail search failed.")
        for uid in data[0].split():
            status, result = client.uid("fetch", uid, "(X-GM-MSGID BODY.PEEK[])")
            if status != "OK":
                raise ValueError("Gmail message retrieval failed.")
            entry = next((part for part in result if isinstance(part, tuple)), None)
            if not entry:
                raise ValueError("Gmail returned an incomplete message.")
            import re
            match = re.search(rb"X-GM-MSGID (\d+)", entry[0])
            if not match:
                raise ValueError("Gmail did not return a message ID.")
            msg = email.message_from_bytes(entry[1], policy=policy.default)
            parts = []
            for part in msg.walk():
                if part.get_content_type() not in ("text/plain", "text/html") or part.get_content_disposition() == "attachment":
                    continue
                try:
                    content = part.get_content()
                    if isinstance(content, str):
                        parts.append({"mimeType": part.get_content_type(), "body": {"data": base64.urlsafe_b64encode(content.encode()).decode()}})
                except (ValueError, LookupError, UnicodeError):
                    continue
            yield {"id": format(int(match.group(1)), "x"), "payload": {"headers": [{"name": name, "value": str(value)} for name, value in msg.items()], "parts": parts}}
    finally:
        client.logout()


def selected_messages(address, secret, message_ids):
    """Fetch stored Gmail message IDs without changing read/unread state."""
    import re
    client = connect(address, secret)
    try:
        status, _ = client.select('"[Gmail]/All Mail"', readonly=True)
        if status != "OK":
            raise ValueError("Could not open Gmail All Mail.")
        for mid in message_ids:
            try:
                numeric_id = str(int(mid, 16))
            except (TypeError, ValueError):
                continue
            status, found = client.uid("search", None, "X-GM-MSGID", numeric_id)
            if status != "OK" or not found or not found[0]:
                continue
            status, result = client.uid("fetch", found[0].split()[0], "(BODY.PEEK[])")
            entry = next((part for part in result if isinstance(part, tuple)), None)
            if status != "OK" or not entry:
                continue
            msg = email.message_from_bytes(entry[1], policy=policy.default)
            parts = []
            for part in msg.walk():
                if part.get_content_type() not in ("text/plain", "text/html") or part.get_content_disposition() == "attachment":
                    continue
                try:
                    content = part.get_content()
                    if isinstance(content, str):
                        parts.append({"mimeType": part.get_content_type(), "body": {"data": base64.urlsafe_b64encode(content.encode()).decode()}})
                except (ValueError, LookupError, UnicodeError):
                    continue
            yield {"id": mid, "payload": {"headers": [{"name": name, "value": str(value)} for name, value in msg.items()], "parts": parts}}
    finally:
        client.logout()


def gmail_thread_id(address, secret, message_id):
    import re
    client = connect(address, secret)
    try:
        status, _ = client.select('"[Gmail]/All Mail"', readonly=True)
        if status != "OK":
            raise ValueError("Could not open Gmail All Mail.")
        numeric = str(int(message_id, 16))
        status, found = client.uid("search", None, "X-GM-MSGID", numeric)
        if status != "OK" or not found or not found[0]:
            raise ValueError("This message was not found in Gmail.")
        status, result = client.uid("fetch", found[0].split()[0], "(X-GM-THRID)")
        if status != "OK":
            raise ValueError("Could not find the Gmail conversation.")
        raw = b" ".join(part if isinstance(part, bytes) else part[0] for part in result if part)
        match = re.search(rb"X-GM-THRID (\d+)", raw)
        if not match:
            raise ValueError("Gmail did not return a conversation ID.")
        return format(int(match.group(1)), "x")
    finally:
        client.logout()
