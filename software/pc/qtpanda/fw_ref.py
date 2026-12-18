"""fw_ref — line-for-line Python port of the FW 5.7 / 5.8 scan ISR integration (audit F2).

What it ports from stm_firmware.hpp (FW 5.8 by default; fw="5.7" for the older build), statement
by statement:
  * start_continuous_scan(): resetScanCounters, preparePath, the A6 ramp from the present DAC
    position to scanStartPos() at rampSpeed(), scanning starting on the tick the ramp arrives;
  * controlTick() step 1: the raster's rational stepping (FW 5.6 code) with the transform for
    rotation / cross-hatch, or a non-raster path (sp_path + sp_transform, pathTick, frame end);
    tickCount first, rampStep before step 1;
  * step 6: sample / pixel / pass counters, lineTick0, the line header snapshot (stamp, seq,
    frame of the tick, flags), the R19 resync deferred to the line boundary (A3);
  * stop_continuous_scan(): HALT stops X/Y where they are, start ramp included (D62);
  * updateStepSizes() + preparePath() on a geometry command while scanning (update_geometry):
    new steps, remainders reset, counters kept; a running non-raster path keeps going on the same
    geometry and stops in place on a changed one (audit A3);
  * the line header flags (0x01 transposed frame, 0x02 line repeat, 0x04 rotated, 0x08 offset
    slewed during the line; FW 5.8: 0x08 also for an immediate offset jump while scanning
    (RAMP 0), 0x10 an X or Y DAC output clamped on a scan tick of the line);
  * setOffset() (XOFS/YOFS) and controlTick() step 0, the offset slew (F5): while scanning the
    applied offset moves toward the commanded one by at most slewV = rampSpeed() per axis per
    tick; during the start ramp the ramp target moves with it; idle or RAMP 0 applies it at once.
The transform order (cross-hatch transpose before or after the rotation) is the block's sequence
version (scan_paths.swap_first: 2 = FW 5.8), the same rule scan_paths.ticks() follows.
The DAC clamp (flag 0x10) is judged on x_pos >> 4 like the DAC readback below: the firmware
clamps its sigma-delta output, whose dither can also clamp within 15 position units of the edge
(not modelled; scan_panel keeps scans clear of that band).
Positions are linear in the offset (sp_path and sp_transform add it after integer maths on the
offset-free part), so the port computes them at the block's offset and adds the applied offset's
difference: exact, and the chunk cache stays valid while the offset slews.
The per-tick path maths (sp_path/sp_transform) is taken from scan_paths.ticks(): the Teensy
compiler proves the firmware's versions equal (D52), so this port tests the integration around
them.  scan_paths.ticks() is evaluated per chunk of path ticks (same function, vectorised) so the
emulator can run this port in real time.  Not ported: ADC/PI (z, err), sigma-delta, USB emission.
"""
import numpy as np

import scan_paths as S

LIMIT = S.LIMIT
MAX_PPL = 2048
CHUNK = 1 << 16


# ---------------------------------------------------------------- offset_slew_fw.hpp
def os_step(applied, cmd, v):
    """One ISR tick of the offset slew: move applied toward cmd by at most v."""
    e = cmd - applied
    return applied + v if e > v else applied - v if e < -v else cmd


def os_set(s, axis, v, scanning, ramp_enabled, ramp_active, ramp_then_scan):
    """XOFS (axis 0) / YOFS (axis 1) arrival.  s = (xo, yo, xoCmd, yoCmd, rampTx, rampTy)."""
    xo, yo, xc, yc, tx, ty = s
    if axis == 0:
        xc = int(v)
    else:
        yc = int(v)
    if scanning and ramp_enabled:
        return xo, yo, xc, yc, tx, ty
    if ramp_active and ramp_then_scan:
        tx += xc - xo
        ty += yc - yo
    xo, yo = xc, yc
    return xo, yo, xc, yc, tx, ty


DAC_MIN, DAC_MAX = -32768, 32767                     # MIN/MAX_DAC_OUT (x_pos >> 4)


class FirmwareRef57:
    """fw: "5.8" (default, today's firmware) or "5.7" (no 0x10 flag, no 0x08 on an offset
    jump).  The class keeps its name: it is the port of the FW 5.7 integration and its 5.8
    additions."""

    def __init__(self, spec, block=None, ramp=True, dac_x=32768, dac_y=32768, tick0=0, fw="5.8"):
        self.spec = spec
        self.fw58 = fw != "5.7"
        self.ramp_enabled = ramp
        self.tickCount = tick0
        self.stm_dac_x, self.stm_dac_y = dac_x, dac_y
        self.x_pos = self.y_pos = 0
        self.scanning = False
        self.rampActive = self.rampThenScan = False
        self.lines = []                                  # emitted line headers
        self.xo, self.yo = spec.xo, spec.yo              # applied offset
        self.xoCmd, self.yoCmd = spec.xo, spec.yo        # commanded (XOFS/YOFS)
        self.lineSlew = False
        self.lineClamp = False                           # FW 5.8: flag 0x10
        self._set_block(block or S.default_block(spec))

    def _set_block(self, block):
        self.block = block
        self.raster = block["id"] == "raster"
        tr = block.get("transform") or {}
        self.cos_s = (int(tr.get("cos_q15", S.Q15)), int(tr.get("sin_q15", 0)))
        self.crosshatch = (block.get("sequence") or {}).get("id") == "crosshatch"
        self.swap_first = S.swap_first(block)            # sequence version 2 = FW 5.8 order
        self._chunk = None                               # (frame, first pathTick, x, y)

    def update_geometry(self, spec, block=None):
        """SCSZ/IPLN/LRAT/SPPX/LRPT/path while running: updateStepSizes() + preparePath().
        The offsets in spec are ignored (XOFS/YOFS do not call updateStepSizes: use set_offset).
        Returns False when preparePath() stops a running non-raster scan (changed geometry)."""
        old = self.spec
        self.spec = spec
        self._set_block(block or S.default_block(spec))
        self._steps()
        if self.raster:
            return True
        if (spec.spp, spec.bins, spec.line_repeat, spec.scan_size) == (
                old.spp, old.bins, old.line_repeat, old.scan_size):
            return True                                  # same geometry resent: keep going
        # Audit A3: a changed geometry on a running path stops in place (no restart at tick 0)
        self.scanning = self.rampActive = self.rampThenScan = False
        return False

    # ---------------------------------------------------------------- updateStepSizes
    def _steps(self):
        sp = self.spec
        xden, yden = S.raster_dens(sp)
        self.xStep, self.xRem, self.xDen = S.NUM // xden, S.NUM % xden, xden
        self.yStep, self.yRem, self.yDen = S.NUM // yden, S.NUM % yden, yden
        self.xAcc = self.yAcc = 0
        self.slewV = self.ramp_speed()

    # ---------------------------------------------------------------- XOFS / YOFS
    def set_offset(self, xo=None, yo=None):
        """setOffset(): XOFS (xo) and/or YOFS (yo), each applied like the firmware's own call.
        FW 5.8: an immediate jump of the applied offset while scanning (RAMP 0) flags the line
        in progress 0x08."""
        for axis, v in ((0, xo), (1, yo)):
            if v is None:
                continue
            st = (self.xo, self.yo, self.xoCmd, self.yoCmd,
                  getattr(self, "rampTx", 0), getattr(self, "rampTy", 0))
            new = os_set(st, axis, v, self.scanning, self.ramp_enabled, self.rampActive,
                         self.rampThenScan)
            if self.fw58 and self.scanning and new[:2] != (self.xo, self.yo):
                self.lineSlew = True
            (self.xo, self.yo, self.xoCmd, self.yoCmd, self.rampTx, self.rampTy) = new

    def _transform_active(self, frame):
        return self.cos_s != (S.Q15, 0) or (self.crosshatch and frame & 1)

    def _transform(self, x, y, frame):
        blk = {"sequence": {"id": "crosshatch" if self.crosshatch else "none"}}
        tx, ty = S.transform(x, y, self.spec, self.cos_s, S.frame_swap(blk, frame), self.swap_first)
        return int(tx), int(ty)

    # ---------------------------------------------------------------- RUN / HALT
    def scan_start_pos(self):
        if self.raster:
            x = ((-LIMIT * self.spec.scan_size) >> 31) + self.spec.xo
            y = ((-LIMIT * self.spec.scan_size) >> 31) + self.spec.yo
        else:
            fn = S.PATHS[(self.block["id"], int(self.block["version"]))]
            p = dict(self.block.get("params") or {})
            x, y = fn(np.asarray([0], np.int64), self.spec, p)
            x, y = int(x[0]), int(y[0])
        x, y = self._transform(x, y, 0)
        return x + self.xo - self.spec.xo, y + self.yo - self.spec.yo

    def ramp_speed(self):
        v = ((self.xStep * self.spec.scan_size) >> 31) + 1
        return max(1, min(v, 65536))

    def run(self):
        """RUN: resetScanCounters + (A6) the ramp, or the FW 5.6 jump with RAMP 0.
        RUN while scanning or ramping first stops in place (audit A2)."""
        self.scanning = self.rampActive = self.rampThenScan = False
        self.xo, self.yo = self.xoCmd, self.yoCmd
        self.lineSlew = False
        self.lineClamp = False
        self._steps()
        self.xCount = self.yCount = -LIMIT
        self.xDir = self.yDir = 1
        self.sampleCounter = self.pixelCounter = self.lineCounter = self.linePassCounter = 0
        self.lineSeq = 0
        self.frameIndex = 0
        self.pathTick = 0
        self.yResyncPending = False
        self.lineTick0 = 0
        if not self.ramp_enabled:
            self.rampActive = False
            self.scanning = True
            return
        self.x_pos = (self.stm_dac_x - 32768) << 4
        self.y_pos = (self.stm_dac_y - 32768) << 4
        self.rampTx, self.rampTy = self.scan_start_pos()
        self.rampV = self.ramp_speed()
        self.rampThenScan = True
        self.rampActive = True

    def halt(self):
        self.scanning = False
        self.rampThenScan = False
        self.rampActive = False                          # D62: X/Y stay where they are
        self.xo, self.yo = self.xoCmd, self.yoCmd

    def _ramp_step(self):
        v = self.rampV
        ddx = max(-v, min(v, self.rampTx - self.x_pos))
        ddy = max(-v, min(v, self.rampTy - self.y_pos))
        self.x_pos += ddx
        self.y_pos += ddy
        if self.x_pos == self.rampTx and self.y_pos == self.rampTy:
            self.rampActive = False
            if self.rampThenScan:
                self.rampThenScan = False
                self.scanning = True

    def _path_xy(self, k, frame):
        """sp_path + sp_transform at path tick k: scan_paths.ticks() over CHUNK ticks at a time."""
        c = self._chunk
        if c is None or c[0] != frame or not c[1] <= k < c[1] + CHUNK:
            x, y = S.ticks(self.block, np.arange(k, k + CHUNK, dtype=np.int64), frame)
            c = self._chunk = (frame, k, x, y)
        return int(c[2][k - c[1]]), int(c[3][k - c[1]])

    # ---------------------------------------------------------------- controlTick
    def tick(self):
        """One ISR tick.  Returns (x_pos, y_pos, scanning_this_tick).  Ticks that drive X/Y
        (scan or ramp) also update the DAC readback (stm_status.dac_x/y) the next RUN ramps from."""
        busy = self.scanning or self.rampActive
        r = self._tick()
        if busy:
            self.stm_dac_x = min(65535, max(0, 32768 + (self.x_pos >> 4)))
            self.stm_dac_y = min(65535, max(0, 32768 + (self.y_pos >> 4)))
        return r

    def _tick(self):
        self.tickCount = (self.tickCount + 1) & 0xFFFFFFFF
        frameOfTick = getattr(self, "frameIndex", 0)
        if self.rampActive:
            self._ramp_step()
            if not self.rampActive and self.scanning:
                return self.x_pos, self.y_pos, False     # arrival tick: start position, no scan step
        if not self.scanning:
            return self.x_pos, self.y_pos, False
        sp = self.spec
        if self.xo != self.xoCmd or self.yo != self.yoCmd:     # step 0: offset slew
            self.xo = os_step(self.xo, self.xoCmd, self.slewV)
            self.yo = os_step(self.yo, self.yoCmd, self.slewV)
            self.lineSlew = True
        dxo, dyo = self.xo - sp.xo, self.yo - sp.yo
        if not self.raster:
            self.pathTick += 1
            x, y = self._path_xy(self.pathTick, frameOfTick)
            self.x_pos, self.y_pos = x + dxo, y + dyo
            if self.pathTick >= sp.ticks_per_frame:
                self.pathTick = 0
                self.frameIndex += 1
                self.yResyncPending = True
        else:
            sx = self.xStep; self.xAcc += self.xRem
            if self.xAcc >= self.xDen:
                self.xAcc -= self.xDen; sx += 1
            self.xCount += self.xDir * sx
            if self.xCount >= LIMIT:
                self.xCount = LIMIT - (self.xCount - LIMIT); self.xDir = -1
            elif self.xCount <= -LIMIT:
                self.xCount = -LIMIT + (-LIMIT - self.xCount); self.xDir = 1
            self.x_pos = ((self.xCount * sp.scan_size) >> 31) + sp.xo
            sy = self.yStep; self.yAcc += self.yRem
            if self.yAcc >= self.yDen:
                self.yAcc -= self.yDen; sy += 1
            self.yCount += self.yDir * sy
            yBottom = False
            if self.yCount >= LIMIT:
                self.yCount = LIMIT - (self.yCount - LIMIT); self.yDir = -1
            elif self.yCount <= -LIMIT:
                self.yCount = -LIMIT + (-LIMIT - self.yCount); self.yDir = 1; yBottom = True
            self.y_pos = ((self.yCount * sp.scan_size) >> 31) + sp.yo
            if yBottom:
                self.frameIndex += 1
                self.yResyncPending = True
            if self._transform_active(frameOfTick):
                self.x_pos, self.y_pos = self._transform(self.x_pos, self.y_pos, frameOfTick)
            self.x_pos += dxo
            self.y_pos += dyo
        # step 5 (FW 5.8): an X or Y DAC output clamped on this scan tick flags the line 0x10
        if self.fw58 and not (DAC_MIN <= self.x_pos >> 4 <= DAC_MAX
                              and DAC_MIN <= self.y_pos >> 4 <= DAC_MAX):
            self.lineClamp = True
        # step 6: counters
        if self.sampleCounter == 0 and self.pixelCounter == 0 and self.linePassCounter == 0:
            self.lineTick0 = self.tickCount
        self.sampleCounter += 1
        if self.sampleCounter >= sp.spp:
            finalPass = True
            if sp.line_repeat > 1:
                finalPass = self.linePassCounter >= sp.line_repeat - 1
            self.pixelCounter += 1
            self.sampleCounter = 0
            if self.pixelCounter >= sp.bins:
                self.pixelCounter = 0
                if not finalPass:
                    self.linePassCounter += 1
                else:
                    self.linePassCounter = 0
                    swap = bool(self.crosshatch and frameOfTick & 1)
                    self.lines.append({"line": self.lineCounter, "tick": self.lineTick0,
                                       "seq": self.lineSeq & 0xFFFF, "frame": frameOfTick & 0xFFFF,
                                       "swap": swap,
                                       "flags": (0x01 if swap else 0) | (0x02 if sp.line_repeat > 1 else 0)
                                                | (0x04 if self.cos_s != (S.Q15, 0) else 0)
                                                | (0x08 if self.lineSlew else 0)
                                                | (0x10 if self.lineClamp else 0)})
                    self.lineSlew = False
                    self.lineClamp = False
                    self.lineSeq += 1
                    self.lineCounter += 1
                    if self.lineCounter >= sp.bins:
                        self.lineCounter = 0
                if self.yResyncPending:
                    self.lineCounter = 0
                    self.linePassCounter = 0
                    self.yResyncPending = False
        return self.x_pos, self.y_pos, True
