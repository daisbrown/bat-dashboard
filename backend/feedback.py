"""Explicit feedback patterns, scoped to sender and normalized email subject."""
import re
from datetime import datetime
from .store import connect

def signature(sender, subject):
    sender = (sender or "").strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+", sender):
        return None
    text = (subject or "").lower().strip()
    text = re.sub(r"^(?:(?:re|fw|fwd)\s*:\s*)+", "", text)
    text = re.sub(r"\$?\b\d[\d,./:-]*\b", " ", text)
    text = re.sub(r"[^a-z]+", " ", text).strip()
    words = text.split()
    if len("".join(words)) < 8 or len(words) < 2:
        return None
    return sender, " ".join(words)[:240]

def remember(db, item, status):
    db.execute("DELETE FROM feedback_patterns WHERE item_id=?", (item["id"],))
    sig = signature(item["sender"], item["subject"])
    if status not in ("paid", "dismissed") or (status == "paid" and item.get("kind") != "bill") or not sig:
        return
    db.execute("""INSERT INTO feedback_patterns(item_id,sender,subject_pattern,decision,created_at)
      VALUES(?,?,?,?,?)""", (item["id"], sig[0], sig[1], status, datetime.now().astimezone().isoformat()))

def matches(sender, subject, item_id):
    sig = signature(sender, subject)
    if not sig:
        return {}
    with connect() as db:
        rows = db.execute("""SELECT decision, count(*) AS n FROM feedback_patterns
            WHERE sender=? AND subject_pattern=? AND item_id<>? GROUP BY decision""",
            (sig[0], sig[1], item_id)).fetchall()
    return {row["decision"]: row["n"] for row in rows}

def apply(item):
    counts = matches(item.get("sender"), item.get("subject"), item["id"])
    if not counts:
        return item
    if counts.get("paid") and counts.get("dismissed"):
        text = "You previously paid and dismissed similar messages; check this one."
    elif counts.get("paid"):
        text = "You marked a similar message paid before. Check this bill's own payment status."
    else:
        text = "You dismissed a similar message before. Check whether this one is relevant."
    item["evidence"] = (item.get("evidence", "") + " " + text).strip()
    return item


def autopay_signature(sender, subject):
    """Match monthly statement subject variants from one exact sender."""
    value = signature(sender, subject)
    if not value:
        return None
    months = r"\b(?:january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\b"
    subject_pattern = re.sub(months, " ", value[1])
    subject_pattern = " ".join(subject_pattern.split())
    if len(subject_pattern.replace(" ", "")) < 8 or len(subject_pattern.split()) < 2:
        return None
    return value[0], subject_pattern

def autopay_matches(account_key, sender, subject):
    sig = autopay_signature(sender, subject)
    if not sig:
        return False
    with connect() as db:
        result = db.execute("SELECT 1 FROM autopay_patterns WHERE account_key=? AND sender=? AND subject_pattern=?",
                            (account_key, sig[0], sig[1])).fetchone()
    return bool(result)

def apply_autopay(item):
    if item.get("kind") != "bill" or item.get("autopay") or item.get("autopay_cancelled"):
        return item
    if autopay_matches(item["account_key"], item.get("sender"), item.get("subject")):
        item["autopay"] = True
        item["autopay_evidence"] = "Matches an AutoPay pattern you saved; verify if your payment settings change."
    return item
