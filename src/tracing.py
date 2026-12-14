import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from typing import Any
from src.config import DB_PATH


class Tracer:
    def __init__(self, session_id: str, user_input: str) -> None:
        self.trace_id = uuid.uuid4().hex[:12]
        self.session_id = session_id
        self.start_time = time.monotonic()
        self.total_tokens = 0
        self._exec(
            "INSERT INTO traces (trace_id, session_id, user_input) VALUES (?, ?, ?)",
            (self.trace_id, session_id, user_input),
        )

    def _exec(self, sql: str, params: tuple[Any, ...]) -> None:
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute(sql, params)

    @contextmanager
    def span(
        self,
        name: str,
        kind: str,
        input_data: Any = None,
        parent_span_id: str | None = None,
    ):
        span_id = uuid.uuid4().hex[:12]
        t0 = time.monotonic()
        meta: dict[str, Any] = {"output": None, "tokens": 0, "status": "ok", "error": None}
        try:
            yield meta
        except Exception as e:
            meta["status"] = "error"
            meta["error"] = str(e)
            raise
        finally:
            dur_ms = round((time.monotonic() - t0) * 1000, 2)
            self.total_tokens += meta["tokens"]
            self._exec(
                """
                INSERT INTO spans (
                    span_id, trace_id, parent_span_id, name, kind,
                    input_json, output_json, tokens, duration_ms, status, error
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    span_id,
                    self.trace_id,
                    parent_span_id,
                    name,
                    kind,
                    json.dumps(input_data, ensure_ascii=False, default=str),
                    json.dumps(meta["output"], ensure_ascii=False, default=str),
                    meta["tokens"],
                    dur_ms,
                    meta["status"],
                    meta["error"],
                ),
            )

    def finish(self, final_output: str, status: str = "ok") -> None:
        dur_ms = round((time.monotonic() - self.start_time) * 1000, 2)
        self._exec(
            """
            UPDATE traces
            SET final_output = ?, status = ?, total_tokens = ?, duration_ms = ?
            WHERE trace_id = ?
            """,
            (final_output, status, self.total_tokens, dur_ms, self.trace_id),
        )