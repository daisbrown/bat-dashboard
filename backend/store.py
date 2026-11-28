"""PostgreSQL storage for the local bills dashboard."""
import re
from typing import Any

import psycopg
from psycopg.rows import dict_row

from .settings import SETTINGS


class Connection:
    """Small compatibility layer for the app's existing parameterized SQL."""
    def __init__(self, connection):
        self._connection = connection

    def __enter__(self):
        self._connection.__enter__()
        return self

    def __exit__(self, exc_type, exc, tb):
        return self._connection.__exit__(exc_type, exc, tb)

    def execute(self, sql: str, values=()):
        query = sql.strip()
        ignore_insert = bool(re.match(r"INSERT\s+OR\s+IGNORE\s+INTO\b", query, re.I))
        if ignore_insert:
            query = re.sub(r"INSERT\s+OR\s+IGNORE\s+INTO\b", "INSERT INTO", query, count=1, flags=re.I)
            query = query.rstrip().rstrip(";") + " ON CONFLICT DO NOTHING"
        query = re.sub(r"(?<!:):([A-Za-z_][A-Za-z0-9_]*)", r"%(\1)s", query)
        query = query.replace("?", "%s")
        return self._connection.execute(query, values)

    def executescript(self, script: str):
        for statement in script.split(";"):
            if statement.strip():
                self.execute(statement)


def connect() -> Connection:
    config = SETTINGS.get("database", {})
    connection = psycopg.connect(
        dbname=config.get("name", "bills_dashboard"),
        user=config.get("user", "billsdashboard"),
        host=config.get("host", "/tmp"),
        port=int(config.get("port", 5432)),
        row_factory=dict_row,
    )
    return Connection(connection)


def initialize() -> None:
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS sync_state (
            account_key TEXT PRIMARY KEY,
            history_id TEXT,
            last_scan TEXT
        );
        CREATE TABLE IF NOT EXISTS items (
            id TEXT PRIMARY KEY,
            account_key TEXT NOT NULL,
            account_email TEXT NOT NULL,
            message_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            merchant TEXT NOT NULL,
            sender TEXT NOT NULL,
            subject TEXT NOT NULL,
            amount NUMERIC(12,2),
            currency TEXT,
            due_date TEXT,
            message_date TEXT NOT NULL,
            confidence TEXT NOT NULL,
            evidence TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'upcoming',
            snoozed_until TEXT,
            paid_on TEXT,
            paid_date_basis TEXT,
            payment_message_id TEXT,
            jev_probability DOUBLE PRECISION,
            payment_confirmation INTEGER NOT NULL DEFAULT 0,
            activity_type TEXT NOT NULL DEFAULT '',
            purchase_ref TEXT,
            UNIQUE(account_key, message_id)
        );
        CREATE TABLE IF NOT EXISTS reminder_events (
            item_id TEXT NOT NULL,
            alert_date TEXT NOT NULL,
            reminder_type TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(item_id, alert_date, reminder_type)
        );
        CREATE TABLE IF NOT EXISTS email_lookouts (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, definition TEXT NOT NULL,
            enabled BOOLEAN NOT NULL DEFAULT TRUE, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS lookout_evaluations (
            fingerprint TEXT PRIMARY KEY, lookout_id TEXT NOT NULL, account_key TEXT NOT NULL,
            message_id TEXT NOT NULL, state TEXT NOT NULL, evaluated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS lookout_matches (
            id TEXT PRIMARY KEY, lookout_id TEXT NOT NULL, account_key TEXT NOT NULL,
            account_email TEXT NOT NULL, message_id TEXT NOT NULL, subject TEXT NOT NULL,
            sender TEXT NOT NULL, evidence TEXT NOT NULL, state TEXT NOT NULL, found_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS deal_searches (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, definition TEXT NOT NULL,
            enabled BOOLEAN NOT NULL DEFAULT TRUE, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS deals (
            id TEXT PRIMARY KEY, profile_id TEXT NOT NULL, profile_name TEXT NOT NULL,
            account_key TEXT NOT NULL, merchant TEXT NOT NULL, title TEXT NOT NULL,
            price NUMERIC(12,2), currency TEXT, received_date TEXT NOT NULL,
            source_message_id TEXT NOT NULL, source_url TEXT NOT NULL DEFAULT '',
            fingerprint TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS deal_ai_cache (
            fingerprint TEXT PRIMARY KEY, extracted TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS deal_scan_state (
            id INTEGER PRIMARY KEY, last_scan TEXT, state TEXT NOT NULL,
            checked INTEGER NOT NULL DEFAULT 0, matched INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS feedback_patterns (
            item_id TEXT PRIMARY KEY, sender TEXT NOT NULL, subject_pattern TEXT NOT NULL,
            decision TEXT NOT NULL CHECK (decision IN ('paid','dismissed')), created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_feedback_pattern ON feedback_patterns(sender,subject_pattern);
        CREATE TABLE IF NOT EXISTS hidden_senders (
            sender TEXT PRIMARY KEY
        );
        CREATE TABLE IF NOT EXISTS jev_assessments (
            account_key TEXT NOT NULL,
            message_id TEXT NOT NULL,
            candidate_bill_id TEXT NOT NULL,
            fingerprint TEXT NOT NULL,
            probability DOUBLE PRECISION,
            result TEXT NOT NULL,
            checked_at TEXT NOT NULL,
            PRIMARY KEY(account_key, message_id, candidate_bill_id)
        );
        CREATE TABLE IF NOT EXISTS autopay_patterns (
            account_key TEXT NOT NULL, sender TEXT NOT NULL, subject_pattern TEXT NOT NULL,
            example_subject TEXT NOT NULL, created_at TEXT NOT NULL,
            PRIMARY KEY(account_key,sender,subject_pattern)
        );
        ALTER TABLE items ADD COLUMN IF NOT EXISTS autopay_user_confirmed BOOLEAN NOT NULL DEFAULT FALSE;
        ALTER TABLE items ADD COLUMN IF NOT EXISTS autopay_user_override SMALLINT;
        ALTER TABLE items ADD COLUMN IF NOT EXISTS autopay BOOLEAN NOT NULL DEFAULT FALSE;
        ALTER TABLE items ADD COLUMN IF NOT EXISTS autopay_evidence TEXT;
        ALTER TABLE lookout_evaluations ADD COLUMN IF NOT EXISTS source TEXT;
        ALTER TABLE lookout_evaluations ADD COLUMN IF NOT EXISTS probability DOUBLE PRECISION;
        CREATE INDEX IF NOT EXISTS idx_items_due ON items(due_date);
        CREATE INDEX IF NOT EXISTS idx_items_message_date ON items(message_date);
        """)


def rows(sql: str, values: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    with connect() as db:
        return [dict(row) for row in db.execute(sql, values).fetchall()]


def execute(sql: str, values: tuple[Any, ...] = ()) -> None:
    with connect() as db:
        db.execute(sql, values)


def upsert_item(item: dict[str, Any]) -> None:
    with connect() as db:
        duplicate = db.execute("""SELECT id FROM items
            WHERE account_key<>? AND lower(sender)=lower(?) AND lower(subject)=lower(?)
              AND kind=? AND message_date=? AND amount IS NOT DISTINCT FROM ?
              AND currency IS NOT DISTINCT FROM ? AND due_date IS NOT DISTINCT FROM ?
              AND (purchase_ref IS NOT DISTINCT FROM ?) LIMIT 1""",
            (item["account_key"], item["sender"], item["subject"], item["kind"],
             item["message_date"], item.get("amount"), item.get("currency"),
             item.get("due_date"), item.get("purchase_ref"))).fetchone()
        if duplicate:
            return
        db.execute("""
        INSERT INTO items(id, account_key, account_email, message_id, kind, merchant, sender,
                          subject, amount, currency, due_date, message_date, confidence, evidence,
                          payment_confirmation, activity_type, purchase_ref, autopay, autopay_evidence)
        VALUES(:id, :account_key, :account_email, :message_id, :kind, :merchant, :sender,
               :subject, :amount, :currency, :due_date, :message_date, :confidence, :evidence,
               :payment_confirmation, :activity_type, :purchase_ref, :autopay, :autopay_evidence)
        ON CONFLICT(account_key, message_id) DO UPDATE SET
          account_email=excluded.account_email, kind=excluded.kind, merchant=excluded.merchant,
          sender=excluded.sender, subject=excluded.subject, amount=excluded.amount,
          currency=excluded.currency, due_date=excluded.due_date,
          message_date=excluded.message_date, confidence=excluded.confidence,
          evidence=excluded.evidence, payment_confirmation=excluded.payment_confirmation,
          activity_type=excluded.activity_type, purchase_ref=excluded.purchase_ref,
          autopay=CASE WHEN items.autopay_user_override IS NOT NULL THEN items.autopay_user_override=1
             WHEN items.autopay_user_confirmed THEN TRUE ELSE excluded.autopay END,
          autopay_evidence=CASE WHEN items.autopay_user_override=0 THEN 'AutoPay removed by you.'
             WHEN items.autopay_user_override=1 OR items.autopay_user_confirmed THEN 'AutoPay confirmed by you.'
             ELSE excluded.autopay_evidence END
        """, {**item, "payment_confirmation": int(bool(item.get("payment_confirmation"))),
               "activity_type": item.get("activity_type", ""),
               "purchase_ref": item.get("purchase_ref"),
               "autopay": bool(item.get("autopay", False)),
               "autopay_evidence": item.get("autopay_evidence")})
