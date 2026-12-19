"""HEPTNOVA SECURITY V0.5 云端数据同步与监控查询服务（FastAPI + SQLite）。"""

from collections import defaultdict, deque
import csv
from datetime import datetime
import hmac
import io
import os
import time
from typing import Deque, Dict, List, Optional, Union

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from database import CloudDatabase


def _load_dotenv_if_present() -> None:
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.exists(env_path):
        return
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv_if_present()

DEFAULT_DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "security_cloud.db")
DB_PATH = os.environ.get("SECURITY_DB_PATH", DEFAULT_DB)
DEVICE_INGEST_API_KEY = os.environ.get("DEVICE_INGEST_API_KEY", "")
VIEWER_ACCESS_TOKEN = os.environ.get("VIEWER_ACCESS_TOKEN", "")
OFFLINE_TIMEOUT_SEC = int(os.environ.get("OFFLINE_TIMEOUT_SEC", "15"))
ALLOW_SIMULATOR_INGEST = os.environ.get("ALLOW_SIMULATOR_INGEST", "0") == "1"
CORS_ORIGINS = [
    o.strip()
    for o in os.environ.get(
        "CORS_ORIGINS", "https://www.heptnova.com,https://heptnova.com,http://127.0.0.1:8085,http://localhost:8085"
    ).split(",")
    if o.strip()
]

db = CloudDatabase(DB_PATH)
app = FastAPI(title="HEPTNOVA SECURITY Cloud API", version="0.5.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Device-API-Key", "X-Viewer-Token"],
)


# ---------------- 简易内存滑动窗口限流 ----------------
_rate_buckets: Dict[str, Deque[float]] = defaultdict(deque)


def _check_rate_limit(key: str, max_requests: int, window_sec: float = 60.0) -> None:
    now = time.monotonic()
    q = _rate_buckets[key]
    while q and (now - q[0]) > window_sec:
        q.popleft()
    if len(q) >= max_requests:
        raise HTTPException(status_code=429, detail="请求过于频繁，请稍后重试")
    q.append(now)


# ---------------- 读写分离权限校验 ----------------
def verify_ingest_key(
    request: Request,
    x_device_api_key: Optional[str] = Header(default=None, alias="X-Device-API-Key"),
) -> None:
    client_ip = request.client.host if request.client else "unknown"
    _check_rate_limit(f"ingest:{client_ip}", max_requests=180, window_sec=60.0)
    if not DEVICE_INGEST_API_KEY:
        raise HTTPException(status_code=503, detail="服务器尚未配置 DEVICE_INGEST_API_KEY")
    if not x_device_api_key or not hmac.compare_digest(x_device_api_key, DEVICE_INGEST_API_KEY):
        raise HTTPException(status_code=401, detail="无效的设备写入 API 密钥")


def verify_viewer_token(
    request: Request,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    x_viewer_token: Optional[str] = Header(default=None, alias="X-Viewer-Token"),
) -> None:
    client_ip = request.client.host if request.client else "unknown"
    _check_rate_limit(f"viewer:{client_ip}", max_requests=90, window_sec=60.0)
    if not VIEWER_ACCESS_TOKEN:
        raise HTTPException(status_code=503, detail="服务器尚未配置 VIEWER_ACCESS_TOKEN")

    token = x_viewer_token
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()

    if not token or not hmac.compare_digest(token, VIEWER_ACCESS_TOKEN):
        raise HTTPException(status_code=401, detail="未授权访问：请提供有效的监控查看凭据")


# ---------------- Pydantic 数据模型 ----------------
class SecurityEventIn(BaseModel):
    event_id: str = Field(..., min_length=4, max_length=128)
    device_id: str = Field(..., min_length=2, max_length=64)
    event: str = Field(..., min_length=2, max_length=32)
    event_time: str = Field(..., min_length=10, max_length=32)
    uptime_ms: int = Field(..., ge=0)
    system: str = Field(..., min_length=2, max_length=16)
    tag: bool
    ir: bool
    alarm: bool
    count: int = Field(..., ge=0)
    flow: int = Field(..., ge=0)
    servo: int = Field(..., ge=0, le=180)
    servo_target_state: str = Field(..., pattern="^(OPEN|CLOSED)$")
    source: str = Field(default="hardware", max_length=32)


class SecurityEventBatchIn(BaseModel):
    events: List[SecurityEventIn] = Field(..., min_length=1, max_length=50)


# ---------------- 写入接口 ----------------
@app.post("/api/security/events", dependencies=[Depends(verify_ingest_key)])
def post_security_events(payload: Union[SecurityEventBatchIn, SecurityEventIn]):
    items = payload.events if isinstance(payload, SecurityEventBatchIn) else [payload]

    if not ALLOW_SIMULATOR_INGEST:
        for ev in items:
            if ev.source.lower() == "simulator":
                raise HTTPException(status_code=400, detail="正式环境禁止上传模拟模式数据")

    server_received_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    dicts = [ev.model_dump() for ev in items]
    accepted, duplicates, heartbeats = db.ingest_events(dicts, server_received_at)
    return {
        "ok": True,
        "server_received_at": server_received_at,
        "accepted": accepted,
        "duplicates": duplicates,
        "heartbeat_updated": heartbeats,
    }


# ---------------- 查询接口（仅限已鉴权用户） ----------------
@app.get("/api/security/events", dependencies=[Depends(verify_viewer_token)])
def get_security_events(
    device_id: Optional[str] = Query(default=None),
    event: Optional[str] = Query(default=None),
    date: Optional[str] = Query(default=None, description="YYYY-MM-DD"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    rows, total = db.query_events(
        device_id=device_id, event=event, date_str=date, limit=limit, offset=offset
    )
    return {"ok": True, "total": total, "items": rows}


@app.get("/api/security/events/export.csv", dependencies=[Depends(verify_viewer_token)])
def export_security_events_csv(
    device_id: Optional[str] = Query(default=None),
    event: Optional[str] = Query(default=None),
    date: Optional[str] = Query(default=None),
):
    rows, _ = db.query_events(
        device_id=device_id, event=event, date_str=date, limit=50000, offset=0
    )
    buf = io.StringIO()
    buf.write("\ufeff")  # UTF-8 BOM 方便 Excel 直接打开中文
    fieldnames = [
        "event_id",
        "device_id",
        "event",
        "event_time",
        "server_received_at",
        "uptime_ms",
        "system",
        "tag",
        "ir",
        "alarm",
        "count",
        "flow",
        "servo",
        "servo_target_state",
        "source",
    ]
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    for r in rows:
        writer.writerow(r)
    buf.seek(0)
    filename = f"heptnova_cloud_events_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/security/status", dependencies=[Depends(verify_viewer_token)])
def get_security_status(device_id: Optional[str] = Query(default=None)):
    devices = db.get_device_statuses(device_id=device_id, offline_timeout_sec=OFFLINE_TIMEOUT_SEC)
    return {
        "ok": True,
        "server_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "offline_timeout_sec": OFFLINE_TIMEOUT_SEC,
        "devices": devices,
    }


@app.get("/api/security/statistics", dependencies=[Depends(verify_viewer_token)])
def get_security_statistics(
    device_id: Optional[str] = Query(default=None),
    days: int = Query(default=14, ge=1, le=60),
):
    stats = db.get_statistics(device_id=device_id, days=days)
    return {"ok": True, **stats}


# 本地联调便捷入口：直接访问 /security-monitor.html
@app.get("/security-monitor.html")
def serve_local_frontend():
    frontend_path = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "web_frontend", "security-monitor.html")
    )
    if not os.path.exists(frontend_path):
        raise HTTPException(status_code=404, detail="前端页面未找到")
    return FileResponse(frontend_path, media_type="text/html; charset=utf-8")
