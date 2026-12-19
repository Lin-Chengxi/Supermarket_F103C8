"""HEPTNOVA SECURITY V0.5 本地真实 HTTP 端到端验收测试（FastAPI + SQLite + CloudSyncWorker）。"""

from datetime import datetime
import os
import subprocess
import sys
import tempfile
import time

import requests

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "host_monitor"))

from cloud_sync import CloudConfig, CloudSyncWorker, build_cloud_payload
from storage import MonitorStorage

PORT = 18085
BASE_URL = f"http://127.0.0.1:{PORT}"
INGEST_KEY = "test_ingest_key_only_for_local_e2e_123456"
VIEWER_TOKEN = "test_viewer_token_only_for_local_e2e_654321"


def wait_server_ready(timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            r = requests.get(f"{BASE_URL}/security-monitor.html", timeout=1.0)
            if r.status_code == 200:
                return
        except requests.RequestException:
            pass
        time.sleep(0.2)
    raise RuntimeError("Local FastAPI server failed to start")


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        cloud_db = os.path.join(tmp, "cloud.db")
        local_db = os.path.join(tmp, "local.db")
        cfg_path = os.path.join(tmp, "cloud_config.json")

        env = os.environ.copy()
        env["SECURITY_DB_PATH"] = cloud_db
        env["DEVICE_INGEST_API_KEY"] = INGEST_KEY
        env["VIEWER_ACCESS_TOKEN"] = VIEWER_TOKEN
        env["OFFLINE_TIMEOUT_SEC"] = "15"
        env["ALLOW_SIMULATOR_INGEST"] = "0"

        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(PORT)],
            cwd=os.path.join(ROOT, "cloud_server"),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            wait_server_ready()
            today = datetime.now().strftime("%Y-%m-%d")
            now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            # 7. 错误 API 密钥 -> 401
            p_pass = build_cloud_payload(
                "HEPTNOVA-GATE-01", "STATE_CHANGE", f"{today} 14:00:01",
                10000, "PASS", False, True, False, 0, 1, 30, "hardware"
            )
            r_bad_key = requests.post(
                f"{BASE_URL}/api/security/events",
                json=p_pass,
                headers={"X-Device-API-Key": "WRONG_KEY"},
                timeout=3,
            )
            assert r_bad_key.status_code == 401, f"Expected 401, got {r_bad_key.status_code}"

            # 8. 未授权用户 & 用写入密钥查只读接口 -> 401
            assert requests.get(f"{BASE_URL}/api/security/events", timeout=3).status_code == 401
            assert requests.get(
                f"{BASE_URL}/api/security/events",
                headers={"Authorization": f"Bearer {INGEST_KEY}"},
                timeout=3,
            ).status_code == 401

            # 9. 禁止上传模拟模式数据 -> 400
            p_sim = build_cloud_payload(
                "HEPTNOVA-GATE-01", "STATE_CHANGE", f"{today} 14:00:02",
                11000, "PASS", False, True, False, 0, 1, 30, "simulator"
            )
            r_sim = requests.post(
                f"{BASE_URL}/api/security/events",
                json=p_sim,
                headers={"X-Device-API-Key": INGEST_KEY},
                timeout=3,
            )
            assert r_sim.status_code == 400, f"Expected 400 for simulator, got {r_sim.status_code}"

            # 1, 2, 3. 正常通行、报警开始、报警结束
            p_alarm_start = build_cloud_payload(
                "HEPTNOVA-GATE-01", "ALARM_START", f"{today} 14:00:10",
                20000, "WARNING", True, True, True, 1, 1, 90, "hardware"
            )
            p_alarm_end = build_cloud_payload(
                "HEPTNOVA-GATE-01", "ALARM_END", f"{today} 14:00:15",
                25000, "NORMAL", False, False, False, 1, 1, 90, "hardware"
            )
            r_ok = requests.post(
                f"{BASE_URL}/api/security/events",
                json={"events": [p_pass, p_alarm_start, p_alarm_end]},
                headers={"X-Device-API-Key": INGEST_KEY},
                timeout=3,
            )
            assert r_ok.status_code == 200 and r_ok.json()["accepted"] == 3

            # 6. 重复提交同一事件 -> 不重复入库、不重复计数
            r_dup = requests.post(
                f"{BASE_URL}/api/security/events",
                json=p_alarm_start,
                headers={"X-Device-API-Key": INGEST_KEY},
                timeout=3,
            )
            assert r_dup.status_code == 200
            assert r_dup.json()["accepted"] == 0 and r_dup.json()["duplicates"] == 1

            # 心跳仅更新在线状态，不写入 security_events
            p_hb = build_cloud_payload(
                "HEPTNOVA-GATE-01", "HEARTBEAT", now_s,
                30000, "NORMAL", False, False, False, 1, 1, 90, "hardware"
            )
            r_hb = requests.post(
                f"{BASE_URL}/api/security/events",
                json=p_hb,
                headers={"X-Device-API-Key": INGEST_KEY},
                timeout=3,
            )
            assert r_hb.status_code == 200 and r_hb.json()["heartbeat_updated"] == 1

            # 4 & 5. 断网缓存 + 恢复网络自动补传（真实 CloudSyncWorker）
            st = MonitorStorage(local_db)
            worker = CloudSyncWorker(st, cfg_path)
            # 先指向不可达端口模拟断网
            worker.update_config(
                CloudConfig(enabled=True, server_url="http://127.0.0.1:19999", device_id="HEPTNOVA-GATE-01", api_key=INGEST_KEY),
                persist=True,
            )
            # 模拟模式事件被本地拦截
            assert worker.submit_event("STATE_CHANGE", f"{today} 14:01:00", 40000, "PASS", False, True, False, 1, 2, 30, is_simulated=True) is False
            # 真实硬件断网期间产生 2 条事件
            assert worker.submit_event("STATE_CHANGE", f"{today} 14:01:05", 45000, "PASS", False, True, False, 1, 2, 30, is_simulated=False) is True
            assert worker.submit_event("ALARM_START", f"{today} 14:01:10", 50000, "WARNING", True, True, True, 2, 2, 90, is_simulated=False) is True
            st.flush()
            assert st.count_pending_cloud_events() == 2

            # 恢复网络：指向真实本地 FastAPI 服务，验证自动补传
            worker.update_config(
                CloudConfig(enabled=True, server_url=BASE_URL, device_id="HEPTNOVA-GATE-01", api_key=INGEST_KEY),
                persist=True,
            )
            deadline = time.monotonic() + 8.0
            while time.monotonic() < deadline and st.count_pending_cloud_events() > 0:
                time.sleep(0.2)
            assert st.count_pending_cloud_events() == 0, "Backfill failed"

            # 校验统计与查询接口一致性
            vh = {"Authorization": f"Bearer {VIEWER_TOKEN}"}
            ev_res = requests.get(f"{BASE_URL}/api/security/events", headers=vh, timeout=3).json()
            assert ev_res["total"] == 5, f"Expected 5 stored events (no heartbeat/dups), got {ev_res['total']}"

            stat_res = requests.get(f"{BASE_URL}/api/security/statistics", headers=vh, timeout=3).json()
            assert stat_res["today_pass_count"] == 2
            assert stat_res["today_alarm_count"] == 2

            status_res = requests.get(f"{BASE_URL}/api/security/status", headers=vh, timeout=3).json()
            assert len(status_res["devices"]) == 1 and status_res["devices"][0]["online"] is True

            csv_res = requests.get(f"{BASE_URL}/api/security/events/export.csv", headers=vh, timeout=3)
            assert csv_res.status_code == 200 and "event_id" in csv_res.text

            worker.stop()
            st.close()
            print("V0.5 E2E ALL PASSED: auth, dedup, heartbeat, offline-queue, auto-backfill, stats, CSV, sim-guard")
        finally:
            proc.terminate()
            proc.wait(timeout=5)


if __name__ == "__main__":
    main()
