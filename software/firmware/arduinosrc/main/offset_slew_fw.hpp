// offset_slew_fw.hpp — FW 5.7 offset slew (audit F5, D61).
//
// The scan offset (XOFS/YOFS) is the X/Y piezo position of the scan centre.  The PC
// changes it to correct for apparent stage motion (drift tracking, right-click
// recenter); the piezo moves the tip to do it.  FW 5.6 applied a change on the next
// tick: a step of up to a quarter scan into the 158.7 Hz resonance.  These pure
// functions hold the whole rule; stm_firmware.hpp calls them from setOffset() and
// from controlTick() step 0, and software/firmware/tests/path_check static_asserts
// them against fw_ref.py.  constexpr, no state, no hardware.
#pragma once
#include <stdint.h>

// One ISR tick of the slew: move `applied` toward `cmd` by at most v (v >= 1).
static constexpr int32_t os_step(int32_t applied, int32_t cmd, int32_t v) {
    return (int64_t)cmd - applied > v  ? applied + v
         : (int64_t)cmd - applied < -v ? applied - v
         : cmd;
}

// XOFS/YOFS arrival.  Offsets and ramp target as one value so the rule is testable.
struct OffsetState {
    int32_t xo, yo;          // applied (what the ISR uses)
    int32_t xoCmd, yoCmd;    // commanded (last XOFS/YOFS)
    int32_t rampTx, rampTy;  // start ramp target
};

//   scanning (RAMP 1)  -> only the command changes; the ISR slews (os_step);
//   start ramp         -> the ramp target moves with the offset (speed-limited already);
//   idle / RAMP 0      -> applied at once (HALT never moves X/Y, D62).
static constexpr OffsetState os_set(OffsetState s, int axis, int32_t v, bool scanning,
                                    bool rampEnabled, bool rampActive, bool rampThenScan) {
    if (axis == 0) s.xoCmd = v; else s.yoCmd = v;
    if (scanning && rampEnabled) return s;
    if (rampActive && rampThenScan) {
        s.rampTx += s.xoCmd - s.xo;
        s.rampTy += s.yoCmd - s.yo;
    }
    s.xo = s.xoCmd;
    s.yo = s.yoCmd;
    return s;
}
