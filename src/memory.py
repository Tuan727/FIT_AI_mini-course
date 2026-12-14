import json
import sqlite3
from typing import Any
from src.config import DB_PATH

MAX_HISTORY = 20


class MemoryManager:
    def __init__(self, db_path=DB_PATH) -> None:
        self.db_path = db_path
        self.init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS session_state (
                    session_id TEXT PRIMARY KEY,
                    summary TEXT DEFAULT '',
                    state_json TEXT DEFAULT '{}',
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT,
                    tool_calls TEXT,
                    tool_call_id TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tool_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    tool_name TEXT NOT NULL,
                    tool_args TEXT,
                    result TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS traces (
                    trace_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    user_input TEXT,
                    final_output TEXT,
                    status TEXT DEFAULT 'running',
                    total_tokens INTEGER DEFAULT 0,
                    duration_ms REAL DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS spans (
                    span_id TEXT PRIMARY KEY,
                    trace_id TEXT NOT NULL,
                    parent_span_id TEXT,
                    name TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    input_json TEXT,
                    output_json TEXT,
                    tokens INTEGER DEFAULT 0,
                    duration_ms REAL DEFAULT 0,
                    status TEXT DEFAULT 'ok',
                    error TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )

    # --- State & Summary ---
    def get_state(self, session_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT summary, state_json FROM session_state WHERE session_id = ?",
                (session_id,),
            ).fetchone()
        if not row:
            return {"summary": "", "state": {}}
        return {
            "summary": row["summary"] or "",
            "state": json.loads(row["state_json"] or "{}"),
        }

    def save_state(
        self,
        session_id: str,
        summary: str | None = None,
        state: dict[str, Any] | None = None,
    ) -> None:
        current = self.get_state(session_id)
        new_summary = current["summary"] if summary is None else summary
        new_state = current["state"] if state is None else state

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO session_state (session_id, summary, state_json, updated_at)
                VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(session_id) DO UPDATE SET
                    summary = excluded.summary,
                    state_json = excluded.state_json,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (session_id, new_summary, json.dumps(new_state, ensure_ascii=False)),
            )

    # --- History ---
    def add_msg(
        self,
        session_id: str,
        role: str,
        content: str | None = None,
        tool_calls: list[dict[str, Any]] | None = None,
        tool_call_id: str | None = None,
    ) -> None:
        calls_json = json.dumps(tool_calls, ensure_ascii=False) if tool_calls else None
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO history (session_id, role, content, tool_calls, tool_call_id)
                VALUES (?, ?, ?, ?, ?)
                """,
                (session_id, role, content, calls_json, tool_call_id),
            )

    def get_history(self, session_id: str, limit: int = MAX_HISTORY) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT role, content, tool_calls, tool_call_id
                FROM (
                    SELECT * FROM history
                    WHERE session_id = ?
                    ORDER BY id DESC
                    LIMIT ?
                )
                ORDER BY id ASC
                """,
                (session_id, limit),
            ).fetchall()

        msgs: list[dict[str, Any]] = []
        for row in rows:
            msg: dict[str, Any] = {"role": row["role"]}
            if row["content"] is not None:
                msg["content"] = row["content"]
            if row["tool_calls"]:
                msg["tool_calls"] = json.loads(row["tool_calls"])
            if row["tool_call_id"]:
                msg["tool_call_id"] = row["tool_call_id"]
            msgs.append(msg)
        return msgs

    def count_history(self, session_id: str) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS total FROM history WHERE session_id = ?",
                (session_id,),
            ).fetchone()
        return int(row["total"]) if row else 0

    def trim_history(self, session_id: str, keep_last: int = MAX_HISTORY) -> None:
        """Xóa các tin cũ, chỉ giữ lại keep_last tin gần nhất."""
        with self._connect() as conn:
            conn.execute(
                """
                DELETE FROM history
                WHERE session_id = ?
                  AND id NOT IN (
                      SELECT id FROM history
                      WHERE session_id = ?
                      ORDER BY id DESC
                      LIMIT ?
                  )
                """,
                (session_id, session_id, keep_last),
            )

    def clear_session(self, session_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM history WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM session_state WHERE session_id = ?", (session_id,))

    # --- Tool Logs ---
    def log_tool(
        self,
        session_id: str,
        tool_name: str,
        tool_args: dict[str, Any],
        result: str,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO tool_logs (session_id, tool_name, tool_args, result)
                VALUES (?, ?, ?, ?)
                """,
                (
                    session_id,
                    tool_name,
                    json.dumps(tool_args, ensure_ascii=False),
                    result,
                ),
            )

    def get_tool_logs(self, session_id: str, limit: int = 20) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT tool_name, tool_args, result, created_at
                FROM tool_logs
                WHERE session_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (session_id, limit),
            ).fetchall()
        return [dict(row) for row in rows]