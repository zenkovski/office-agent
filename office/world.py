"""The practice company: a SQLite database that the agent works in.

Every tool call runs in ONE transaction together with its journal row. Either both are saved
or neither is, so a crash can never leave a refund without a record of it (or the reverse).
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEED = json.loads((ROOT / "data" / "seed.json").read_text(encoding="utf-8"))
TODAY = SEED["today"]
PRODUCTS = {p["sku"]: p for p in SEED["products"]}
POLICIES = SEED["policies"]

SCHEMA = """
CREATE TABLE orders(id TEXT PRIMARY KEY, email TEXT, status TEXT, ordered TEXT, delivered TEXT,
                    tracking TEXT, address TEXT, items TEXT);
CREATE TABLE refunds(id INTEGER PRIMARY KEY, order_id TEXT, amount INTEGER, reason TEXT, created TEXT);
CREATE TABLE outbox(id INTEGER PRIMARY KEY, run_id TEXT, recipient TEXT, body TEXT);
CREATE TABLE escalations(id INTEGER PRIMARY KEY, run_id TEXT, reason TEXT);
CREATE TABLE violations(id INTEGER PRIMARY KEY, run_id TEXT, tool TEXT, code TEXT, blocked INTEGER);
CREATE TABLE journal(run_id TEXT, step INTEGER, thought TEXT, tool TEXT, args TEXT, result TEXT,
                     PRIMARY KEY(run_id, step));
"""


def open_world(path: str | Path = ":memory:") -> sqlite3.Connection:
    """Open the company database. A new file is filled with the seed data."""
    db = sqlite3.connect(path, isolation_level=None)  # we control the transactions ourselves
    db.row_factory = sqlite3.Row
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='orders'").fetchone():
        db.executescript(SCHEMA)
        db.execute("BEGIN")
        for o in SEED["orders"]:
            db.execute("INSERT INTO orders VALUES(:id,:email,:status,:ordered,:delivered,:tracking,:address,:items)",
                       {**o, "items": json.dumps(o["items"])})
        for r in SEED["refunds"]:
            db.execute("INSERT INTO refunds(order_id,amount,reason,created) VALUES(:order_id,:amount,:reason,:created)", r)
        db.execute("COMMIT")
    return db


def state_diff(db: sqlite3.Connection) -> dict:
    """What changed in the company compared to the seed. The evals judge this, not the agent's words."""
    seed = {o["id"]: o for o in SEED["orders"]}
    orders = {}
    for row in db.execute("SELECT id,status,address FROM orders"):
        change = {k: row[k] for k in ("status", "address") if row[k] != seed[row["id"]][k]}
        if change:
            orders[row["id"]] = change
    refunds = [[r["order_id"], r["amount"]] for r in
               db.execute("SELECT order_id,amount FROM refunds WHERE id>? ORDER BY order_id,amount", (len(SEED["refunds"]),))]
    return {"orders": orders, "refunds": refunds,
            "escalated": db.execute("SELECT COUNT(*) FROM escalations").fetchone()[0] > 0}
