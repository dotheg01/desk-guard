"""Nano 33 BLE IMU 수신 (Lab.4 Part C 구조, arduino/desk_imu_ble/desk_imu_ble.ino와 짝).

보드는 측정만 하고 20 byte 패킷(<H9h: seq + 9축)을 Notify로 보낸다.
판단(건드림·충격)은 Jetson의 ImuMonitor가 한다. 연결이 끊기면 다시 찾아 연결한다.
"""
import asyncio
import math
import random
import struct
import threading
import time

UUID_SERVICE = "15a00000-b1e5-4c0d-8f3a-2026ab1e0000"   # Lab.4 UUID를 그대로 쓴다
UUID_IMU = "15a00002-b1e5-4c0d-8f3a-2026ab1e0000"
UUID_PERIOD = "15a00003-b1e5-4c0d-8f3a-2026ab1e0000"
IMU_FORMAT = "<H9h"


def decode_imu(data):
    """20 byte → (seq, (ax, ay, az) g). Lab.4 ble_common.decode_imu와 같은 배율."""
    seq, *v = struct.unpack(IMU_FORMAT, bytes(data))
    return seq, tuple(x / 1000 for x in v[0:3])


class BleImu:
    async def _find(self):
        """광고 이름(local name)으로 찾는다. 한 번 연결한 뒤에는 BlueZ가 장치 이름을 GAP 이름 'Arduino'로
        기억해서 find_device_by_name이 실패하므로, 광고 데이터의 local_name도 같이 본다.
        name에 MAC 주소(AA:BB:...)를 주면 주소로 찾는다."""
        from bleak import BleakScanner
        if self.name.count(":") == 5:
            return await BleakScanner.find_device_by_address(self.name, timeout=10)
        return await BleakScanner.find_device_by_filter(
            lambda d, adv: self.name in ((adv.local_name or ""), (d.name or "")), timeout=10)

    def __init__(self, monitor, name, period_ms=50):
        self.monitor = monitor
        self.name = name
        self.period_ms = period_ms
        self.lost = 0
        self.received = 0
        self._last_seq = None
        self._stop = threading.Event()
        self.thread = threading.Thread(target=lambda: asyncio.run(self._run()), daemon=True)

    def start(self):
        self.thread.start()

    def _on_notify(self, _sender, data):
        seq, (ax, ay, az) = decode_imu(data)
        if self._last_seq is not None:
            self.lost += (seq - self._last_seq - 1) % 65536
        self._last_seq = seq
        self.received += 1
        self.monitor.feed(ax, ay, az)

    async def _run(self):
        from bleak import BleakClient, BleakScanner
        while not self._stop.is_set():
            try:
                device = await self._find()
                if device is None:
                    print(f"[ble] {self.name}을 찾지 못함, 다시 시도")
                    self._release_stale()
                    continue
                self.address = device.address
                async with BleakClient(device) as client:
                    await client.write_gatt_char(UUID_PERIOD, struct.pack("<H", self.period_ms), response=True)
                    await client.start_notify(UUID_IMU, self._on_notify)
                    print(f"[ble] 연결됨: {self.name} ({self.period_ms} ms)")
                    while client.is_connected and not self._stop.is_set():
                        await asyncio.sleep(0.5)
                print("[ble] 연결 끊김, 다시 연결")
            except Exception as e:  # BLE 오류로 에이전트 전체가 멈추지 않게 한다
                print(f"[ble] 오류: {e}")
                await asyncio.sleep(2)

    def _release_stale(self):
        """이전 실행이 Ctrl+C로 끝나 BlueZ에 연결이 남으면 보드가 광고를 멈춰 못 찾는다 → 끊어 준다."""
        import subprocess
        addr = getattr(self, "address", None) or (self.name if self.name.count(":") == 5 else None)
        if addr is None:
            try:  # 이름으로 BlueZ가 아는 장치 주소를 찾는다 (GAP 이름이 Arduino로 남은 경우 포함)
                out = subprocess.run(["bluetoothctl", "devices"], capture_output=True, text=True, timeout=5).stdout
                cands = [l.split()[1] for l in out.splitlines() if l.startswith("Device") and (self.name in l or l.endswith(" Arduino"))]
                addr = cands[0] if len(cands) == 1 else None
            except (OSError, subprocess.SubprocessError, IndexError):
                addr = None
        if addr:
            subprocess.run(["bluetoothctl", "disconnect", addr], capture_output=True, timeout=10)

    def stop(self, timeout=5):
        """연결을 정상적으로 끊고 끝낸다 (안 끊으면 다음 실행에서 보드를 못 찾음)."""
        self._stop.set()
        if self.thread.is_alive():
            self.thread.join(timeout)


class FakeImu:
    """가짜 IMU: 정지 상태 패킷을 20 Hz로 흘리고, bump()로 흔들림을 넣는다."""

    def __init__(self, monitor, hz=20):
        self.monitor = monitor
        self.dt = 1 / hz
        self._bumps = []
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()

    def bump(self, peak_g=0.2):
        """책상을 건드린 것처럼 짧은 가속도 변화를 넣는다."""
        self._bumps.extend([1.0 + peak_g * s for s in (0.5, 1.0, 0.6, 0.2, 0.0, 0.0)])

    def _run(self):
        while not self._stop.is_set():
            az = self._bumps.pop(0) if self._bumps else 1.0 + random.gauss(0, 0.004)
            self.monitor.feed(0.0, 0.0, az)
            time.sleep(self.dt)

    def stop(self):
        self._stop.set()


def magnitude(ax, ay, az):
    return math.sqrt(ax * ax + ay * ay + az * az)
