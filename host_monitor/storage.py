"""SQLite 本地异步存储模块：后台写线程避免阻塞 Tkinter 界面。"""

import csv
import os
import queue
import sqlite3
import threading
from typing import Any, Dict, List, Optional


class MonitorStorage:
    def __init__(self, db_path: str):
        self.db_path = db_path
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self._write_q: "queue.Queue[Optional[Tuple]]" = queue.Queue()
        self._init_schema()
        self._worker = threading.Thread(target=self._writer_loop, daemon=True)
        self._worker.start()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_schema(self) -> None:
        conn = self._connect()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    port TEXT NOT NULL,
                    is_simulated INTEGER NOT NULL DEFAULT 0,
                    connected_at TEXT NOT NULL,
                    disconnected_at TEXT,
                    disconnect_reason TEXT,
                    boot_time TEXT,
                    boot_time_estimated INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id INTEGER,
                    received_at TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    uptime_ms INTEGER,
                    system_state TEXT,
                    tag INTEGER,
                    ir INTEGER,
                    alarm INTEGER,
                    count INTEGER,
                    flow INTEGER,
                    servo_angle INTEGER,
                    note TEXT,
                    raw_json TEXT,
                    FOREIGN KEY(session_id) REFERENCES sessions(id)
                );

                CREATE INDEX IF NOT EXISTS idx_events_received_at ON events(received_at);
                CREATE INDEX IF NOT EXISTS idx_events_type ON events(event_type);

                CREATE TABLE IF NOT EXISTS cloud_queue (
                    event_id TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    retry_count INTEGER NOT NULL DEFAULT 0,
                    last_error TEXT,
                    created_at TEXT NOT NULL,
                    synced_at TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_cloud_queue_status
                    ON cloud_queue(status, created_at ASC);
                """
            )
            conn.commit()
        finally:
            conn.close()

    def _writer_loop(self) -> None:
        conn = self._connect()
        try:
            while True:
                item = self._write_q.get()
                if item is None:
                    self._write_q.task_done()
                    break
                sql, params = item
                try:
                    conn.execute(sql, params)
                    conn.commit()
                except sqlite3.Error:
                    pass
                finally:
                    self._write_q.task_done()
        finally:
            conn.close()

    def create_session(self, port: str, is_simulated: bool, connected_at: str) -> int:
        conn = self._connect()
        try:
            cur = conn.execute(
                "INSERT INTO sessions (port, is_simulated, connected_at) VALUES (?, ?, ?)",
                (port, 1 if is_simulated else 0, connected_at),
            )
            conn.commit()
            return int(cur.lastrowid)
        finally:
            conn.close()

    def update_session_boot_time(self, session_id: int, boot_time: str, estimated: bool) -> None:
        self._write_q.put(
            (
                "UPDATE sessions SET boot_time = ?, boot_time_estimated = ? WHERE id = ?",
                (boot_time, 1 if estimated else 0, session_id),
            )
        )

    def close_session(self, session_id: int, disconnected_at: str, reason: str) -> None:
        self._write_q.put(
            (
                "UPDATE sessions SET disconnected_at = ?, disconnect_reason = ? WHERE id = ?",
                (disconnected_at, reason, session_id),
            )
        )

    def log_event(
        self,
        session_id: Optional[int],
        received_at: str,
        event_type: str,
        uptime_ms: Optional[int] = None,
        system_state: Optional[str] = None,
        tag: Optional[bool] = None,
        ir: Optional[bool] = None,
        alarm: Optional[bool] = None,
        count: Optional[int] = None,
        flow: Optional[int] = None,
        servo_angle: Optional[int] = None,
        note: str = "",
        raw_json: str = "",
    ) -> None:
        self._write_q.put(
            (
                """
                INSERT INTO events (
                    session_id, received_at, event_type, uptime_ms, system_state,
                    tag, ir, alarm, count, flow, servo_angle, note, raw_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    received_at,
                    event_type,
                    uptime_ms,
                    system_state,
                    None if tag is None else (1 if tag else 0),
                    None if ir is None else (1 if ir else 0),
                    None if alarm is None else (1 if alarm else 0),
                    count,
                    flow,
                    servo_angle,
                    note,
                    raw_json,
                ),
            )
        )

    def flush(self) -> None:
        self._write_q.join()

    def query_events(
        self,
        event_type: str = "ALL",
        date_prefix: str = "",
        limit: int = 500,
        exclude_heartbeat: bool = False,
    ) -> List[Dict[str, Any]]:
        self.flush()
        sql = "SELECT * FROM events WHERE 1=1"
        params: List[Any] = []
        if event_type and event_type != "ALL":
            sql += " AND event_type = ?"
            params.append(event_type)
        elif exclude_heartbeat:
            sql += " AND event_type != 'HEARTBEAT'"
        if date_prefix:
            sql += " AND received_at LIKE ?"
            params.append(f"{date_prefix.strip()}%")
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)

        conn = self._connect()
        try:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def export_csv(
        self,
        csv_path: str,
        event_type: str = "ALL",
        date_prefix: str = "",
    ) -> int:
        rows = self.query_events(event_type=event_type, date_prefix=date_prefix, limit=100000)
        rows.reverse()
        headers = [
            "id",
            "session_id",
            "received_at",
            "event_type",
            "uptime_ms",
            "system_state",
            "tag",
            "ir",
            "alarm",
            "count",
            "flow",
            "servo_angle",
            "note",
            "raw_json",
        ]
        with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=headers)
            writer.writeheader()
            for row in rows:
                writer.writerow(row)
        return len(rows)

    # ---------------- V0.5 云端持久化待上传队列 ----------------
    def enqueue_cloud_event(self, event_id: str, payload_json: str, created_at: str) -> None:
        self._write_q.put(
            (
                """
                INSERT OR IGNORE INTO cloud_queue (event_id, payload_json, status, created_at)
                VALUES (?, ?, 'pending', ?)
                """,
                (event_id, payload_json, created_at),
            )
        )

    def fetch_pending_cloud_events(self, limit: int = 20) -> List[Dict[str, Any]]:
        self.flush()
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT event_id, payload_json, retry_count
                FROM cloud_queue
                WHERE status = 'pending'
                ORDER BY created_at ASC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def mark_cloud_synced(self, event_ids: List[str], synced_at: str) -> None:
        if not event_ids:
            return
        conn = self._connect()
        try:
            conn.executemany(
                "UPDATE cloud_queue SET status = 'synced', synced_at = ?, last_error = NULL WHERE event_id = ?",
                [(synced_at, eid) for eid in event_ids],
            )
            conn.commit()
        finally:
            conn.close()

    def mark_cloud_failed(self, event_ids: List[str], error_msg: str) -> None:
        if not event_ids:
            return
        conn = self._connect()
        try:
            conn.executemany(
                "UPDATE cloud_queue SET retry_count = retry_count + 1, last_error = ? WHERE event_id = ?",
                [(error_msg[:240], eid) for eid in event_ids],
            )
            conn.commit()
        finally:
            conn.close()

    def count_pending_cloud_events(self) -> int:
        conn = self._connect()
        try:
            row = conn.execute("SELECT COUNT(*) FROM cloud_queue WHERE status = 'pending'").fetchone()
            return int(row[0]) if row else 0
        finally:
            conn.close()

    def fetch_hardware_history_for_import(self, limit: int = 500) -> List[Dict[str, Any]]:
        """读取本地真实硬件历史事件（排除模拟会话与 HEARTBEAT/PARSE_ERROR），供手动导入。"""
        self.flush()
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT e.*
                FROM events e
                LEFT JOIN sessions s ON e.session_id = s.id
                WHERE COALESCE(s.is_simulated, 0) = 0
                  AND e.event_type NOT IN ('HEARTBEAT', 'PARSE_ERROR')
                  AND e.uptime_ms IS NOT NULL
                  AND e.system_state IS NOT NULL
                ORDER BY e.id ASC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def close(self) -> None:
        self._write_q.put(None)
        self._worker.join(timeout=3.0)
