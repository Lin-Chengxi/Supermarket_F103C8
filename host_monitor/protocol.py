"""V0.2 串口单行 JSON 遥测协议解析模块（严格遵循固件字段定义）。"""

from dataclasses import dataclass
import json
from typing import Optional, Tuple

REQUIRED_FIELDS = (
    "event",
    "uptime_ms",
    "system",
    "tag",
    "ir",
    "alarm",
    "count",
    "flow",
    "servo",
)

VALID_EVENTS = {
    "BOOT",
    "HEARTBEAT",
    "STATE_CHANGE",
    "SENSOR_CHANGE",
    "ALARM_START",
    "ALARM_END",
}


@dataclass
class TelemetryFrame:
    event: str
    uptime_ms: int
    system: str
    tag: bool
    ir: bool
    alarm: bool
    count: int
    flow: int
    servo: int
    raw_json: str


def parse_telemetry_line(raw_line: str) -> Tuple[Optional[TelemetryFrame], Optional[str]]:
    """解析单行 JSON 遥测帧，返回 (TelemetryFrame, 错误原因)。"""
    text = raw_line.strip()
    if not text:
        return None, "empty"

    try:
        obj = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, f"JSON 解析失败: {exc.msg}"

    if not isinstance(obj, dict):
        return None, "JSON 根节点不是对象"

    missing = [k for k in REQUIRED_FIELDS if k not in obj]
    if missing:
        return None, f"缺少字段: {', '.join(missing)}"

    try:
        frame = TelemetryFrame(
            event=str(obj["event"]),
            uptime_ms=int(obj["uptime_ms"]),
            system=str(obj["system"]),
            tag=bool(obj["tag"]),
            ir=bool(obj["ir"]),
            alarm=bool(obj["alarm"]),
            count=int(obj["count"]),
            flow=int(obj["flow"]),
            servo=int(obj["servo"]),
            raw_json=text,
        )
    except (TypeError, ValueError) as exc:
        return None, f"字段类型异常: {exc}"

    return frame, None
