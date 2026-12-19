"""HEPTNOVA SECURITY V0.5 可独立关闭的云端数据同步模块（纯标准库非阻塞实现）。"""

from dataclasses import asdict, dataclass
from datetime import datetime
import hashlib
import json
import os
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
import urllib.error
import urllib.request

from storage import MonitorStorage

# 舵机目标角度阈值（与 V0.4 固件 90°关 / 30°开 及 app.py 保持一致）
SERVO_OPEN_THRESHOLD = 60


@dataclass
class CloudConfig:
    enabled: bool = False
    server_url: str = "https://www.heptnova.com"
    device_id: str = "HEPTNOVA-GATE-01"
    api_key: str = ""
    heartbeat_interval_sec: int = 5


@dataclass
class CloudSyncStatus:
    connected: bool = False
    status_text: str = "云端同步已关闭"
    last_sync_at: str = "--"
    pending_count: int = 0
    last_error: str = ""


def load_cloud_config(config_path: str) -> CloudConfig:
    if not os.path.exists(config_path):
        return CloudConfig()
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        return CloudConfig(
            enabled=bool(raw.get("enabled", False)),
            server_url=str(raw.get("server_url", "https://www.heptnova.com")).rstrip("/"),
            device_id=str(raw.get("device_id", "HEPTNOVA-GATE-01")).strip() or "HEPTNOVA-GATE-01",
            api_key=str(raw.get("api_key", "")).strip(),
            heartbeat_interval_sec=max(2, int(raw.get("heartbeat_interval_sec", 5))),
        )
    except (OSError, ValueError, TypeError):
        return CloudConfig()


def save_cloud_config(config_path: str, cfg: CloudConfig) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(config_path)), exist_ok=True)
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(asdict(cfg), f, ensure_ascii=False, indent=2)


def make_stable_event_id(
    device_id: str,
    event: str,
    event_time: str,
    uptime_ms: int,
    count: int,
    flow: int,
    servo: int,
    system: str,
) -> str:
    """生成稳定、可复现的唯一事件 ID，确保重试与手动导入绝不重复入库。"""
    key = f"{device_id}|{event}|{event_time}|{uptime_ms}|{system}|{count}|{flow}|{servo}"
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
    return f"ev_{digest}"


def build_cloud_payload(
    device_id: str,
    event: str,
    event_time: str,
    uptime_ms: int,
    system: str,
    tag: bool,
    ir: bool,
    alarm: bool,
    count: int,
    flow: int,
    servo: int,
    source: str = "hardware",
) -> Dict[str, Any]:
    """构造 V0.5 规范事件对象（servo_target_state 仅表示舵机目标状态）。"""
    servo_target_state = "OPEN" if int(servo) < SERVO_OPEN_THRESHOLD else "CLOSED"
    event_id = make_stable_event_id(
        device_id=device_id,
        event=event,
        event_time=event_time,
        uptime_ms=int(uptime_ms),
        count=int(count),
        flow=int(flow),
        servo=int(servo),
        system=system,
    )
    return {
        "event_id": event_id,
        "device_id": device_id,
        "event": event,
        "event_time": event_time,
        "uptime_ms": int(uptime_ms),
        "system": system,
        "tag": bool(tag),
        "ir": bool(ir),
        "alarm": bool(alarm),
        "count": int(count),
        "flow": int(flow),
        "servo": int(servo),
        "servo_target_state": servo_target_state,
        "source": source,
    }


class CloudSyncWorker:
    """后台异步云端同步线程：断网续传、批量补传、独立启停，永不阻塞 GUI。"""

    def __init__(self, storage: MonitorStorage, config_path: str):
        self.storage = storage
        self.config_path = config_path
        self._lock = threading.Lock()
        self._cfg = load_cloud_config(config_path)
        self._status = CloudSyncStatus(
            status_text="等待同步" if self._cfg.enabled else "云端同步已关闭",
            pending_count=self.storage.count_pending_cloud_events(),
        )
        self._latest_heartbeat: Optional[Dict[str, Any]] = None
        self._last_hb_sent_mono: float = 0.0
        self._wake_event = threading.Event()
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def get_config(self) -> CloudConfig:
        with self._lock:
            return CloudConfig(**asdict(self._cfg))

    def update_config(self, cfg: CloudConfig, persist: bool = True) -> None:
        cfg.server_url = cfg.server_url.strip().rstrip("/")
        cfg.device_id = cfg.device_id.strip() or "HEPTNOVA-GATE-01"
        cfg.api_key = cfg.api_key.strip()
        if persist:
            save_cloud_config(self.config_path, cfg)
        with self._lock:
            self._cfg = cfg
            if not cfg.enabled:
                self._status.connected = False
                self._status.status_text = "云端同步已关闭"
                self._status.last_error = ""
            else:
                self._status.status_text = "已启用，等待同步"
        self._wake_event.set()

    def get_status(self) -> CloudSyncStatus:
        pending = self.storage.count_pending_cloud_events()
        with self._lock:
            self._status.pending_count = pending
            return CloudSyncStatus(**asdict(self._status))

    def submit_event(
        self,
        event: str,
        event_time: str,
        uptime_ms: int,
        system: str,
        tag: bool,
        ir: bool,
        alarm: bool,
        count: int,
        flow: int,
        servo: int,
        is_simulated: bool,
        source: str = "hardware",
    ) -> bool:
        """提交事件：模拟模式默认禁止上传；关键事件写入本地持久化队列，心跳走轻量在线更新。"""
        if is_simulated:
            return False

        cfg = self.get_config()
        if not cfg.enabled:
            return False

        payload = build_cloud_payload(
            device_id=cfg.device_id,
            event=event,
            event_time=event_time,
            uptime_ms=uptime_ms,
            system=system,
            tag=tag,
            ir=ir,
            alarm=alarm,
            count=count,
            flow=flow,
            servo=servo,
            source=source,
        )

        if event == "HEARTBEAT":
            with self._lock:
                self._latest_heartbeat = payload
            if (time.monotonic() - self._last_hb_sent_mono) >= cfg.heartbeat_interval_sec:
                self._wake_event.set()
            return True

        self.storage.enqueue_cloud_event(
            payload["event_id"], json.dumps(payload, ensure_ascii=False), event_time
        )
        self._wake_event.set()
        return True

    def import_historical_events(self, limit: int = 500) -> int:
        """手动导入升级前的本地真实硬件历史事件至待上传队列。"""
        cfg = self.get_config()
        rows = self.storage.fetch_hardware_history_for_import(limit=limit)
        imported = 0
        for r in rows:
            payload = build_cloud_payload(
                device_id=cfg.device_id,
                event=r["event_type"],
                event_time=r["received_at"],
                uptime_ms=int(r["uptime_ms"] or 0),
                system=r["system_state"] or "NORMAL",
                tag=bool(r["tag"]),
                ir=bool(r["ir"]),
                alarm=bool(r["alarm"]),
                count=int(r["count"] or 0),
                flow=int(r["flow"] or 0),
                servo=int(r["servo_angle"] if r["servo_angle"] is not None else 90),
                source="manual_import",
            )
            self.storage.enqueue_cloud_event(
                payload["event_id"], json.dumps(payload, ensure_ascii=False), r["received_at"]
            )
            imported += 1
        self.storage.flush()
        self._wake_event.set()
        return imported

    def _post_batch(self, cfg: CloudConfig, payloads: List[Dict[str, Any]]) -> Tuple[bool, str]:
        if not cfg.server_url or not cfg.api_key:
            return False, "未配置服务器地址或 API 密钥"

        url = f"{cfg.server_url}/api/security/events"
        body = json.dumps({"events": payloads}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json; charset=utf-8",
                "X-Device-API-Key": cfg.api_key,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=5.0) as resp:
                if 200 <= resp.status < 300:
                    return True, ""
                return False, f"HTTP {resp.status}"
        except urllib.error.HTTPError as exc:
            try:
                detail = exc.read().decode("utf-8", errors="ignore")[:120]
            except Exception:
                detail = str(exc.reason)
            return False, f"HTTP {exc.code}: {detail}"
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            return False, f"网络异常: {exc}"

    def _run_loop(self) -> None:
        backoff = 2.0
        while not self._stop_event.is_set():
            self._wake_event.wait(timeout=1.5)
            self._wake_event.clear()
            if self._stop_event.is_set():
                break

            cfg = self.get_config()
            if not cfg.enabled:
                continue

            # 1. 优先补传/发送持久化待上传队列中的关键事件
            pending = self.storage.fetch_pending_cloud_events(limit=20)
            if pending:
                event_ids = [row["event_id"] for row in pending]
                payloads = [json.loads(row["payload_json"]) for row in pending]
                ok, err = self._post_batch(cfg, payloads)
                now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                if ok:
                    self.storage.mark_cloud_synced(event_ids, now_str)
                    backoff = 2.0
                    with self._lock:
                        self._status.connected = True
                        self._status.status_text = "云端已连接"
                        self._status.last_sync_at = now_str
                        self._status.last_error = ""
                    # 若队列还有剩余，立即继续排空
                    if len(pending) == 20:
                        self._wake_event.set()
                    continue
                else:
                    self.storage.mark_cloud_failed(event_ids, err)
                    with self._lock:
                        self._status.connected = False
                        self._status.status_text = "同步失败（已缓存待补传）"
                        self._status.last_error = err
                    self._stop_event.wait(timeout=backoff)
                    backoff = min(30.0, backoff * 2.0)
                    continue

            # 2. 队列空闲时，按间隔发送最新心跳以刷新云端在线状态
            hb = None
            with self._lock:
                if (
                    self._latest_heartbeat is not None
                    and (time.monotonic() - self._last_hb_sent_mono) >= cfg.heartbeat_interval_sec
                ):
                    hb = self._latest_heartbeat
                    self._latest_heartbeat = None
            if hb is not None:
                ok, err = self._post_batch(cfg, [hb])
                now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                self._last_hb_sent_mono = time.monotonic()
                with self._lock:
                    if ok:
                        self._status.connected = True
                        self._status.status_text = "云端已连接"
                        self._status.last_sync_at = now_str
                        self._status.last_error = ""
                    else:
                        self._status.connected = False
                        self._status.status_text = "云端连接异常"
                        self._status.last_error = err

    def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        self._thread.join(timeout=3.0)
