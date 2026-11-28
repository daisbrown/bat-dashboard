from datetime import date, datetime, timedelta
import subprocess

from .settings import SETTINGS
from . import store


def _apple_string(value: str) -> str:
    return '"' + value.replace('\\', '\\\\').replace('"', '\\\"').replace('\n', ' ') + '"'


def dispatch_due_notifications(now: date | None = None) -> int:
    config = SETTINGS.get("reminders", {})
    if not config.get("macos_notifications_enabled", False):
        return 0
    current = now or date.today()
    days_before = set(config.get("days_before", [7, 2, 0]))
    repeat_overdue = bool(config.get("repeat_overdue_daily", True))
    with store.connect() as db:
        rows = db.execute(
            "SELECT id, merchant, due_date FROM items WHERE kind='bill' AND status='upcoming' AND due_date IS NOT NULL"
        ).fetchall()
    sent = 0
    for row in rows:
        due = date.fromisoformat(str(row["due_date"])[:10])
        days_left = (due - current).days
        if days_left >= 0 and days_left not in days_before:
            continue
        if days_left < 0 and not repeat_overdue:
            continue
        reminder_type = "overdue" if days_left < 0 else f"due_{days_left}"
        with store.connect() as db:
            prior = db.execute(
                "SELECT 1 FROM reminder_events WHERE item_id=? AND alert_date=? AND reminder_type=?",
                (row["id"], current.isoformat(), reminder_type),
            ).fetchone()
        if prior:
            continue
        merchant = str(row["merchant"] or "A bill")[:100]
        title = "Bill is overdue" if days_left < 0 else "Bill due soon"
        if days_left < 0:
            message = f"{merchant} is past its due date. Open the dashboard to review."
        elif days_left == 0:
            message = f"{merchant} is due today. Open the dashboard to review."
        else:
            message = f"{merchant} is due in {days_left} days. Open the dashboard to review."
        subprocess.run(
            ["osascript", "-e", f"display notification {_apple_string(message)} with title {_apple_string(title)}"],
            check=True, capture_output=True, text=True,
        )
        with store.connect() as db:
            db.execute(
                "INSERT OR IGNORE INTO reminder_events(item_id, alert_date, reminder_type, created_at) VALUES(?,?,?,?)",
                (row["id"], current.isoformat(), reminder_type, datetime.now().astimezone().isoformat()),
            )
        sent += 1
    return sent
