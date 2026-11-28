import tomllib
from pathlib import Path
import re

import tomli_w

ROOT = Path(__file__).resolve().parents[1]
SETTINGS_FILE = ROOT / "settings.toml"
DEFAULT_DATA = Path.home() / "Library" / "Application Support" / "BillsDashboard"


def load_settings() -> dict:
    if SETTINGS_FILE.exists():
        with SETTINGS_FILE.open("rb") as stream:
            return tomllib.load(stream)
    return {
        "app": {"host": "127.0.0.1", "port": 8767, "timezone": "local",
                "data_dir": str(DEFAULT_DATA), "initial_backfill_days": 60, "gmail_enabled": False},
        "gmail_accounts": [
            {"key": "personal", "label": "Personal", "email": ""},
            {"key": "other", "label": "Other", "email": ""},
            {"key": "third", "label": "Third", "email": ""},
        ],
        "detection": {"offer_allowlist": [], "sensitivity": 3},
        "reminders": {"days_before": [7, 2, 0], "repeat_overdue_daily": True,
                      "macos_notifications_enabled": False},
        "schedule": {"times": ["09:00", "15:00"]},
        "deals": {"enabled": False, "interval_hours": 2, "label": "SlickDeals"},
    }


SETTINGS = load_settings()
DATA_DIR = Path(SETTINGS.get("app", {}).get("data_dir", str(DEFAULT_DATA))).expanduser()
CREDENTIALS_FILE = ROOT / "credentials.json"


def save_accounts(accounts: list[dict]) -> None:
    SETTINGS["gmail_accounts"] = accounts
    SETTINGS_FILE.write_text(tomli_w.dumps(SETTINGS), encoding="utf-8")


def save_detection(config: dict) -> None:
    current = SETTINGS.setdefault("detection", {})
    current["sensitivity"] = config["sensitivity"]
    SETTINGS_FILE.write_text(tomli_w.dumps(SETTINGS), encoding="utf-8")


def save_reminders(config: dict) -> None:
    current = SETTINGS.setdefault("reminders", {})
    current["macos_notifications_enabled"] = config["macos_notifications_enabled"]
    SETTINGS_FILE.write_text(tomli_w.dumps(SETTINGS), encoding="utf-8")


def valid_email(value: str) -> bool:
    return bool(re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value.strip()))


def save_deals(config: dict) -> None:
    current = SETTINGS.setdefault("deals", {})
    current.update({"enabled": bool(config["enabled"]), "interval_hours": int(config["interval_hours"]), "label": config["label"]})
    SETTINGS_FILE.write_text(tomli_w.dumps(SETTINGS), encoding="utf-8")


def save_local_ai(config: dict) -> None:
    current = SETTINGS.setdefault("local_ai", {})
    current.update({"enabled": bool(config["enabled"]), "model": "qwen3.5:4b"})
    SETTINGS_FILE.write_text(tomli_w.dumps(SETTINGS), encoding="utf-8")
