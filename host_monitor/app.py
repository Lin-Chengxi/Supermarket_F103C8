"""HEPTNOVA SECURITY — Supermaret_F103C8 V0.3 Windows 上位机监控系统。"""

from datetime import datetime, timedelta
import os
import queue
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Dict, Optional

from cloud_sync import CloudConfig, CloudSyncWorker
from protocol import TelemetryFrame, parse_telemetry_line
from serial_worker import SerialReaderThread, SimulatorThread, list_serial_ports
from storage import MonitorStorage

BAUDRATE = 115200
HEARTBEAT_TIMEOUT_SEC = 3.0
MAX_LIVE_ROWS = 300

EVENT_FILTER_OPTIONS = [
    "ALL",
    "BOOT",
    "HEARTBEAT",
    "STATE_CHANGE",
    "SENSOR_CHANGE",
    "ALARM_START",
    "ALARM_END",
    "RECONNECTED",
    "HEARTBEAT_TIMEOUT",
    "USER_DISCONNECT",
    "PARSE_ERROR",
]


def fmt_dt(dt: Optional[datetime]) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S") if dt else "--"


def fmt_uptime(uptime_ms: Optional[int]) -> str:
    if uptime_ms is None:
        return "--"
    total_sec = max(0, uptime_ms // 1000)
    h = total_sec // 3600
    m = (total_sec % 3600) // 60
    s = total_sec % 60
    return f"{h:02d}:{m:02d}:{s:02d} ({uptime_ms} ms)"


class SecurityMonitorApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("HEPTNOVA SECURITY")
        self.root.geometry("1120x740")
        self.root.minsize(980, 660)

        base_dir = os.path.dirname(os.path.abspath(__file__))
        db_path = os.path.join(base_dir, "data", "security_monitor.db")
        cloud_cfg_path = os.path.join(base_dir, "config", "cloud_config.json")
        self.storage = MonitorStorage(db_path)
        self.cloud_sync = CloudSyncWorker(self.storage, cloud_cfg_path)
        self.last_frame: Optional[TelemetryFrame] = None

        self.rx_queue: "queue.Queue" = queue.Queue()
        self.worker: Optional[object] = None
        self.session_id: Optional[int] = None
        self.is_connected = False
        self.is_simulated = False
        self.user_disconnecting = False
        self.device_online = False
        self.was_timed_out = False
        self.history_mode = False

        self.last_rx_monotonic: Optional[float] = None
        self.last_rx_dt: Optional[datetime] = None
        self.boot_dt: Optional[datetime] = None
        self.boot_estimated = False
        self.last_uptime_ms: Optional[int] = None
        self.offline_dt: Optional[datetime] = None
        self.last_alarm_dt: Optional[datetime] = None

        self.port_map: Dict[str, str] = {}

        self._build_ui()
        self.refresh_ports()
        self._schedule_loops()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self) -> None:
        style = ttk.Style()
        try:
            style.theme_use("vista")
        except tk.TclError:
            pass

        main = ttk.Frame(self.root, padding=10)
        main.pack(fill=tk.BOTH, expand=True)

        # 顶部标题
        header = ttk.Frame(main)
        header.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(
            header,
            text="HEPTNOVA SECURITY  超市安防上位机监控系统（V0.3）",
            font=("Microsoft YaHei UI", 14, "bold"),
        ).pack(side=tk.LEFT)
        self.var_conn_badge = tk.StringVar(value="状态：未连接")
        self.lbl_conn_badge = tk.Label(
            header,
            textvariable=self.var_conn_badge,
            font=("Microsoft YaHei UI", 10, "bold"),
            bg="#E2E8F0",
            fg="#1E293B",
            padx=10,
            pady=3,
        )
        self.lbl_conn_badge.pack(side=tk.RIGHT)

        # 1. 连接管理区
        conn_box = ttk.LabelFrame(main, text="连接管理", padding=8)
        conn_box.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(conn_box, text="串口选择：").grid(row=0, column=0, sticky=tk.W, padx=(0, 4))
        self.var_port = tk.StringVar()
        self.cmb_port = ttk.Combobox(conn_box, textvariable=self.var_port, width=32, state="readonly")
        self.cmb_port.grid(row=0, column=1, sticky=tk.W, padx=(0, 6))

        ttk.Button(conn_box, text="刷新端口", command=self.refresh_ports).grid(row=0, column=2, padx=4)

        self.var_sim = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            conn_box,
            text="模拟数据模式（无需硬件）",
            variable=self.var_sim,
            command=self._on_sim_toggle,
        ).grid(row=0, column=3, padx=8)

        self.btn_connect = ttk.Button(conn_box, text="连接", width=10, command=self.toggle_connection)
        self.btn_connect.grid(row=0, column=4, padx=4)

        self.var_sim_mute = tk.BooleanVar(value=False)
        self.chk_sim_mute = ttk.Checkbutton(
            conn_box,
            text="模拟心跳中断",
            variable=self.var_sim_mute,
            command=self._on_sim_mute_toggle,
            state=tk.DISABLED,
        )
        self.chk_sim_mute.grid(row=0, column=5, padx=6)

        self.var_last_comm = tk.StringVar(value="最后通信时间：--")
        ttk.Label(conn_box, textvariable=self.var_last_comm).grid(row=0, column=6, sticky=tk.E, padx=(12, 0))
        conn_box.columnconfigure(6, weight=1)

        # 1.5 云端同步配置与状态区（V0.5，可独立关闭）
        cloud_box = ttk.LabelFrame(main, text="云端数据同步（V0.5，模拟模式默认不上传）", padding=8)
        cloud_box.pack(fill=tk.X, pady=(0, 8))

        cfg = self.cloud_sync.get_config()
        self.var_cloud_enabled = tk.BooleanVar(value=cfg.enabled)
        self.var_cloud_url = tk.StringVar(value=cfg.server_url)
        self.var_cloud_device = tk.StringVar(value=cfg.device_id)
        self.var_cloud_key = tk.StringVar(value=cfg.api_key)

        ttk.Checkbutton(
            cloud_box, text="启用同步", variable=self.var_cloud_enabled, command=self._save_cloud_config
        ).grid(row=0, column=0, padx=(0, 8), sticky=tk.W)
        ttk.Label(cloud_box, text="服务器：").grid(row=0, column=1, sticky=tk.W)
        ttk.Entry(cloud_box, textvariable=self.var_cloud_url, width=26).grid(row=0, column=2, padx=(0, 8))
        ttk.Label(cloud_box, text="设备编号：").grid(row=0, column=3, sticky=tk.W)
        ttk.Entry(cloud_box, textvariable=self.var_cloud_device, width=18).grid(row=0, column=4, padx=(0, 8))
        ttk.Label(cloud_box, text="API 密钥：").grid(row=0, column=5, sticky=tk.W)
        ttk.Entry(cloud_box, textvariable=self.var_cloud_key, width=18, show="*").grid(row=0, column=6, padx=(0, 8))
        ttk.Button(cloud_box, text="保存配置", command=self._save_cloud_config).grid(row=0, column=7, padx=3)
        ttk.Button(cloud_box, text="导入历史", command=self._import_cloud_history).grid(row=0, column=8, padx=3)

        self.var_cloud_status = tk.StringVar(value="云端状态：云端同步已关闭")
        self.var_cloud_last = tk.StringVar(value="最近同步：--")
        self.var_cloud_pending = tk.StringVar(value="待上传：0")
        self.var_cloud_err = tk.StringVar(value="")

        st_row = ttk.Frame(cloud_box)
        st_row.grid(row=1, column=0, columnspan=9, sticky="ew", pady=(6, 0))
        ttk.Label(st_row, textvariable=self.var_cloud_status).pack(side=tk.LEFT, padx=(0, 14))
        ttk.Label(st_row, textvariable=self.var_cloud_last).pack(side=tk.LEFT, padx=(0, 14))
        ttk.Label(st_row, textvariable=self.var_cloud_pending).pack(side=tk.LEFT, padx=(0, 14))
        tk.Label(st_row, textvariable=self.var_cloud_err, fg="#DC2626").pack(side=tk.LEFT)

        # 中部：左侧实时状态区 + 右侧时间信息区
        mid = ttk.Frame(main)
        mid.pack(fill=tk.X, pady=(0, 8))
        mid.columnconfigure(0, weight=3)
        mid.columnconfigure(1, weight=2)

        # 2. 实时状态区
        stat_box = ttk.LabelFrame(mid, text="实时状态", padding=8)
        stat_box.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

        self.var_system = tk.StringVar(value="--")
        self.var_tag = tk.StringVar(value="--")
        self.var_ir = tk.StringVar(value="--")
        self.var_alarm = tk.StringVar(value="--")
        self.var_servo = tk.StringVar(value="--")
        self.var_count = tk.StringVar(value="0")
        self.var_flow = tk.StringVar(value="0")

        stat_items = [
            ("系统运行状态", self.var_system),
            ("声光报警状态", self.var_alarm),
            ("磁性标签检测", self.var_tag),
            ("红外通行检测", self.var_ir),
            ("舵机目标角度", self.var_servo),
            ("累计报警次数", self.var_count),
            ("累计通行次数", self.var_flow),
        ]
        self.stat_value_labels = {}
        for idx, (label, var) in enumerate(stat_items):
            r, c = divmod(idx, 2)
            cell = ttk.Frame(stat_box, padding=(6, 4))
            cell.grid(row=r, column=c, sticky="ew")
            ttk.Label(cell, text=f"{label}：", width=13).pack(side=tk.LEFT)
            lbl = tk.Label(cell, textvariable=var, font=("Microsoft YaHei UI", 10, "bold"), fg="#0F172A")
            lbl.pack(side=tk.LEFT)
            self.stat_value_labels[label] = lbl
        stat_box.columnconfigure(0, weight=1)
        stat_box.columnconfigure(1, weight=1)

        # 3. 时间信息区
        time_box = ttk.LabelFrame(mid, text="时间信息", padding=8)
        time_box.grid(row=0, column=1, sticky="nsew")

        self.var_pc_time = tk.StringVar(value="--")
        self.var_boot_time = tk.StringVar(value="--")
        self.var_offline_time = tk.StringVar(value="--")
        self.var_uptime = tk.StringVar(value="--")
        self.var_last_alarm = tk.StringVar(value="--")

        time_items = [
            ("当前电脑时间", self.var_pc_time),
            ("设备启动时间", self.var_boot_time),
            ("设备离线时间", self.var_offline_time),
            ("本次运行时长", self.var_uptime),
            ("最近报警时间", self.var_last_alarm),
        ]
        for idx, (label, var) in enumerate(time_items):
            ttk.Label(time_box, text=f"{label}：", width=13).grid(row=idx, column=0, sticky=tk.W, pady=3)
            ttk.Label(time_box, textvariable=var, font=("Consolas", 10)).grid(row=idx, column=1, sticky=tk.W, pady=3)
        time_box.columnconfigure(1, weight=1)

        # 4. 事件日志区
        log_box = ttk.LabelFrame(main, text="事件日志与历史查询", padding=8)
        log_box.pack(fill=tk.BOTH, expand=True)

        toolbar = ttk.Frame(log_box)
        toolbar.pack(fill=tk.X, pady=(0, 6))

        ttk.Label(toolbar, text="事件类型：").pack(side=tk.LEFT)
        self.var_filter_event = tk.StringVar(value="ALL")
        ttk.Combobox(
            toolbar,
            textvariable=self.var_filter_event,
            values=EVENT_FILTER_OPTIONS,
            width=18,
            state="readonly",
        ).pack(side=tk.LEFT, padx=(0, 8))

        ttk.Label(toolbar, text="日期 (YYYY-MM-DD)：").pack(side=tk.LEFT)
        self.var_filter_date = tk.StringVar(value="")
        ttk.Entry(toolbar, textvariable=self.var_filter_date, width=13).pack(side=tk.LEFT, padx=(0, 8))

        ttk.Button(toolbar, text="查询历史", command=self.query_history).pack(side=tk.LEFT, padx=3)
        ttk.Button(toolbar, text="实时模式", command=self.switch_live_mode).pack(side=tk.LEFT, padx=3)
        ttk.Button(toolbar, text="导出 CSV", command=self.export_csv).pack(side=tk.LEFT, padx=3)

        self.var_hide_hb = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            toolbar, text="隐藏 HEARTBEAT 心跳", variable=self.var_hide_hb
        ).pack(side=tk.LEFT, padx=(10, 4))

        self.var_view_mode = tk.StringVar(value="当前视图：实时事件流")
        ttk.Label(toolbar, textvariable=self.var_view_mode).pack(side=tk.RIGHT)

        cols = ("time", "event", "system", "tag", "ir", "alarm", "servo", "count", "flow", "uptime", "note")
        self.tree = ttk.Treeview(log_box, columns=cols, show="headings", height=14)
        headings = {
            "time": ("接收时间", 150),
            "event": ("事件类型", 130),
            "system": ("系统状态", 80),
            "tag": ("标签", 52),
            "ir": ("红外", 52),
            "alarm": ("报警", 52),
            "servo": ("舵机", 58),
            "count": ("报警数", 58),
            "flow": ("通行数", 58),
            "uptime": ("运行时长(ms)", 95),
            "note": ("备注", 240),
        }
        for col, (text, width) in headings.items():
            self.tree.heading(col, text=text)
            self.tree.column(col, width=width, anchor=tk.CENTER if col != "note" else tk.W)

        yscroll = ttk.Scrollbar(log_box, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=yscroll.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        yscroll.pack(side=tk.RIGHT, fill=tk.Y)

    # ---------------- 连接管理 ----------------
    def refresh_ports(self) -> None:
        ports = list_serial_ports()
        self.port_map = {desc: dev for dev, desc in ports}
        descs = [desc for _, desc in ports]
        self.cmb_port["values"] = descs
        if descs and self.var_port.get() not in self.port_map:
            self.var_port.set(descs[0])
        elif not descs:
            self.var_port.set("")

    def _on_sim_toggle(self) -> None:
        if self.is_connected:
            return
        self.cmb_port.configure(state=tk.DISABLED if self.var_sim.get() else "readonly")

    def _on_sim_mute_toggle(self) -> None:
        if isinstance(self.worker, SimulatorThread):
            self.worker.set_muted(self.var_sim_mute.get())

    def _set_badge(self, text: str, bg: str, fg: str = "#FFFFFF") -> None:
        self.var_conn_badge.set(f"状态：{text}")
        self.lbl_conn_badge.configure(bg=bg, fg=fg)

    def toggle_connection(self) -> None:
        if self.is_connected:
            self.disconnect(user_initiated=True)
        else:
            self.connect()

    def connect(self) -> None:
        now = datetime.now()
        self.user_disconnecting = False
        self.was_timed_out = False
        self.device_online = False
        self.boot_dt = None
        self.boot_estimated = False
        self.last_uptime_ms = None
        self.last_rx_monotonic = None
        self.last_rx_dt = None

        if self.var_sim.get():
            self.is_simulated = True
            port_name = "SIMULATOR"
            self.worker = SimulatorThread(self.rx_queue)
            self.var_sim_mute.set(False)
            self.chk_sim_mute.configure(state=tk.NORMAL)
        else:
            self.is_simulated = False
            selected = self.var_port.get()
            if not selected or selected not in self.port_map:
                messagebox.showwarning("未选择串口", "请先插入 USB 转 TTL 并点击「刷新端口」选择有效 COM 口，或勾选「模拟数据模式」。")
                return
            port_name = self.port_map[selected]
            self.worker = SerialReaderThread(port_name, BAUDRATE, self.rx_queue)
            self.chk_sim_mute.configure(state=tk.DISABLED)

        self.session_id = self.storage.create_session(port_name, self.is_simulated, fmt_dt(now))
        self.is_connected = True
        self.btn_connect.configure(text="断开")
        self.cmb_port.configure(state=tk.DISABLED)
        self._set_badge(f"连接中 ({port_name})", "#2563EB")
        self.worker.start()

    def disconnect(self, user_initiated: bool = True) -> None:
        now = datetime.now()
        self.user_disconnecting = user_initiated
        if self.worker is not None:
            self.worker.stop()
            self.worker = None

        if self.session_id is not None:
            reason = "USER_DISCONNECT" if user_initiated else "SERIAL_ERROR"
            self.storage.close_session(self.session_id, fmt_dt(now), reason)
            if user_initiated:
                note = "用户主动断开串口连接"
                self.storage.log_event(self.session_id, fmt_dt(now), "USER_DISCONNECT", note=note)
                self._append_tree_row(fmt_dt(now), "USER_DISCONNECT", "--", "--", "--", "--", "--", "--", "--", "--", note)
                self._submit_cloud_lifecycle_event("USER_DISCONNECT", fmt_dt(now))
            self.session_id = None

        self.is_connected = False
        self.device_online = False
        self.was_timed_out = False
        self.last_rx_monotonic = None
        self.btn_connect.configure(text="连接")
        self.chk_sim_mute.configure(state=tk.DISABLED)
        self.var_sim_mute.set(False)
        self.cmb_port.configure(state=tk.DISABLED if self.var_sim.get() else "readonly")
        if user_initiated:
            self._set_badge("已主动断开", "#64748B")

    # ---------------- 后台队列与定时巡检 ----------------
    def _schedule_loops(self) -> None:
        self._poll_queue()
        self._tick_status()

    def _poll_queue(self) -> None:
        processed = 0
        while processed < 50:
            try:
                msg_type, dt, payload = self.rx_queue.get_nowait()
            except queue.Empty:
                break
            processed += 1
            if msg_type == "OPENED":
                self._set_badge(f"已连接，等待设备数据 ({payload})", "#0284C7")
            elif msg_type == "LINE":
                self._handle_line(dt, payload)
            elif msg_type == "ERROR":
                self._set_badge("串口异常断开", "#DC2626")
                if self.session_id is not None:
                    self.storage.log_event(self.session_id, fmt_dt(dt), "SERIAL_ERROR", note=payload)
                messagebox.showerror("串口错误", f"串口读取异常：{payload}")
                self.disconnect(user_initiated=False)
            elif msg_type == "CLOSED":
                if self.is_connected and not self.user_disconnecting:
                    self.disconnect(user_initiated=False)
        self.root.after(50, self._poll_queue)

    def _tick_status(self) -> None:
        now_dt = datetime.now()
        self.var_pc_time.set(fmt_dt(now_dt))

        # 3000 ms 心跳超时离线检测（明确区分于用户主动断开，不武断认定设备断电）
        if self.is_connected and self.device_online and self.last_rx_monotonic is not None:
            elapsed = time.monotonic() - self.last_rx_monotonic
            if elapsed >= HEARTBEAT_TIMEOUT_SEC:
                self.device_online = False
                self.was_timed_out = True
                inferred_offline = (
                    self.last_rx_dt + timedelta(seconds=HEARTBEAT_TIMEOUT_SEC)
                    if self.last_rx_dt
                    else now_dt
                )
                self.offline_dt = inferred_offline
                self.var_offline_time.set(f"{fmt_dt(inferred_offline)} (超时推断)")
                self._set_badge("设备离线（心跳超时）", "#D97706")
                note = "连续 3000 ms 未收到有效数据，推断通信中断（不直接认定断电）"
                self.storage.log_event(
                    self.session_id,
                    fmt_dt(now_dt),
                    "HEARTBEAT_TIMEOUT",
                    uptime_ms=self.last_uptime_ms,
                    note=note,
                )
                self._append_tree_row(
                    fmt_dt(now_dt),
                    "HEARTBEAT_TIMEOUT",
                    "--", "--", "--", "--", "--", "--", "--",
                    str(self.last_uptime_ms or "--"),
                    note,
                )
                self._submit_cloud_lifecycle_event("HEARTBEAT_TIMEOUT", fmt_dt(now_dt))

        # 刷新云端同步状态栏（非阻塞）
        cs = self.cloud_sync.get_status()
        self.var_cloud_status.set(f"云端状态：{cs.status_text}")
        self.var_cloud_last.set(f"最近同步：{cs.last_sync_at}")
        self.var_cloud_pending.set(f"待上传：{cs.pending_count}")
        self.var_cloud_err.set(f"失败信息：{cs.last_error}" if cs.last_error else "")

        self.root.after(250, self._tick_status)

    def _handle_line(self, recv_dt: datetime, raw_line: str) -> None:
        frame, err = parse_telemetry_line(raw_line)
        ts_str = fmt_dt(recv_dt)

        if err is not None or frame is None:
            if err != "empty":
                self.storage.log_event(
                    self.session_id, ts_str, "PARSE_ERROR", note=err, raw_json=raw_line[:300]
                )
                self._append_tree_row(ts_str, "PARSE_ERROR", "--", "--", "--", "--", "--", "--", "--", "--", err)
            return

        # 有效数据到达：更新在线状态
        self.last_rx_monotonic = time.monotonic()
        self.last_rx_dt = recv_dt
        self.var_last_comm.set(f"最后通信时间：{ts_str}")

        note = ""
        # 判断：设备启动 vs 设备重新连接 vs 中途接入估算启动时间
        if frame.event == "BOOT":
            self.boot_dt = recv_dt
            self.boot_estimated = False
            self.var_boot_time.set(f"{ts_str} (精确)")
            if self.session_id is not None:
                self.storage.update_session_boot_time(self.session_id, ts_str, estimated=False)
            note = "设备重启/上电启动"
        else:
            # 检测超时后恢复通信（重新连接）
            if self.was_timed_out:
                self.was_timed_out = False
                reconn_note = "心跳超时后重新收到有效数据，设备恢复在线"
                self.storage.log_event(
                    self.session_id,
                    ts_str,
                    "RECONNECTED",
                    uptime_ms=frame.uptime_ms,
                    system_state=frame.system,
                    tag=frame.tag,
                    ir=frame.ir,
                    alarm=frame.alarm,
                    count=frame.count,
                    flow=frame.flow,
                    servo_angle=frame.servo,
                    note=reconn_note,
                    raw_json=frame.raw_json,
                )
                self._append_tree_row(
                    ts_str, "RECONNECTED", frame.system,
                    "有" if frame.tag else "无",
                    "有" if frame.ir else "无",
                    "开" if frame.alarm else "关",
                    f"{frame.servo}°", str(frame.count), str(frame.flow),
                    str(frame.uptime_ms), reconn_note,
                )
            # 若连接时设备已处于运行状态（未收到 BOOT），按 uptime_ms 估算启动时间并明确标注
            if self.boot_dt is None:
                self.boot_dt = recv_dt - timedelta(milliseconds=frame.uptime_ms)
                self.boot_estimated = True
                self.var_boot_time.set(f"{fmt_dt(self.boot_dt)} (估算)")
                if self.session_id is not None:
                    self.storage.update_session_boot_time(self.session_id, fmt_dt(self.boot_dt), estimated=True)

        self.device_online = True
        self.last_uptime_ms = frame.uptime_ms
        self.last_frame = frame
        self._set_badge("设备在线（模拟）" if self.is_simulated else "设备在线", "#16A34A")

        if frame.event == "ALARM_START":
            self.last_alarm_dt = recv_dt
            self.var_last_alarm.set(ts_str)
            note = "触发声光报警，舵机关闸"
        elif frame.event == "ALARM_END":
            note = "报警解除"
        elif frame.event == "STATE_CHANGE" and frame.system == "PASS":
            note = "允许通行，舵机开闸"

        self._update_status_cards(frame)
        self.storage.log_event(
            session_id=self.session_id,
            received_at=ts_str,
            event_type=frame.event,
            uptime_ms=frame.uptime_ms,
            system_state=frame.system,
            tag=frame.tag,
            ir=frame.ir,
            alarm=frame.alarm,
            count=frame.count,
            flow=frame.flow,
            servo_angle=frame.servo,
            note=note,
            raw_json=frame.raw_json,
        )
        self._append_tree_row(
            ts_str,
            frame.event,
            frame.system,
            "有" if frame.tag else "无",
            "有" if frame.ir else "无",
            "开" if frame.alarm else "关",
            f"{frame.servo}°",
            str(frame.count),
            str(frame.flow),
            str(frame.uptime_ms),
            note,
        )
        # 转发真实设备事件至云端异步同步模块（模拟模式由 cloud_sync 拒绝上传）
        self.cloud_sync.submit_event(
            event=frame.event,
            event_time=ts_str,
            uptime_ms=frame.uptime_ms,
            system=frame.system,
            tag=frame.tag,
            ir=frame.ir,
            alarm=frame.alarm,
            count=frame.count,
            flow=frame.flow,
            servo=frame.servo,
            is_simulated=self.is_simulated,
            source="simulator" if self.is_simulated else "hardware",
        )

    def _update_status_cards(self, frame: TelemetryFrame) -> None:
        self.var_system.set(frame.system)
        self.var_tag.set("已检出标签" if frame.tag else "未检出")
        self.var_ir.set("检测到物体" if frame.ir else "无物体")
        self.var_alarm.set("报警中" if frame.alarm else "关闭")
        gate_hint = "开闸" if frame.servo < 60 else "关闸"
        self.var_servo.set(f"{frame.servo}° ({gate_hint})")
        self.var_count.set(str(frame.count))
        self.var_flow.set(str(frame.flow))
        self.var_uptime.set(fmt_uptime(frame.uptime_ms))

        sys_color = "#DC2626" if frame.system == "WARNING" else ("#0284C7" if frame.system == "PASS" else "#16A34A")
        self.stat_value_labels["系统运行状态"].configure(fg=sys_color)
        self.stat_value_labels["声光报警状态"].configure(fg="#DC2626" if frame.alarm else "#0F172A")

    def _append_tree_row(self, *values) -> None:
        if self.history_mode:
            return
        ev_filter = self.var_filter_event.get()
        if ev_filter == "ALL" and self.var_hide_hb.get() and values[1] == "HEARTBEAT":
            return
        if ev_filter != "ALL" and values[1] != ev_filter:
            return
        self.tree.insert("", 0, values=values)
        children = self.tree.get_children()
        if len(children) > MAX_LIVE_ROWS:
            self.tree.delete(children[-1])

    # ---------------- 历史查询与导出 ----------------
    def query_history(self) -> None:
        ev = self.var_filter_event.get()
        date_str = self.var_filter_date.get().strip()
        rows = self.storage.query_events(
            event_type=ev,
            date_prefix=date_str,
            limit=500,
            exclude_heartbeat=self.var_hide_hb.get(),
        )
        self.history_mode = True
        self.var_view_mode.set(f"当前视图：历史查询（共 {len(rows)} 条）")
        for item in self.tree.get_children():
            self.tree.delete(item)
        for r in rows:
            self.tree.insert(
                "",
                tk.END,
                values=(
                    r["received_at"],
                    r["event_type"],
                    r["system_state"] or "--",
                    "--" if r["tag"] is None else ("有" if r["tag"] else "无"),
                    "--" if r["ir"] is None else ("有" if r["ir"] else "无"),
                    "--" if r["alarm"] is None else ("开" if r["alarm"] else "关"),
                    "--" if r["servo_angle"] is None else f"{r['servo_angle']}°",
                    "--" if r["count"] is None else str(r["count"]),
                    "--" if r["flow"] is None else str(r["flow"]),
                    "--" if r["uptime_ms"] is None else str(r["uptime_ms"]),
                    r["note"] or "",
                ),
            )

    def switch_live_mode(self) -> None:
        self.history_mode = False
        self.var_filter_event.set("ALL")
        self.var_filter_date.set("")
        self.var_view_mode.set("当前视图：实时事件流")
        for item in self.tree.get_children():
            self.tree.delete(item)

    def export_csv(self) -> None:
        ev = self.var_filter_event.get()
        date_str = self.var_filter_date.get().strip()
        default_name = f"heptnova_events_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        path = filedialog.asksaveasfilename(
            title="导出事件日志为 CSV",
            defaultextension=".csv",
            initialfile=default_name,
            filetypes=[("CSV 文件", "*.csv")],
        )
        if not path:
            return
        count = self.storage.export_csv(path, event_type=ev, date_prefix=date_str)
        messagebox.showinfo("导出完成", f"已导出 {count} 条记录至：\n{path}")

    # ---------------- 云端同步操作 ----------------
    def _save_cloud_config(self) -> None:
        cfg = CloudConfig(
            enabled=self.var_cloud_enabled.get(),
            server_url=self.var_cloud_url.get().strip(),
            device_id=self.var_cloud_device.get().strip(),
            api_key=self.var_cloud_key.get().strip(),
            heartbeat_interval_sec=self.cloud_sync.get_config().heartbeat_interval_sec,
        )
        self.cloud_sync.update_config(cfg, persist=True)

    def _import_cloud_history(self) -> None:
        if not messagebox.askyesno(
            "确认手动导入历史",
            "将把本地数据库中真实硬件产生的历史关键事件（自动排除模拟数据与心跳）加入云端待上传队列，是否继续？",
        ):
            return
        imported = self.cloud_sync.import_historical_events(limit=500)
        messagebox.showinfo("导入完成", f"已将 {imported} 条本地历史记录加入待上传队列（服务端自动按 event_id 去重）。")

    def _submit_cloud_lifecycle_event(self, event_name: str, ts_str: str) -> None:
        f = self.last_frame
        self.cloud_sync.submit_event(
            event=event_name,
            event_time=ts_str,
            uptime_ms=f.uptime_ms if f else (self.last_uptime_ms or 0),
            system=f.system if f else "NORMAL",
            tag=f.tag if f else False,
            ir=f.ir if f else False,
            alarm=f.alarm if f else False,
            count=f.count if f else 0,
            flow=f.flow if f else 0,
            servo=f.servo if f else 90,
            is_simulated=self.is_simulated,
            source="simulator" if self.is_simulated else "hardware",
        )

    def _on_close(self) -> None:
        if self.is_connected:
            self.disconnect(user_initiated=True)
        self.cloud_sync.stop()
        self.storage.close()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    SecurityMonitorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
