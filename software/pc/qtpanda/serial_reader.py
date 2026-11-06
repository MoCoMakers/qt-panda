import struct
from dataclasses import dataclass
from typing import Optional

import numpy as np
from PySide6.QtCore import QThread, Signal

import frame_crc


@dataclass
class LineRecord:
    """One scan line as received.  fmt 1 ('L'): line, z, err only.  fmt 2 ('V', FW 5.7 LFMT 2):
    also the firmware tick of the first sample, boot ID, sequence, frame, path, flags, the
    per-bin signed-current sums and tick classes, and the torn status (pipeline v2, D43)."""
    line: int
    z: np.ndarray
    err: np.ndarray
    fmt: int = 1
    tick: Optional[int] = None
    boot: Optional[int] = None
    seq: Optional[int] = None
    frame: Optional[int] = None
    path_id: Optional[int] = None
    flags: Optional[int] = None
    sum_adc: Optional[np.ndarray] = None
    sum_log: Optional[np.ndarray] = None
    n_valid: Optional[np.ndarray] = None
    n_clip: Optional[np.ndarray] = None
    n_lost: Optional[np.ndarray] = None
    torn: Optional[bool] = None
    crc_ok: Optional[bool] = None                  # 'V' CRC-16 verified (D51)


V_HEAD = struct.Struct('>HHIHHHBB')       # line, bins, tick, boot, seq, frame, path_id, flags
# 'V' header flags (FW 5.7)
FLAG_TRANSPOSED = 0x01                    # cross-hatch odd frame
FLAG_LINE_REPEAT = 0x02                   # sums cover the final pass of LRPT > 1
FLAG_ROTATED = 0x04                       # SROT rotation active
FLAG_OFFSET_SLEW = 0x08                   # XOFS/YOFS slewed during this line (F5): the scan
                                          # centre moved while the line was recorded


def decode_v_frame(head: bytes, payload: bytes, status: int, crc_ok=None) -> LineRecord:
    """Decode a 'V' frame from its 16 header bytes (after the magic), its 22*N payload bytes
    and the status byte.  Pure — unit-testable."""
    line, n, tick, boot, seq, frame, path_id, flags = V_HEAD.unpack(head)
    o = 0

    def take(dt, size):
        nonlocal o
        a = np.frombuffer(payload[o:o + size * n], dtype=dt)
        o += size * n
        return a

    z = take('>i4', 4).astype(np.int32)
    err = take('>i4', 4).astype(np.int32)
    sum_adc = take('>i4', 4).astype(np.int32)
    sum_log = take('>i4', 4).astype(np.int32)
    n_valid = take('>u2', 2).astype(np.uint16)
    n_clip = take('>u2', 2).astype(np.uint16)
    n_lost = take('>u2', 2).astype(np.uint16)
    return LineRecord(line, z, err, 2, tick, boot, seq, frame, path_id, flags,
                      sum_adc, sum_log, n_valid, n_clip, n_lost, bool(status & 1), crc_ok)


# Raw ISR-tap sample layout inside an 'R' frame: interleaved, big-endian.
RAW_DTYPE = np.dtype([('adc', '>i2'), ('z', '>i4'), ('err', '>i4')])


def decode_raw_header(hdr: bytes):
    """Decode the 12 header bytes after an 'R' magic:
    (seq, count, t0_millis, dropped_samples).  Pure — unit-testable."""
    return struct.unpack('>HHII', hdr)


def decode_status_frame(payload: bytes):
    """Decode the 15 payload bytes of an 'S' status frame (magic and 0x0A
    terminator already stripped).  Returns
    (time_millis, adc, dac_z, bias, steps, flags).  Pure — unit-testable."""
    time_millis, adc, dac_z, bias, steps, flags = struct.unpack(
        '>IhHHiB', payload)
    return time_millis, adc, dac_z, bias, steps, flags


class SerialReaderThread(QThread):
    """
    Reads the hybrid binary/ASCII byte stream from the STM firmware.

    Supported frame types:
      0x4C ('L') — continuous-scan line frame (binary)
      0x4D ('M') — lock-in dI/dV point (binary)
      0x53 ('S') — push-mode status frame (binary, STRM command)
      0x56 ('V') — FW 5.7 line frame v2 (LFMT 2): emitted as lineRecord AND
                   as lineFrame(line, z, err), so v1 consumers are unchanged
      other      — ASCII line, emitted as-is via asciiLine
    """

    lineFrame   = Signal(int, object, object)  # (line_number, z_arr, err_arr)
    lineRecord  = Signal(object)               # LineRecord for every 'L' and 'V' frame
    lockInPoint = Signal(int, int, int, int)   # (point_idx, bias_lsb, in_phase, quad)
    statusFrame = Signal(int, int, int, int, int, int)
    # (time_millis, adc, dac_z, bias, steps, flags)
    rawBlock    = Signal(int, int, int, object)
    # (seq, t0_millis, dropped_samples, structured array of RAW_DTYPE)
    asciiLine   = Signal(str)

    def __init__(self, serial_port, parent=None):
        super().__init__(parent)
        self._serial = serial_port
        self._stop   = False

    def stop(self):
        self._stop = True
        try:
            self._serial.cancel_read()
        except Exception:
            pass

    @property
    def bytes_pending(self) -> int:
        try:
            return self._serial.in_waiting
        except Exception:
            return 0

    def _read_exact(self, n: int) -> bytes:
        buf = b''
        while len(buf) < n and not self._stop:
            try:
                chunk = self._serial.read(n - len(buf))
            except Exception:
                return buf
            if chunk:
                buf += chunk
        return buf

    def run(self):
        self._stop = False
        while not self._stop:
            try:
                byte = self._serial.read(1)
            except Exception:
                break
            if not byte:
                continue

            magic = byte[0]

            # ----------------------------------------------------------------
            # Binary 'L' frame — continuous scan line
            # ----------------------------------------------------------------
            if magic == 0x4C:
                hdr = self._read_exact(4)
                if len(hdr) < 4:
                    break
                line_number     = struct.unpack('>H', hdr[0:2])[0]
                pixels_per_line = struct.unpack('>H', hdr[2:4])[0]
                # Desync guard: firmware caps pixels/line at 512; a larger
                # value means we're parsing mid-stream garbage (two readers
                # raced the port on 2026-07-14 and runaway allocations from
                # bogus headers froze the GUI at 19 GB).  Skip the byte and
                # let the parser re-find a real frame boundary.
                if pixels_per_line == 0 or pixels_per_line > 2048:
                    continue
                payload = self._read_exact(8 * pixels_per_line)
                if len(payload) < 8 * pixels_per_line:
                    break
                self._read_exact(1)  # 0x0A terminator
                split = 4 * pixels_per_line
                z_arr   = np.frombuffer(payload[:split],  dtype='>i4').astype(np.int32)
                err_arr = np.frombuffer(payload[split:],  dtype='>i4').astype(np.int32)
                # record first: the logger listens on lineRecord, and a frame is
                # on disk before the raster (lineFrame) draws it
                self.lineRecord.emit(LineRecord(line_number, z_arr, err_arr))
                self.lineFrame.emit(line_number, z_arr, err_arr)

            # ----------------------------------------------------------------
            # Binary 'V' frame — FW 5.7 line frame v2 (LFMT 2)
            # ----------------------------------------------------------------
            elif magic == 0x56:
                head = self._read_exact(16)
                if len(head) < 16:
                    break
                bins = struct.unpack('>H', head[2:4])[0]
                if bins == 0 or bins > 2048:        # same desync guard as 'L'
                    continue
                payload = self._read_exact(22 * bins)
                tail = self._read_exact(4)          # status, CRC-16 (BE), 0x0A
                if len(payload) < 22 * bins or len(tail) < 4:
                    break
                crc = frame_crc.crc16(payload, frame_crc.crc16(b"V" + head))
                crc_ok = frame_crc.crc16(tail[:1], crc) == ((tail[1] << 8) | tail[2])
                rec = decode_v_frame(head, payload, tail[0], crc_ok)
                self.lineRecord.emit(rec)               # recorded either way (flagged)
                if crc_ok:                              # never drawn when damaged in transit
                    self.lineFrame.emit(rec.line, rec.z, rec.err)

            # ----------------------------------------------------------------
            # Binary 'M' frame — lock-in dI/dV point
            # ----------------------------------------------------------------
            elif magic == 0x4D:
                payload = self._read_exact(14)  # idx(2)+bias(4)+in(4)+quad(4)
                if len(payload) < 14:
                    break
                self._read_exact(1)  # terminator
                idx      = struct.unpack('>H', payload[0:2])[0]
                bias_lsb = struct.unpack('>i', payload[2:6])[0]
                in_phase = struct.unpack('>i', payload[6:10])[0]
                quad     = struct.unpack('>i', payload[10:14])[0]
                self.lockInPoint.emit(idx, bias_lsb, in_phase, quad)

            # ----------------------------------------------------------------
            # Binary 'R' frame — raw ISR-tap block (RAWD)
            # ----------------------------------------------------------------
            elif magic == 0x52:
                hdr = self._read_exact(12)
                if len(hdr) < 12:
                    break
                seq, count, t0, dropped = decode_raw_header(hdr)
                # Desync guard: firmware raw blocks are exactly 512 samples.
                if count == 0 or count > 512:
                    continue
                payload = self._read_exact(10 * count)
                if len(payload) < 10 * count:
                    break
                self._read_exact(1)  # 0x0A terminator
                samples = np.frombuffer(payload, dtype=RAW_DTYPE)
                self.rawBlock.emit(seq, t0, dropped, samples)

            # ----------------------------------------------------------------
            # Binary 'S' frame — push-mode status (STRM)
            # ----------------------------------------------------------------
            elif magic == 0x53:
                payload = self._read_exact(15)  # tm(4)+adc(2)+z(2)+bias(2)+steps(4)+flags(1)
                if len(payload) < 15:
                    break
                self._read_exact(1)  # 0x0A terminator
                self.statusFrame.emit(*decode_status_frame(payload))

            # ----------------------------------------------------------------
            # ASCII line — accumulate until \n, emit stripped
            # ----------------------------------------------------------------
            else:
                line_bytes = bytearray([magic])
                while not self._stop:
                    try:
                        b = self._serial.read(1)
                    except Exception:
                        break
                    if not b:
                        continue
                    if b[0] == 0x0A:
                        break
                    line_bytes += b
                try:
                    line = line_bytes.decode('ascii', errors='replace').rstrip('\r')
                    if line:
                        self.asciiLine.emit(line)
                except Exception:
                    pass
