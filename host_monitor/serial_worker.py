"""非阻塞串口接收线程与 V0.2 协议模拟数据线程。"""

from datetime import datetime
import json
import queue
import threading
import time
from typing import List, Optional, Tuple

import serial
import serial.tools.list_ports


def list_serial_ports() -> List[Tuple[str, str]]:
    """返回 [(device, description), ...] 列表。"""
    ports = serial.tools.list_ports.comports()
    return [(p.device, f"{p.device} - {p.description}") for p in ports]


class SerialReaderThread(threading.Thread):
    """独立线程按行读取串口，处理粘包、断包与非 UTF-8 噪声。"""

    def __init__(self, port: str, baudrate: int, out_queue: "queue.Queue"):
        super().__init__(daemon=True)
        self.port = port
        self.baudrate = baudrate
        self.out_queue = out_queue
        self._stop_event = threading.Event()
        self._ser: Optional[serial.Serial] = None

    def stop(self) -> None:
        self._stop_event.set()
        if self._ser and self._ser.is_open:
            try:
                self._ser.close()
            except serial.SerialException:
                pass

    def run(self) -> None:
        buf = bytearray()
        try:
            self._ser = serial.Serial(
                port=self.port,
                baudrate=self.baudrate,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=0.2,
            )
            self.out_queue.put(("OPENED", datetime.now(), self.port))

            while not self._stop_event.is_set():
                chunk = self._ser.read(256)
                if not chunk:
                    continue
                buf.extend(chunk)
                # 防止无换行噪声无限增长
                if len(buf) > 4096:
                    buf.clear()
                    continue
                while b"\n" in buf:
                    idx = buf.index(b"\n")
                    raw_bytes = bytes(buf[:idx])
                    del buf[: idx + 1]
                    line = raw_bytes.decode("utf-8", errors="replace").strip("\r")
                    if line:
                        self.out_queue.put(("LINE", datetime.now(), line))
        except serial.SerialException as exc:
            if not self._stop_event.is_set():
                self.out_queue.put(("ERROR", datetime.now(), str(exc)))
        finally:
            if self._ser and self._ser.is_open:
                try:
                    self._ser.close()
                except serial.SerialException:
                    pass
            self.out_queue.put(("CLOSED", datetime.now(), self.port))


class SimulatorThread(threading.Thread):
    """无需 STM32 硬件时的 V0.2 协议模拟器，支持模拟正常通行、报警及心跳中断。"""

    def __init__(self, out_queue: "queue.Queue"):
        super().__init__(daemon=True)
        self.out_queue = out_queue
        self._stop_event = threading.Event()
        self._mute_event = threading.Event()

    def stop(self) -> None:
        self._stop_event.set()

    def set_muted(self, muted: bool) -> None:
        if muted:
            self._mute_event.set()
        else:
            self._mute_event.clear()

    def _emit(self, payload: dict) -> None:
        if self._mute_event.is_set():
            return
        self.out_queue.put(("LINE", datetime.now(), json.dumps(payload, separators=(",", ":"))))

    def run(self) -> None:
        self.out_queue.put(("OPENED", datetime.now(), "SIMULATOR"))
        start = time.monotonic()
        state = {
            "system": "NORMAL",
            "tag": False,
            "ir": False,
            "alarm": False,
            "count": 0,
            "flow": 0,
            "servo": 30,
        }

        def make_msg(event: str) -> dict:
            return {
                "event": event,
                "uptime_ms": int((time.monotonic() - start) * 1000),
                **state,
            }

        self._emit(make_msg("BOOT"))
        tick = 0
        while not self._stop_event.wait(1.0):
            tick += 1
            step = tick % 14
            if step == 3:
                state.update(system="PASS", ir=True, tag=False, alarm=False, servo=90)
                state["flow"] += 1
                self._emit(make_msg("STATE_CHANGE"))
            elif step == 5:
                state.update(system="NORMAL", ir=False)
                self._emit(make_msg("STATE_CHANGE"))
            elif step == 6:
                state.update(servo=30)
                self._emit(make_msg("STATE_CHANGE"))
            elif step == 9:
                state.update(system="WARNING", ir=True, tag=True, alarm=True, servo=30)
                state["count"] += 1
                self._emit(make_msg("ALARM_START"))
            elif step == 11:
                state.update(system="NORMAL", ir=False, tag=False, alarm=False, servo=30)
                self._emit(make_msg("ALARM_END"))
            self._emit(make_msg("HEARTBEAT"))

        self.out_queue.put(("CLOSED", datetime.now(), "SIMULATOR"))
