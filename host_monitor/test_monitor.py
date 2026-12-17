"""host_monitor 本地自动化功能测试（不依赖真实 STM32 硬件）。"""

import os
import queue
import tempfile
import time

from protocol import parse_telemetry_line
from serial_worker import SimulatorThread
from storage import MonitorStorage


def test_protocol() -> None:
    good = (
        '{"event":"HEARTBEAT","uptime_ms":12500,"system":"NORMAL",'
        '"tag":false,"ir":false,"alarm":false,"count":0,"flow":2,"servo":30}'
    )
    frame, err = parse_telemetry_line(good)
    assert err is None and frame is not None
    assert frame.event == "HEARTBEAT"
    assert frame.uptime_ms == 12500
    assert frame.flow == 2 and frame.servo == 30

    # 截断 / 残缺 JSON 容错
    f2, e2 = parse_telemetry_line('{"event":"HEARTBEAT","uptime_ms":12')
    assert f2 is None and e2 is not None

    # 缺字段容错
    f3, e3 = parse_telemetry_line('{"event":"BOOT","uptime_ms":10}')
    assert f3 is None and "缺少字段" in (e3 or "")

    # 空行容错
    f4, e4 = parse_telemetry_line("   \r\n")
    assert f4 is None and e4 == "empty"


def test_storage_and_csv() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "test.db")
        csv_path = os.path.join(tmp, "export.csv")
        st = MonitorStorage(db_path)

        sid = st.create_session("COM3", False, "2026-12-16 18:30:00")
        st.update_session_boot_time(sid, "2026-12-16 18:29:50", estimated=True)
        st.log_event(
            sid, "2026-12-16 18:30:01", "HEARTBEAT",
            uptime_ms=11000, system_state="NORMAL", tag=False, ir=False,
            alarm=False, count=0, flow=1, servo_angle=30, raw_json='{"event":"HEARTBEAT"}'
        )
        st.log_event(
            sid, "2026-12-16 18:30:02", "ALARM_START",
            uptime_ms=12000, system_state="WARNING", tag=True, ir=True,
            alarm=True, count=1, flow=1, servo_angle=30, note="触发声光报警"
        )
        st.close_session(sid, "2026-12-16 18:30:10", "USER_DISCONNECT")

        all_rows = st.query_events()
        assert len(all_rows) == 2
        alarm_rows = st.query_events(event_type="ALARM_START", date_prefix="2026-12-16")
        assert len(alarm_rows) == 1 and alarm_rows[0]["count"] == 1

        exported = st.export_csv(csv_path, event_type="ALL", date_prefix="2026-12-16")
        assert exported == 2 and os.path.exists(csv_path)
        st.close()


def test_simulator() -> None:
    q: "queue.Queue" = queue.Queue()
    sim = SimulatorThread(q)
    sim.start()
    time.sleep(1.3)
    sim.stop()
    sim.join(timeout=2.0)

    events = []
    while not q.empty():
        kind, _, payload = q.get_nowait()
        if kind == "LINE":
            frame, err = parse_telemetry_line(payload)
            assert err is None and frame is not None
            events.append(frame.event)
    assert "BOOT" in events and "HEARTBEAT" in events


if __name__ == "__main__":
    test_protocol()
    test_storage_and_csv()
    test_simulator()
    # 验证 app.py 语法与可导入性
    import app  # noqa: F401
    print("ALL TESTS PASSED: protocol, storage/CSV, simulator, app import")
