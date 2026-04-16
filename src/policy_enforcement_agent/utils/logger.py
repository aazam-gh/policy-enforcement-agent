from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from policy_enforcement_agent.agent.models import (
    AuditLogEntry,
    Decision,
    DecisionAction,
    LLMOutput,
    RuleResult,
    Transaction,
)

_DEFAULT_DB_PATH = Path(os.getenv("PEA_DB_PATH", "data/audit_logs.db"))


class AuditLogger:
    """SQLite-backed audit log for all transaction decisions."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or _DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    transaction_json TEXT NOT NULL,
                    llm_output_json TEXT,
                    rule_results_json TEXT NOT NULL,
                    final_action TEXT NOT NULL,
                    reasoning TEXT NOT NULL,
                    model_used TEXT,
                    fallback_mode INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_timestamp ON audit_logs(timestamp)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_action ON audit_logs(final_action)"
            )

    def log(self, decision: Decision) -> int:
        """Insert a decision into the audit log. Returns the row ID."""
        now = datetime.now(timezone.utc).isoformat()
        txn_json = decision.transaction.model_dump_json()
        llm_json = decision.llm_output.model_dump_json() if decision.llm_output else None
        rules_json = json.dumps(
            [r.model_dump(mode="json") for r in decision.rule_results]
        )

        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute(
                """
                INSERT INTO audit_logs
                    (timestamp, transaction_json, llm_output_json, rule_results_json,
                     final_action, reasoning, model_used, fallback_mode)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    now,
                    txn_json,
                    llm_json,
                    rules_json,
                    decision.final_action.value,
                    decision.reasoning,
                    decision.model_used,
                    int(decision.fallback_mode),
                ),
            )
            return cur.lastrowid  # type: ignore[no-any-return]

    def query(
        self,
        limit: int = 20,
        action: DecisionAction | None = None,
        employee: str | None = None,
    ) -> list[AuditLogEntry]:
        """Query audit logs with optional filters."""
        sql = "SELECT * FROM audit_logs WHERE 1=1"
        params: list[Any] = []

        if action:
            sql += " AND final_action = ?"
            params.append(action.value)
        if employee:
            sql += " AND transaction_json LIKE ?"
            params.append(f"%{employee}%")

        sql += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)

        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(sql, params).fetchall()

        return [_row_to_entry(row) for row in rows]


def _row_to_entry(row: tuple) -> AuditLogEntry:
    return AuditLogEntry(
        id=row[0],
        timestamp=datetime.fromisoformat(row[1]),
        transaction_json=row[2],
        llm_output_json=row[3],
        rule_results_json=row[4],
        final_action=DecisionAction(row[5]),
        reasoning=row[6],
        model_used=row[7],
        fallback_mode=bool(row[8]),
    )
