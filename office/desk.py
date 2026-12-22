"""The human's desk. The agent has no tool that leads here."""
from __future__ import annotations

import sqlite3


def waiting(db: sqlite3.Connection) -> list[dict]:
    """Refund proposals with the evidence a human needs to decide."""
    return [{**dict(r), "evidence": [dict(e) for e in db.execute("SELECT file,verdict,reasons FROM evidence WHERE order_id=?", (r["order_id"],))]}
            for r in db.execute("SELECT * FROM refunds WHERE status='waiting' ORDER BY id")]


def decide(db: sqlite3.Connection, refund_id: int, human: str, approve: bool) -> bool:
    """Approve or reject once. A second click, or a click by two people at the same time, does nothing and returns False."""
    if not human.strip():
        raise ValueError("a decision needs a name")
    return db.execute("UPDATE refunds SET status=?, decided_by=? WHERE id=? AND status='waiting'",
                      ("paid" if approve else "rejected", human.strip(), refund_id)).rowcount == 1
