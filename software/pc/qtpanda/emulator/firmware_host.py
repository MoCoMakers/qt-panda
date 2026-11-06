"""Firmware-in-the-loop emulator: the REAL FW 5.7 C++ (setup/loop/ISR, command parser, scan,
ramp, frames, CRC, CFG reports) running on this PC behind a pyserial-like port.

software/firmware/host/ compiles the firmware sources unchanged with stand-ins for what lies
below the Arduino API (simulated clock with the IntervalTimer ISR on schedule, serial, DAC/ADC
registers with a tip/sample current model, stepper).  This class starts that program
(build/fwhost.exe) and relays bytes, so the GUI (device "EMUFW"), the copilot and the tests talk
to the firmware's own code instead of a Python re-implementation (emulator/firmware_emulator.py
and fw_ref.py stay as the independent references it is checked against).

What it cannot show: real ISR timing (the ISR takes no simulated time), races, USB batching
and analog behaviour; those stay bench checks.

The exe is (re)built when missing or older than its sources, if QTPANDA_HOST_CXX names a
MinGW-w64 g++ (software/firmware/host/build_host.py).
"""
import os
import struct
import subprocess
import sys
import threading
import time

HOST_DIR = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                        "..", "..", "..", "firmware", "host"))


def _builder():
    if HOST_DIR not in sys.path:
        sys.path.insert(0, HOST_DIR)
    import build_host
    return build_host


def exe_path(build=True):
    """The firmware host exe, built first when stale and a compiler is configured; None if it
    does not exist and cannot be built."""
    b = _builder()
    if build and b.sources_changed():
        if not os.environ.get("QTPANDA_HOST_CXX"):
            return None                       # stale: never run old firmware as if it were current
        b.build(quiet=True)
    return b.EXE if os.path.exists(b.EXE) else None


class FirmwareHostSerial:
    """pyserial-compatible port onto the running firmware host process."""

    def __init__(self, timeout=1.0, speed=1.0, seed=None):
        exe = exe_path()
        if exe is None:
            raise RuntimeError("firmware host not built: set QTPANDA_HOST_CXX (MinGW-w64 g++) "
                               "or run software/firmware/host/build_host.py")
        self.timeout = timeout
        self.is_open = True
        self.port = "EMUFW"
        seed = seed if seed is not None else (int(time.time() * 1000) & 0xFFFFFFFF)
        self._p = subprocess.Popen([exe, "--speed", str(speed), "--seed", str(seed)],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, bufsize=0)
        self._out = bytearray()
        self._replies = []
        self._lock = threading.Lock()
        self._data_ready = threading.Condition(self._lock)
        self._cancelled = False
        self._wlock = threading.Lock()
        self._ready = threading.Event()
        self._t = threading.Thread(target=self._pump, name="FwHostRead", daemon=True)
        self._t.start()
        if not self._ready.wait(10):
            self.close()
            raise RuntimeError("firmware host did not start")

    # ---- process I/O --------------------------------------------------------------------------
    def _pump(self):
        rd = self._p.stdout
        try:
            while True:
                h = rd.read(5)
                if len(h) < 5:
                    break
                n = struct.unpack("<I", h[1:5])[0]
                data = b""
                while len(data) < n:
                    chunk = rd.read(n - len(data))
                    if not chunk:
                        break
                    data += chunk
                with self._data_ready:
                    if h[:1] == b"S":
                        self._out += data
                    elif data == b"ready":
                        self._ready.set()
                    else:
                        self._replies.append(data.decode("ascii", "replace"))
                    self._data_ready.notify_all()
        finally:
            with self._data_ready:
                self.is_open = False
                self._data_ready.notify_all()

    def _send(self, kind, payload):
        with self._wlock:
            self._p.stdin.write(kind + struct.pack("<I", len(payload)) + payload)
            self._p.stdin.flush()

    def control(self, cmd, timeout=5.0):
        """Host-side query ('state' -> dict of the DAC/ADC model and the max ISR X/Y step;
        'reset_steps')."""
        with self._data_ready:
            self._replies.clear()
        self._send(b"C", cmd.encode())
        deadline = time.monotonic() + timeout
        with self._data_ready:
            while not self._replies:
                rem = deadline - time.monotonic()
                if rem <= 0 or not self.is_open:
                    raise TimeoutError(f"firmware host: no reply to {cmd!r}")
                self._data_ready.wait(rem)
            reply = self._replies.pop(0)
        if cmd == "state":
            return {k: int(v) for k, v in (t.split("=") for t in reply.split())}
        return reply

    # ---- pyserial surface (as emulator.firmware_emulator.EmulatedSerial) ------------------------
    def write(self, data):
        data = bytes(data)
        self._send(b"S", data)
        return len(data)

    def read(self, n=1):
        deadline = time.monotonic() + (self.timeout or 0)
        with self._data_ready:
            while not self._out and not self._cancelled and self.is_open:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return b""
                self._data_ready.wait(remaining)
            if self._cancelled:
                self._cancelled = False
                return b""
            chunk = bytes(self._out[:n])
            del self._out[:n]
            return chunk

    def readline(self):
        deadline = time.monotonic() + (self.timeout or 0)
        line = bytearray()
        while True:
            with self._data_ready:
                idx = self._out.find(b"\n")
                if idx != -1:
                    line += self._out[: idx + 1]
                    del self._out[: idx + 1]
                    return bytes(line)
                if self._out:
                    line += self._out
                    self._out.clear()
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not self.is_open:
                    return bytes(line)
                self._data_ready.wait(remaining)

    @property
    def in_waiting(self):
        with self._lock:
            return len(self._out)

    def inWaiting(self):
        return self.in_waiting

    def cancel_read(self):
        with self._data_ready:
            self._cancelled = True
            self._data_ready.notify_all()

    def reset_input_buffer(self):
        with self._lock:
            self._out.clear()

    def close(self):
        if self._p.poll() is None:
            try:
                self._p.stdin.close()
            except OSError:
                pass
            try:
                self._p.wait(5)
            except subprocess.TimeoutExpired:
                self._p.kill()
        with self._data_ready:
            self.is_open = False
            self._data_ready.notify_all()
