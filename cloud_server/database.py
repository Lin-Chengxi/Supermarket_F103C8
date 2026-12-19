"""HEPTNOVA SECURITY V0.5 云端 SQLite 存储模块（独立于公开网站目录）。"""

from datetime import datetime, timedelta
import os
import sqlite3
from typing import Any, Dict, List, Optional, Tuple


class CloudDatabase:
    def __init__(self, db_path: str):
        self.db_path = db_path
        parent = os.path.dirname(os.path.abspath(db_path))
        os.makedirs(parent, exist_ok=True)
        self.init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def init_schema(self) -> None:
        conn = self._connect()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS devices (
                    device_id TEXT PRIMARY KEY,
                    last_event TEXT NOT NULL,
                    last_event_time TEXT NOT NULL,
                    last_server_received_at TEXT NOT NULL,
                    uptime_ms INTEGER,
                    system TEXT,
                    tag INTEGER,
                    ir INTEGER,
                    alarm INTEGER,
                    count INTEGER,
                    flow INTEGER,
                    servo INTEGER,
                    servo_target_state TEXT,
                    source TEXT
                );

                CREATE TABLE IF NOT EXISTS security_events (
                    event_id TEXT PRIMARY KEY,
                    device_id TEXT NOT NULL,
                    event TEXT NOT NULL,
                    event_time TEXT NOT NULL,
                    server_received_at TEXT NOT NULL,
                    uptime_ms INTEGER NOT NULL,
                    system TEXT NOT NULL,
                    tag INTEGER NOT NULL,
                    ir INTEGER NOT NULL,
                    alarm INTEGER NOT NULL,
                    count INTEGER NOT NULL,
                    flow INTEGER NOT NULL,
                    servo INTEGER NOT NULL,
                    servo_target_state TEXT NOT NULL,
                    source TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_sec_events_device_time
                    ON security_events(device_id, event_time DESC);
                CREATE INDEX IF NOT EXISTS idx_sec_events_type
                    ON security_events(event);
                CREATE INDEX IF NOT EXISTS idx_sec_events_event_time
                    ON security_events(event_time DESC);
                """
            )
            conn.commit()
        finally:
            conn.close()

    def ingest_events(
        self, items: List[Dict[str, Any]], server_received_at: str
    ) -> Tuple[int, int, int]:
        """写入事件批次，返回 (新增入库数, 去重跳过数, 心跳更新数)。"""
        accepted = 0
        duplicates = 0
        heartbeats = 0

        conn = self._connect()
        try:
            for item in items:
                # 始终刷新设备最新快照（用于在线状态判断与实时面板）
                conn.execute(
                    """
                    INSERT INTO devices (
                        device_id, last_event, last_event_time, last_server_received_at,
                        uptime_ms, system, tag, ir, alarm, count, flow,
                        servo, servo_target_state, source
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(device_id) DO UPDATE SET
                        last_event = CASE WHEN excluded.last_event_time >= devices.last_event_time THEN excluded.last_event ELSE devices.last_event END,
                        last_event_time = CASE WHEN excluded.last_event_time >= devices.last_event_time THEN excluded.last_event_time ELSE devices.last_event_time END,
                        last_server_received_at = excluded.last_server_received_at,
                        uptime_ms = CASE WHEN excluded.last_event_time >= devices.last_event_time THEN excluded.uptime_ms ELSE devices.uptime_ms END,
                        system = CASE WHEN excluded.last_event_time >= devices.last_event_time THEN excluded.system ELSE devices.system END,
                        tag = CASE WHEN excluded.last_event_time >= devices.last_event_time THEN excluded.tag ELSE devices.tag END,
                        ir = CASE WHEN excluded.last_event_time >= devices.last_event_time THEN excluded.ir ELSE devices.ir END,
                        alarm = CASE WHEN excluded.last_event_time >= devices.last_event_time THEN excluded.alarm ELSE devices.alarm END,
                        count = CASE WHEN excluded.last_event_time >= devices.last_event_time THEN excluded.count ELSE devices.count END,
                        flow = CASE WHEN excluded.last_event_time >= devices.last_event_time THEN excluded.flow ELSE devices.flow END,
                        servo = CASE WHEN excluded.last_event_time >= devices.last_event_time THEN excluded.servo ELSE devices.servo END,
                        servo_target_state = CASE WHEN excluded.last_event_time >= devices.last_event_time THEN excluded.servo_target_state ELSE devices.servo_target_state END,
                        source = excluded.source
                    """,
                    (
                        item["device_id"],
                        item["event"],
                        item["event_time"],
                        server_received_at,
                        item["uptime_ms"],
                        item["system"],
                        1 if item["tag"] else 0,
                        1 if item["ir"] else 0,
                        1 if item["alarm"] else 0,
                        item["count"],
                        item["flow"],
                        item["servo"],
                        item["servo_target_state"],
                        item["source"],
                    ),
                )

                # HEARTBEAT 仅更新在线快照，不逐条永久写入历史事件表
                if item["event"] == "HEARTBEAT":
                    heartbeats += 1
                    continue

                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO security_events (
                        event_id, device_id, event, event_time, server_received_at,
                        uptime_ms, system, tag, ir, alarm, count, flow,
                        servo, servo_target_state, source
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["event_id"],
                        item["device_id"],
                        item["event"],
                        item["event_time"],
                        server_received_at,
                        item["uptime_ms"],
                        item["system"],
                        1 if item["tag"] else 0,
                        1 if item["ir"] else 0,
                        1 if item["alarm"] else 0,
                        item["count"],
                        item["flow"],
                        item["servo"],
                        item["servo_target_state"],
                        item["source"],
                    ),
                )
                if cur.rowcount == 1:
                    accepted += 1
                else:
                    duplicates += 1

            conn.commit()
            return accepted, duplicates, heartbeats
        finally:
            conn.close()

    def query_events(
        self,
        device_id: Optional[str] = None,
        event: Optional[str] = None,
        date_str: Optional[str] = None,
        limit: int = 200,
        offset: int = 0,
    ) -> Tuple[List[Dict[str, Any]], int]:
        where = "WHERE 1=1"
        params: List[Any] = []
        if device_id:
            where += " AND device_id = ?"
            params.append(device_id)
        if event and event != "ALL":
            where += " AND event = ?"
            params.append(event)
        if date_str:
            where += " AND event_time LIKE ?"
            params.append(f"{date_str.strip()}%")

        conn = self._connect()
        try:
            total = conn.execute(f"SELECT COUNT(*) FROM security_events {where}", params).fetchone()[0]
            rows = conn.execute(
                f"SELECT * FROM security_events {where} ORDER BY event_time DESC, server_received_at DESC LIMIT ? OFFSET ?",
                params + [limit, offset],
            ).fetchall()
            result = []
            for r in rows:
                d = dict(r)
                d["tag"] = bool(d["tag"])
                d["ir"] = bool(d["ir"])
                d["alarm"] = bool(d["alarm"])
                result.append(d)
            return result, int(total)
        finally:
            conn.close()

    def get_device_statuses(
        self, device_id: Optional[str] = None, offline_timeout_sec: int = 15
    ) -> List[Dict[str, Any]]:
        conn = self._connect()
        try:
            if device_id:
                rows = conn.execute("SELECT * FROM devices WHERE device_id = ?", (device_id,)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM devices ORDER BY last_server_received_at DESC").fetchall()

            now = datetime.now()
            statuses = []
            for r in rows:
                d = dict(r)
                d["tag"] = bool(d["tag"])
                d["ir"] = bool(d["ir"])
                d["alarm"] = bool(d["alarm"])
                try:
                    last_dt = datetime.strptime(d["last_server_received_at"], "%Y-%m-%d %H:%M:%S")
                    age_sec = (now - last_dt).total_seconds()
                except ValueError:
                    age_sec = 999999.0
                is_online = age_sec <= offline_timeout_sec and d["last_event"] not in (
                    "HEARTBEAT_TIMEOUT",
                    "USER_DISCONNECT",
                )
                d["online"] = is_online
                d["seconds_since_last_seen"] = round(max(0.0, age_sec), 1)
                d["status_note"] = (
                    "在线"
                    if is_online
                    else "超时推断离线或已断开（不直接等同于设备断电）"
                )
                statuses.append(d)
            return statuses
        finally:
            conn.close()

    def get_statistics(self, device_id: Optional[str] = None, days: int = 14) -> Dict[str, Any]:
        today = datetime.now().strftime("%Y-%m-%d")
        start_day = (datetime.now() - timedelta(days=max(1, days) - 1)).strftime("%Y-%m-%d")

        where_dev = "AND device_id = ?" if device_id else ""
        dev_params = [device_id] if device_id else []

        conn = self._connect()
        try:
            today_pass = conn.execute(
                f"""
                SELECT COUNT(*) FROM security_events
                WHERE event_time LIKE ? AND event = 'STATE_CHANGE' AND system = 'PASS' {where_dev}
                """,
                [f"{today}%"] + dev_params,
            ).fetchone()[0]

            today_alarms = conn.execute(
                f"""
                SELECT COUNT(*) FROM security_events
                WHERE event_time LIKE ? AND event = 'ALARM_START' {where_dev}
                """,
                [f"{today}%"] + dev_params,
            ).fetchone()[0]

            recent_alarms_rows = conn.execute(
                f"""
                SELECT event_id, device_id, event_time, server_received_at, count, flow, servo, servo_target_state
                FROM security_events
                WHERE event = 'ALARM_START' {where_dev}
                ORDER BY event_time DESC LIMIT 10
                """,
                dev_params,
            ).fetchall()

            trend_rows = conn.execute(
                f"""
                SELECT substr(event_time, 1, 10) AS day,
                       SUM(CASE WHEN event = 'STATE_CHANGE' AND system = 'PASS' THEN 1 ELSE 0 END) AS pass_count,
                       SUM(CASE WHEN event = 'ALARM_START' THEN 1 ELSE 0 END) AS alarm_count
                FROM security_events
                WHERE substr(event_time, 1, 10) >= ? {where_dev}
                GROUP BY day
                ORDER BY day ASC
                """,
                [start_day] + dev_params,
            ).fetchall()

            trend_map = {r["day"]: {"date": r["day"], "pass_count": r["pass_count"], "alarm_count": r["alarm_count"]} for r in trend_rows}
            daily_trend = []
            for i in range(max(1, days)):
                d_str = (datetime.now() - timedelta(days=max(1, days) - 1 - i)).strftime("%Y-%m-%d")
                daily_trend.append(trend_map.get(d_str, {"date": d_str, "pass_count": 0, "alarm_count": 0}))

            return {
                "today": today,
                "today_pass_count": int(today_pass),
                "today_alarm_count": int(today_alarms),
                "recent_alarms": [dict(r) for r in recent_alarms_rows],
                "daily_trend": daily_trend,
            }
        finally:
            conn.close()
