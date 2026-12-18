/**************************************************************************/
/*

STM Firmware for Teensy 4.1 — Dan-style port (Phases 1-4)

Differences from v1 (pc/qtpanda, teensy/arduinosrc):
  - IntervalTimer ISR at 40 µs drives ADC reads and PI feedback
  - Sigma-delta converts 16-bit AD5761s to effective 20-bit resolution
  - Continuous bidirectional scan with ping-pong line buffers
  - Binary 'L' line frame for streaming; binary 'M' frame for lock-in
  - Legacy SCST/spectroscopy paths still work (blockISRControl flag)

*/
/**************************************************************************/

#ifndef STM_FIRMWARE_H
#define STM_FIRMWARE_H

#include <Arduino.h>
#include <SPI.h>
#include "LTC2326_16.hpp"
#include "EfficientStepper.hpp"
#include "AD5761.hpp"
#include "logTable.hpp"
#include "sigma_delta.hpp"
#include "line_buffer.hpp"
#include "binary_frame.hpp"
#include "scan_path_fw.hpp"
#include "offset_slew_fw.hpp"

// ---- Pin assignments -------------------------------------------------------
#define CS_ADC   38
#define ADC_MISO 39
#define CNV      19
#define BUSY     18
#define SERIAL_LED 0
#define TUNNEL_LED 1

// DAC chip-select pins (AD5761, one per channel)
#define DAC_1  7   // X
#define DAC_3  8   // Z
#define DAC_2  9   // Y
#define DAC_4 10   // Bias

// ---- Resolution ------------------------------------------------------------
#define DAC_BITS      16
#define POSITION_BITS 20
#define ADC_BITS      16

const unsigned int SIGMA_SHIFT = POSITION_BITS - DAC_BITS;   // = 4
const int MAX_DAC_OUT = (1 << (DAC_BITS - 1)) - 1;           // 32767
const int MIN_DAC_OUT = -(1 << (DAC_BITS - 1));              // -32768
const int MAX_Z_POS   = (1 << (POSITION_BITS - 1)) - 1;      // 524287

// ---- Scan constants --------------------------------------------------------
#define SCAN_COUNTER_LIMIT 0x40000000   // 2^30

// ---- ISR timing ------------------------------------------------------------
// Default period; runtime-settable via SETD <us> command.
#define DEFAULT_CONTROL_DT_US 40

// ---- Motor -----------------------------------------------------------------
#define IN1 33
#define IN2 34
#define IN3 35
#define IN4 36
#define STEPS_PER_REVOLUTION 4096

// ---- Protocol --------------------------------------------------------------
#define CMD_LENGTH 4

// ---- Default PID values ----------------------------------------------------
#define INIT_KP 2.0
#define INIT_KI 1.0
#define INIT_KD 1.0

#define MOVE_SPEED 1

// ---- Bias at power-on and RSET ---------------------------------------------
// bias_V = -3 V * (dac - 32768) / 32768, so 32331 = +40.0 mV.
// Mirrored in stm_control.BIAS_DEFAULT_DAC (PC) — keep the two equal.
#define BIAS_DEFAULT_DAC 32331

// ============================================================================

class STMStatus {
public:
    volatile int      bias          = 0;
    volatile int      dac_z         = 0;
    volatile int      dac_x         = 0;
    volatile int      dac_y         = 0;
    volatile int      adc           = 0;
    int               steps         = 0;
    volatile bool     is_approaching    = false;
    volatile bool     is_const_current  = false;
    volatile bool     is_scanning       = false;
    volatile uint32_t time_millis       = 0;

    void to_char(char *buffer) {
        sprintf(buffer, "%d,%d,%d,%d,%d,%d,%d,%d,%d,%lu",
                bias, dac_z, dac_x, dac_y, adc, steps,
                is_approaching, is_const_current, is_scanning, time_millis);
    }
};

struct Approach_Config {
    int target_dac;
    int max_steps;
    int step_interval;
};

static double clamp_value(double value, double min_value, double max_value) {
    if (value > max_value) return max_value;
    if (value < min_value) return min_value;
    return value;
}

// ============================================================================

class STM {
public:
    // ---- Legacy scan arrays (used by SCST one-shot scan) -------------------
    int scan_image_z[2048];
    int scan_image_adc[2048];
    int scan_image_noise[2048];

    EfficientStepper stepper_motor = EfficientStepper(STEPS_PER_REVOLUTION, IN1, IN3, IN2, IN4);

    int iv_bias[1000];
    int iv_adc[1000];
    int iv_N;
    int di_z[1000];
    int di_adc[1000];
    int di_N;

    int bias_settle_uS;
    int piezo_x_settle_uS;
    int piezo_y_settle_uS;
    int piezo_z_settle_uS;

    // ---- Legacy double-precision PI (used by SCST/spectroscopy path) -------
    bool   is_const_current = false;
    int    adc_set_value;
    volatile double adc_set_value_log, adc_real_value_log, dac_z_control_value;
    // A7 (FW 5.7): Ki starts at the ISR's boot gain (Ki_isr = 300000 = Ki * 65536), so a
    // KPGA before any KIGA no longer rewrites Ki_isr to 0 via setIsrGains(Kp, 0).
    double Kp = 0.0, Ki = 300000.0 / 65536.0, Kd = 0.0;
    volatile double pTerm, iTerm;
    int    MotorDirection;

    // ---- ISR control flag --------------------------------------------------
    // When true the ISR returns immediately; main thread owns ADC + SPI.
    volatile bool blockISRControl = false;

    // ---- Continuous-scan parameters (Phase 2+) ----------------------------
    // Scan range in position units (POSITION_BITS: DAC LSB x 16), ~160 nm at typical calibration
    volatile int   scanSize     = 100000;
    // Scan offsets in position units (DAC LSB x 16): the X/Y piezo position of the scan centre.  xo/yo are
    // what the ISR applies; XOFS/YOFS set xoCmd/yoCmd and, while scanning, the ISR
    // slews xo/yo toward them (setOffset, FW 5.7 offset slew).
    volatile int   xo = 0, yo  = 0;
    volatile int   xoCmd = 0, yoCmd = 0;
    float          lineRate     = 1.0f;    // Lines per second
    bool           invertZ      = false;   // Set true if hardware inverts Z polarity
    int            control_dt_us = DEFAULT_CONTROL_DT_US;

    // ---- ISR scan counters -------------------------------------------------
    volatile int   xCount = -SCAN_COUNTER_LIMIT;
    volatile int   yCount = -SCAN_COUNTER_LIMIT;
    volatile int   dx = 0, dy = 0;

    // Exact rational stepping (FW 5.6).  The per-tick advance is
    // num/den, carried as an integer base plus a Bresenham remainder, so
    // the triangle periods are exact for ANY pixelsPerLine — not only
    // counts that happen to divide 2^32.  Truncated steps made 1280 px
    // slip +0.21 lines per Y cycle (image tearing) and cost the operator
    // a power-of-two-only restriction (2026-07-31).
    volatile int32_t xStep = 0, yStep = 0;    // |base step| per tick
    volatile int64_t xRem = 0, yRem = 0;      // remainder numerators
    volatile int64_t xDen = 1, yDen = 1;      // remainder denominators
    volatile int64_t xAcc = 0, yAcc = 0;      // Bresenham accumulators
    volatile int    xDir = 1, yDir = 1;       // +1 / -1 travel direction

    // ---- ISR 20-bit virtual positions (sigma-delta input) ------------------
    volatile int   x_pos = 0, y_pos = 0, z_pos = 0;

    // ---- ISR sigma-delta integrators ---------------------------------------
    volatile int   sigmaX = 0, sigmaY = 0, sigmaZ = 0;

    // ---- ISR accumulation state (for averaging samples per pixel) ----------
    volatile unsigned int sampleCounter = 0;
    volatile unsigned int pixelCounter  = 0;
    volatile uint16_t     lineCounter   = 0;
    volatile unsigned int pixelsPerLine = 512;   // = imagePixels * 2
    volatile unsigned int samplesPerPixel = 24;
    volatile int32_t      zAvg = 0, eAvg = 0;

    // ---- Line-rescan (LRPT, FW 5.3) ----------------------------------------
    // Repeat each scan row N times, averaging in-firmware, and emit ONE
    // 'L' frame per row — wire protocol and every PC decoder unchanged.
    // updateStepSizes() slows Y by N so all N passes cover the same
    // one-row-pitch band a single pass would (the raster is sheared: Y
    // advances continuously, one row pitch per emitted line).  Exists to
    // attack the 10–300 Hz streak band that per-pixel averaging (~200 µs
    // window) cannot reach (bench 2026-07-30).
    volatile unsigned int lineRepeat        = 1;  // N passes; 1 = legacy path
    volatile unsigned int linePassCounter   = 0;  // 0..lineRepeat-1
    volatile uint32_t     droppedLineFrames = 0;  // audit: line ready, prior unsent
    int32_t lineAccZ[MAX_PIXELS_PER_LINE];
    int32_t lineAccE[MAX_PIXELS_PER_LINE];

    // ---- ISR mode flags ---------------------------------------------------
    volatile bool scanningEnabled = false;
    volatile bool pidEnabled      = false;

    // ---- ISR integer PI ---------------------------------------------------
    volatile int     setpointLog = 0;
    volatile int     Kp_isr     = 0;
    volatile int     Ki_isr     = 300000;  // Dan's default (pure-I controller)
    volatile int64_t iTermISR   = 0;

    // ---- Raw ISR tap (RAWD, Phase 5) ---------------------------------------
    // Every rawDecim-th ISR tick, one (adc i16, z i32, err i32) sample is
    // packed big-endian into a ring of blocks; loop() drains full blocks as
    // binary 'R' frames.  The ISR only ever copies 10 bytes — it never
    // touches Serial and never blocks.  If loop() falls behind (USB stall),
    // incoming samples are DROPPED AND COUNTED, never silently overwritten.
    static const unsigned int RAW_BLOCK_SAMPLES = 512;
    // 16 blocks = 82 ms of slack at 100 kHz (4 gave only 20 ms and lost
    // 0.1% of samples, measured 2026-07-31); 82 KB RAM, plenty free.
    static const unsigned int RAW_N_BLOCKS      = 16;
    struct RawBlock {
        volatile bool ready = false;
        uint16_t count = 0;
        uint32_t t0 = 0;                       // time_millis of first sample
        uint8_t  data[RAW_BLOCK_SAMPLES * 10];
    };
    RawBlock rawBlocks[RAW_N_BLOCKS];
    volatile unsigned int rawDecim        = 0; // 0 = off, 1 = every tick
    volatile unsigned int rawDecimCounter = 0;
    volatile unsigned int rawWriteBlock   = 0;
    volatile unsigned int rawWriteIdx     = 0;
    volatile uint32_t     rawDroppedSamples = 0;
    unsigned int          rawReadBlock    = 0;
    uint16_t              rawSeq          = 0;

    // ---- FW 5.7: time base, frame v2, scan paths, safety -------------------
    // A1: every timer interrupt counts (also while blockISRControl hands the
    // ADC to a legacy path), so tick spacing is exactly control_dt_us.
    volatile uint32_t tickCount = 0;
    uint16_t          bootId    = 0;        // per-boot random ID (setup)
    // A2: LFMT 1 = 'L' frames (default, unchanged), 2 = 'V' frames.
    volatile uint8_t  lineFormat = 1;
    volatile int      vthrLo = 64, vthrHi = 32000;  // |adc - offset| bands (VTHR)
    volatile int      adcOffset = 0;                // VOFS: removed before the bands / sums
    volatile int32_t  accAdc = 0, accLog = 0;       // per-pixel v2 sums
    volatile uint16_t accValid = 0, accClip = 0, accLost = 0;
    volatile uint16_t lineSeq = 0;                  // completed lines since RUN
    volatile uint32_t lineTick0 = 0;                // tick of the current line's first sample
    volatile uint32_t frameIndex = 0;               // completed frames since RUN
    volatile bool     yResyncPending = false;       // A3: resync at the next line boundary
    // header snapshot per ping-pong side: [0] = data1/ext1, [1] = data2/ext2
    volatile uint32_t bufTick[2]  = {0, 0};
    volatile uint16_t bufSeq[2]   = {0, 0};
    volatile uint16_t bufFrame[2] = {0, 0};
    volatile uint8_t  bufFlags[2] = {0, 0};
    volatile uint32_t tornLines = 0;                // A4: a line overwritten while being sent
    // A6: speed-limited ramp to the scan start at RUN.  HALT stops X/Y in place (D62).
    volatile bool     rampEnabled = true;           // RAMP 0 = FW 5.6 behaviour
    volatile bool     rampActive = false, rampThenScan = false;
    volatile int32_t  rampTx = 0, rampTy = 0, rampV = 1;
    // Offset slew (F5, 2026-10-25): an XOFS/YOFS change while scanning moves the
    // tip there at slewV (= rampSpeed(), units per tick per axis) instead of in one
    // tick.  Lines with a slew tick carry header flag 0x08; FW 5.8: so do lines
    // with an immediate offset jump while scanning (RAMP 0, setOffset).
    volatile int32_t  slewV = 1;
    volatile bool     lineSlew = false;
    // FW 5.8: an X or Y DAC output was clamped to MIN/MAX_DAC_OUT on a scan tick of
    // this line (the commanded position left the DAC range): header flag 0x10.
    volatile bool     lineClamp = false;
    // FW 5.9: the stepper took a step during this line (motor queue, serviceMotor):
    // header flag 0x20.  Set from loop(), cleared by the ISR at the line end.
    volatile bool     lineMotor = false;
    // FW 5.9 motor queue: MTMV adds steps here and returns; loop() takes one step per
    // step interval (serviceMotor), so status, scan lines and raw blocks keep flowing
    // during a move.  The approach keeps its own blocking steps (speed matters there).
    long              motorPending = 0;        // signed steps still to take (loop() only)
    bool              motorOffWhenDone = false; // MTOF arrived mid-move: disable at the end
    // A10: scan path (SPTH/SROT/SSEQ); id 0 = raster = FW 5.6 code path.
    ScanPathCfg       path;
    volatile int64_t  pathTick = 0;
    // Geometry the path was last prepared for (audit A3): a running non-raster scan
    // keeps going when a command resends the same values, and stops in place otherwise.
    unsigned int      prepSpp = 0, prepPpl = 0, prepLrpt = 0;
    int               prepSize = 0;
    // A8: samples/pixel rounding (SPPR 0 = truncate as FW 5.6, 1 = nearest).
    uint8_t           sppRound = 0;
    // A5 + PROT 2: refused commands are counted (DIAG); replies only in PROT 2.
    uint8_t           protMode = 1;
    volatile uint32_t refusedCmds = 0;
    char              lastRefused[5] = "----";
    bool              cmdErr = false;
    char              cmdErrMsg[48] = "";
    // A11: ISR cost in CPU cycles (600 MHz: 600 cycles = 1 us).
    volatile uint32_t isrMaxCycles = 0;

    // Command being dispatched (refusals raised deep inside, e.g. preparePath() from an
    // LRAT, are tagged with it, audit A17) and the config report switch (CFGR, D65).
    char              curCmd[5] = "    ";
    bool              cfgReport = false;
    int               setpointRaw = 0;

    void refuse(const char *cmd, const char *why) {
        refusedCmds++;
        for (int i = 0; i < 4; i++) lastRefused[i] = cmd[i] ? cmd[i] : ' ';
        lastRefused[4] = 0;
        cmdErr = true;
        snprintf(cmdErrMsg, sizeof(cmdErrMsg), "%s %.4s", why, cmd);
    }

    bool xyBusy() const { return scanningEnabled || rampActive; }

    // ---- IntervalTimer ----------------------------------------------------
    IntervalTimer controlTimer;

    // =========================================================================
    // Setup helpers
    // =========================================================================

    void SetDefaults() {
        bias_settle_uS     = 100;
        piezo_x_settle_uS  = 5;
        piezo_y_settle_uS  = 5;
        piezo_z_settle_uS  = 5;
        MotorDirection     = 1;
    }

    // =========================================================================
    // ISR — called every control_dt_us by IntervalTimer
    // =========================================================================

    // ---- ISR self-timing (FW 5.4) ------------------------------------------
    // Measures actual controlTick() execution time so a faster SETD can be
    // validated empirically instead of hoped: isrMaxMicros = worst tick,
    // isrOverruns = ticks that exceeded control_dt_us (budget blown).
    // Read via the DIAG command; SETD resets both.
    volatile uint32_t isrOverruns   = 0;
    volatile uint32_t isrMaxMicros  = 0;

    // A6: one ramp step (speed-limited, both axes at once).  When the start
    // ramp arrives (this tick writes exactly the target), scanning begins on the
    // next tick from the reset counters, exactly as an FW 5.6 RUN would.
    inline void rampStep() {
        int32_t v = rampV;
        int32_t ddx = rampTx - x_pos, ddy = rampTy - y_pos;
        if (ddx > v) ddx = v; else if (ddx < -v) ddx = -v;
        if (ddy > v) ddy = v; else if (ddy < -v) ddy = -v;
        x_pos += ddx;
        y_pos += ddy;
        if (x_pos == rampTx && y_pos == rampTy) {
            rampActive = false;
            if (rampThenScan) {
                rampThenScan = false;
                sigmaX = 0;
                sigmaY = 0;
                scanningEnabled = true;
            }
        }
    }

    void controlTick() {
        tickCount++;                                 // A1: before the block check
        if (blockISRControl) return;
        uint32_t _isr_t0 = micros();
        uint32_t _cyc0   = ARM_DWT_CYCCNT;
        uint32_t frameOfTick = frameIndex;           // frame this tick belongs to

        // A6: the ramp's arrival tick writes exactly its target (the scan start) to the
        // DACs; scanning (step 1 and the samples) begins on the NEXT tick.  The ADC read and
        // Z feedback run on every tick regardless (fw_ref audit 2026-10-25: a same-tick start
        // added a scan step to the last ramp step).
        bool rampArrived = false;
        if (rampActive) {
            rampStep();
            rampArrived = !rampActive;
        }
        const bool scanThisTick = scanningEnabled && !rampArrived;

        // 0. Offset slew: move the applied offset toward the commanded one by at
        // most slewV per axis.  Every position below is linear in the offset, so
        // the tip moves by the scan step plus at most slewV this tick.
        if (scanThisTick && (xo != xoCmd || yo != yoCmd)) {
            xo = os_step(xo, xoCmd, slewV);
            yo = os_step(yo, yoCmd, slewV);
            lineSlew = true;
        }

        // 1. Increment scan counters -----------------------------------------
        if (scanThisTick && path.id != SP_RASTER) {
            // A10: non-raster path, closed form per tick (scan_path_fw.hpp).
            path.xo = xo; path.yo = yo;
            int64_t px, py;
            pathTick++;
            sp_path(path, pathTick, px, py);
            sp_transform(path, px, py, frameOfTick);
            x_pos = (int)px;
            y_pos = (int)py;
            if (pathTick >= path.N) {                // frame boundary
                pathTick = 0;
                frameIndex++;
                yResyncPending = true;
            }
        } else if (scanThisTick) {
            // X: exact rational advance, then reflect at the limits.
            int32_t sx = xStep;
            xAcc += xRem;
            if (xAcc >= xDen) { xAcc -= xDen; sx++; }
            xCount += xDir * sx;
            // Reflect via the (small) overshoot: "2*LIMIT - xCount" would
            // overflow int, since 2*2^30 > INT_MAX (caught at compile).
            if (xCount >= SCAN_COUNTER_LIMIT) {
                xCount = SCAN_COUNTER_LIMIT - (xCount - SCAN_COUNTER_LIMIT);
                xDir = -1;
            } else if (xCount <= -SCAN_COUNTER_LIMIT) {
                xCount = -SCAN_COUNTER_LIMIT + (-SCAN_COUNTER_LIMIT - xCount);
                xDir = 1;
            }
            x_pos = (int)(((int64_t)xCount * (int64_t)scanSize) >> 31) + xo;

            // Y: same, one pixelsPerLine*lineRepeat slower.
            int32_t sy = yStep;
            yAcc += yRem;
            if (yAcc >= yDen) { yAcc -= yDen; sy++; }
            yCount += yDir * sy;
            bool yBottom = false;
            if (yCount >= SCAN_COUNTER_LIMIT) {
                yCount = SCAN_COUNTER_LIMIT - (yCount - SCAN_COUNTER_LIMIT);
                yDir = -1;
            } else if (yCount <= -SCAN_COUNTER_LIMIT) {
                yCount = -SCAN_COUNTER_LIMIT + (-SCAN_COUNTER_LIMIT - yCount);
                yDir = 1;
                yBottom = true;
            }
            y_pos = (int)(((int64_t)yCount * (int64_t)scanSize) >> 31) + yo;

            // A3 (R19): FW 5.6 reset lineCounter here, on the same tick that
            // stamps the frame's last line, so every later line was stamped one
            // too high.  The resync now waits for the line boundary (step 6).
            if (yBottom) {
                frameIndex++;
                yResyncPending = true;
            }
            // A10: crosshatch transpose, then rotation (FW 5.8) of the raster (off by default).
            if (sp_transform_active(path, frameOfTick)) {
                path.xo = xo; path.yo = yo;
                int64_t px = x_pos, py = y_pos;
                sp_transform(path, px, py, frameOfTick);
                x_pos = (int)px;
                y_pos = (int)py;
            }
        }

        // 2. Read ADC ---------------------------------------------------------
        int adc_val = ltc2326.read();
        stm_status.adc = adc_val;
        const int adc_raw = adc_val;

        // ADC saturation compensation (LTC2326-16 outputs 0 when clipping).
        // Only meaningful when PI is engaged — without PI, an ADC=0 reading
        // is just "no tunneling current" (tip not engaged).  Apply only when
        // we're actively tracking the surface.
        const bool clipTick = (pidEnabled && adc_val == 0 && z_pos != -MAX_Z_POS);
        if (clipTick) adc_val = 32767;

        // Control law (declarative): err = setpoint - measured, so
        //   too little current (tip too far)  -> err > 0 -> z_pos rises -> EXTEND
        //   too much current  (tip too close) -> err < 0 -> z_pos falls -> RETRACT
        // This matches the proven legacy control_current() convention
        // (adc_set_value_log - adc_real_value_log).  The sign was
        // accidentally inverted when the ISR integer PI was written,
        // turning constant-current mode into POSITIVE feedback: engaging
        // CC in contact railed Z to full extension and plunged the tip
        // (bench 2026-07-14, ~950 motor steps of stored strain).
        int err = setpointLog - logTable[abs(adc_val)];

        // 3. Integer PI -------------------------------------------------------
        if (pidEnabled) {
            int64_t pTerm_i = (int64_t)Kp_isr * (int64_t)err;
            iTermISR += (int64_t)Ki_isr * (int64_t)err;
            const int64_t MAX_ITERM = (int64_t)MAX_Z_POS * (int64_t)0x100000000LL;
            if      (iTermISR >  MAX_ITERM) iTermISR =  MAX_ITERM;
            else if (iTermISR < -MAX_ITERM) iTermISR = -MAX_ITERM;
            z_pos = (int)(((pTerm_i + iTermISR) >> 32) & 0xFFFFFFFF);
            if (z_pos >  MAX_Z_POS) z_pos =  MAX_Z_POS;
            if (z_pos < -MAX_Z_POS) z_pos = -MAX_Z_POS;
        }

        // 4. Start next ADC conversion ----------------------------------------
        ltc2326.convert();

        // 5. Sigma-delta → DAC writes -----------------------------------------
        // Z: always written when PI is enabled
        if (pidEnabled) {
            int zout = sigmaDelta(z_pos, &sigmaZ, SIGMA_SHIFT);
            if (invertZ) zout = -zout;
            if (zout >  MAX_DAC_OUT) zout =  MAX_DAC_OUT;
            if (zout < MIN_DAC_OUT)  zout =  MIN_DAC_OUT;
            dac_z.write(CMD_WR_UPDATE_DAC_REG, (uint16_t)(zout + 32768));
            stm_status.dac_z = (uint16_t)(zout + 32768);
        }

        // X/Y: during continuous scan and the RUN/HALT ramps (A6), arrival tick included
        if (scanningEnabled || rampActive || rampArrived) {
            bool clamped = false;                    // FW 5.8: line flag 0x10 (scan ticks)
            int xout = sigmaDelta(x_pos, &sigmaX, SIGMA_SHIFT);
            if (xout >  MAX_DAC_OUT) { xout =  MAX_DAC_OUT; clamped = true; }
            if (xout < MIN_DAC_OUT)  { xout =  MIN_DAC_OUT; clamped = true; }
            dac_x.write(CMD_WR_UPDATE_DAC_REG, (uint16_t)(xout + 32768));
            stm_status.dac_x = (uint16_t)(xout + 32768);

            int yout = sigmaDelta(y_pos, &sigmaY, SIGMA_SHIFT);
            if (yout >  MAX_DAC_OUT) { yout =  MAX_DAC_OUT; clamped = true; }
            if (yout < MIN_DAC_OUT)  { yout =  MIN_DAC_OUT; clamped = true; }
            dac_y.write(CMD_WR_UPDATE_DAC_REG, (uint16_t)(yout + 32768));
            stm_status.dac_y = (uint16_t)(yout + 32768);
            if (clamped && scanThisTick) lineClamp = true;
        }

        // 6. Accumulate pixel data -------------------------------------------
        if (scanThisTick) {
            if (sampleCounter == 0 && pixelCounter == 0 && linePassCounter == 0)
                lineTick0 = tickCount;              // A2: tick at the line's first bin
            zAvg += z_pos;
            eAvg += err;
            if (lineFormat == 2) {                  // A2: signed current + tick classes
                int a  = adc_raw - adcOffset;
                int aa = a < 0 ? -a : a;
                if (aa > 32767) aa = 32767;
                accAdc += a;
                if (clipTick || aa >= vthrHi) accClip++;
                else if (aa < vthrLo)         accLost++;
                else { accValid++; accLog += logTable[aa]; }
            }
            sampleCounter++;

            if (sampleCounter >= samplesPerPixel) {
                int32_t zMean = zAvg / (int)samplesPerPixel;
                int32_t eMean = eAvg / (int)samplesPerPixel;

                // Line-rescan (LRPT): accumulate this row across lineRepeat
                // passes.  Constant per-tick cost — the averaged pixel is
                // written during the FINAL pass, never as a burst at line
                // end.  Overflow-safe: |zMean| ≤ 2^19, N ≤ 64 → ≤ 2^25.
                bool finalPass = true;
                if (lineRepeat > 1) {
                    if (linePassCounter == 0) {
                        lineAccZ[pixelCounter] = zMean;
                        lineAccE[pixelCounter] = eMean;
                    } else {
                        lineAccZ[pixelCounter] += zMean;
                        lineAccE[pixelCounter] += eMean;
                    }
                    finalPass = (linePassCounter >= lineRepeat - 1);
                    if (finalPass) {
                        zMean = lineAccZ[pixelCounter] / (int)lineRepeat;
                        eMean = lineAccE[pixelCounter] / (int)lineRepeat;
                    }
                }
                if (finalPass) {
                    uint8_t *buf = fillData1 ? data1 : data2;
                    writePixel(buf, pixelCounter, pixelsPerLine, zMean, eMean);
                    if (lineFormat == 2)            // v2 sums cover the final pass
                        writeExt(fillData1 ? ext1 : ext2, pixelCounter, pixelsPerLine,
                                 accAdc, accLog, accValid, accClip, accLost);
                }

                pixelCounter++;
                sampleCounter = 0;
                zAvg = 0;
                eAvg = 0;
                accAdc = 0; accLog = 0;
                accValid = 0; accClip = 0; accLost = 0;

                if (pixelCounter >= pixelsPerLine) {
                    pixelCounter = 0;
                    if (!finalPass) {
                        linePassCounter++;      // same row again, next pass
                    } else {
                        linePassCounter = 0;
                        // Stamp line number into buffer header
                        uint8_t *buf = fillData1 ? data1 : data2;
                        buf[0] = (uint8_t)((lineCounter >> 8) & 0xFF);
                        buf[1] = (uint8_t)( lineCounter        & 0xFF);
                        int side = fillData1 ? 0 : 1;          // v2 header snapshot
                        bufTick[side]  = lineTick0;
                        bufSeq[side]   = lineSeq++;
                        bufFrame[side] = (uint16_t)frameOfTick;
                        bufFlags[side] = (uint8_t)(
                            ((path.seq == 1 && (frameOfTick & 1)) ? 0x01 : 0)   // transposed
                          | (lineRepeat > 1                       ? 0x02 : 0)   // v2 sums: final pass
                          | (!(path.cosQ == 32768 && path.sinQ == 0) ? 0x04 : 0)    // rotated
                          | (lineSlew                             ? 0x08 : 0)   // offset slewed / jumped
                          | (lineClamp                            ? 0x10 : 0)   // X/Y DAC clamped
                          | (lineMotor                            ? 0x20 : 0)); // motor stepped (FW 5.9)
                        lineSlew = false;
                        lineClamp = false;
                        lineMotor = false;

                        if (sendData) droppedLineFrames++;  // loop() lagged;
                                                            // prior frame lost
                        fillData1       = !fillData1;
                        pendingLineNumber = lineCounter;
                        sendData        = true;
                        lineCounter++;
                        if (lineCounter >= pixelsPerLine) lineCounter = 0;
                    }
                    if (yResyncPending) {       // A3: resync on the line boundary
                        lineCounter     = 0;
                        linePassCounter = 0;
                        yResyncPending  = false;
                    }
                }
            }
        }

        // 7. Raw tap (RAWD) ---------------------------------------------------
        if (rawDecim > 0) {
            if (++rawDecimCounter >= rawDecim) {
                rawDecimCounter = 0;
                RawBlock &rb = rawBlocks[rawWriteBlock];
                if (!rb.ready) {
                    if (rawWriteIdx == 0) rb.t0 = millis();
                    uint8_t *p = rb.data + rawWriteIdx * 10;
                    int16_t a = (int16_t)stm_status.adc;   // pre-compensation raw
                    int32_t zz = z_pos;
                    int32_t ee = err;
                    p[0] = (uint8_t)(((uint16_t)a >> 8) & 0xFF);
                    p[1] = (uint8_t)( (uint16_t)a       & 0xFF);
                    p[2] = (uint8_t)(((uint32_t)zz >> 24) & 0xFF);
                    p[3] = (uint8_t)(((uint32_t)zz >> 16) & 0xFF);
                    p[4] = (uint8_t)(((uint32_t)zz >>  8) & 0xFF);
                    p[5] = (uint8_t)( (uint32_t)zz        & 0xFF);
                    p[6] = (uint8_t)(((uint32_t)ee >> 24) & 0xFF);
                    p[7] = (uint8_t)(((uint32_t)ee >> 16) & 0xFF);
                    p[8] = (uint8_t)(((uint32_t)ee >>  8) & 0xFF);
                    p[9] = (uint8_t)( (uint32_t)ee        & 0xFF);
                    if (++rawWriteIdx >= RAW_BLOCK_SAMPLES) {
                        rb.count = RAW_BLOCK_SAMPLES;
                        rb.ready = true;                   // hand to loop()
                        rawWriteIdx = 0;
                        rawWriteBlock = (rawWriteBlock + 1) % RAW_N_BLOCKS;
                    }
                } else {
                    rawDroppedSamples++;                   // loop() is behind
                }
            }
        }

        stm_status.time_millis = millis();

        // ISR self-timing (FW 5.4): worst-case duration + overrun count.
        uint32_t _isr_el = micros() - _isr_t0;
        if (_isr_el > isrMaxMicros) isrMaxMicros = _isr_el;
        if (_isr_el > (uint32_t)control_dt_us) isrOverruns++;
        uint32_t _cyc = ARM_DWT_CYCCNT - _cyc0;      // A11
        if (_cyc > isrMaxCycles) isrMaxCycles = _cyc;
    }

    // =========================================================================
    // Control loop management
    // =========================================================================

    void startControlLoop(void (*fn)()) {
        _controlCallback  = fn;
        controlTimer.priority(0);
        controlTimer.begin(fn, (float)control_dt_us);
        _controlLoopRunning = true;
    }

    void stopControlLoop() {
        controlTimer.end();
        _controlLoopRunning = false;
    }

    // =========================================================================
    // Continuous scan management (Phase 2+)
    // =========================================================================

    // SPPX override: 0 = auto (spp derived from line rate).  Nonzero pins
    // samplesPerPixel directly and the line rate becomes the derived value
    // (rate = 1e6 / (spp * dt * pixels)) — lets slow scans keep raw temporal
    // resolution per pixel instead of silently averaging it away.
    volatile unsigned int sppOverride = 0;

    void updateStepSizes() {
        // Guard the divisor — lineRate may briefly be 0 while the user types
        // a new value through SETP/LRAT.
        float divisor = lineRate * (float)control_dt_us * (float)pixelsPerLine;
        if (divisor < 1.0f) divisor = 1.0f;
        unsigned int new_spp = sppRound ? (unsigned int)(1000000.0f / divisor + 0.5f)
                                        : (unsigned int)(1000000.0f / divisor);
        if (sppOverride > 0) new_spp = sppOverride;
        if (new_spp < 1) new_spp = 1;
        // Clamp samplesPerPixel so zAvg (int32) cannot overflow:
        //   max |zAvg| = samplesPerPixel * MAX_Z_POS (~524287)
        //   int32 limit is 2^31 - 1, so cap at ~4000.
        if (new_spp > 4000) new_spp = 4000;
        // Audit A17: xStep = 2^32 / denom must fit int32, so denom >= 3 (only spp 1 at
        // 2 px/line falls below; it runs at spp 2, which the CFG report shows).
        if (new_spp * (unsigned int)pixelsPerLine < 3) new_spp = 2;
        unsigned int denom = new_spp * (unsigned int)pixelsPerLine;
        if (denom == 0) denom = 1;
        // Exact rational steps (FW 5.6).  The X triangle must advance
        // 2*LIMIT per (denom/2) ticks and Y the same per
        // (denom/2 * pixelsPerLine * lineRepeat) ticks.  Carrying the
        // division remainder makes both exact for ANY pixelsPerLine
        // instead of only counts that divide 2^32 — truncation is what
        // tore 1280-px images and forced the power-of-two restriction.
        const int64_t NUM = (int64_t)SCAN_COUNTER_LIMIT * 4;
        int64_t xden = (int64_t)denom;
        int64_t yden = xden * (int64_t)pixelsPerLine * (int64_t)lineRepeat;
        if (yden <= 0) yden = 1;

        noInterrupts();
        samplesPerPixel = new_spp;
        xStep = (int32_t)(NUM / xden);
        xRem  = NUM % xden;
        xDen  = xden;
        yStep = (int32_t)(NUM / yden);
        yRem  = NUM % yden;
        yDen  = yden;
        xAcc  = 0;
        yAcc  = 0;
        // Legacy mirrors so status/debug readers still see a step size.
        dx = xStep;
        dy = yStep;
        slewV = rampSpeed();
        interrupts();
        preparePath();
    }

    // Ticks per frame for the current geometry (scan_paths.Spec.ticks_per_frame).
    int64_t ticksPerFrame() const {
        return (int64_t)samplesPerPixel * (int64_t)pixelsPerLine
             * (int64_t)pixelsPerLine * (int64_t)lineRepeat;
    }

    // A10: (re)derive the path for the current geometry.  An invalid
    // combination stops a running non-raster scan rather than overflow.
    void preparePath() {
        if (path.id == SP_RASTER) return;
        if (scanningEnabled || rampThenScan) {
            // Audit A3/A4: restarting a running path at tick 0 jumps X/Y to the path start
            // in one tick and misplaces every later line.  Same geometry (an Apply resending
            // its values): nothing to do.  Changed geometry: stop in place (D62) and refuse;
            // the PC restarts with HALT -> apply -> RUN (ramped).
            if (samplesPerPixel == prepSpp && pixelsPerLine == prepPpl
                    && lineRepeat == prepLrpt && scanSize == prepSize) return;
            noInterrupts();
            scanningEnabled        = false;
            rampThenScan           = false;
            rampActive             = false;
            stm_status.is_scanning = false;
            interrupts();
            refuse(curCmd, "ERR path-running");
            return;
        }
        int64_t N = ticksPerFrame();
        static ScanPathCfg next;
        next = path;
        sp_prepare(next, N, scanSize, xo, yo);
        noInterrupts();
        path = next;
        pathTick = 0;
        bool bad = (lineRepeat != 1) || sp_check(path, N) != 0;
        prepSpp  = samplesPerPixel;
        prepPpl  = pixelsPerLine;
        prepLrpt = lineRepeat;
        prepSize = scanSize;
        interrupts();
        if (bad) refuse(curCmd, "ERR path-geometry");
    }

    // Path position at tick 0 of frame 0 (the ramp target at RUN).
    void scanStartPos(int32_t &sx, int32_t &sy) {
        int64_t x, y;
        if (path.id == SP_RASTER) {
            x = (((int64_t)(-SCAN_COUNTER_LIMIT) * (int64_t)scanSize) >> 31) + xo;
            y = (((int64_t)(-SCAN_COUNTER_LIMIT) * (int64_t)scanSize) >> 31) + yo;
        } else {
            sp_path(path, 0, x, y);
        }
        ScanPathCfg &c = path;
        c.xo = xo; c.yo = yo;
        sp_transform(c, x, y, 0);
        sx = (int32_t)x; sy = (int32_t)y;
    }

    // Ramp speed: the scan's own X speed (position units per tick), never faster.
    int32_t rampSpeed() const {
        int64_t v = (((int64_t)xStep * (int64_t)scanSize) >> 31) + 1;
        if (v < 1) v = 1;
        if (v > 65536) v = 65536;
        return (int32_t)v;
    }

    void resetScanCounters() {
        noInterrupts();
        pathTick       = 0;
        frameIndex     = 0;
        lineSeq        = 0;
        yResyncPending = false;
        accAdc = 0; accLog = 0;
        accValid = 0; accClip = 0; accLost = 0;
        xCount       = -SCAN_COUNTER_LIMIT;
        yCount       = -SCAN_COUNTER_LIMIT;
        dx            = 0;
        dy            = 0;
        xDir          = 1;          // both axes start climbing from -LIMIT
        yDir          = 1;
        xAcc          = 0;
        yAcc          = 0;
        sampleCounter = 0;
        pixelCounter  = 0;
        lineCounter   = 0;
        linePassCounter = 0;
        droppedLineFrames = 0;
        zAvg          = 0;
        eAvg          = 0;
        sigmaX        = 0;
        sigmaY        = 0;
        sigmaZ        = 0;
        fillData1     = true;
        sendData      = false;
        interrupts();
        updateStepSizes();
    }

    // XOFS/YOFS (FW 5.7 offset slew, F5): the rule is os_set in offset_slew_fw.hpp
    // (scanning -> the ISR slews; start ramp -> target moves; idle / RAMP 0 -> at once).
    // FW 5.8: an immediate jump of the applied offset while scanning (RAMP 0) flags the
    // line in progress 0x08, like a slew tick.
    void setOffset(int axis, int v) {
        noInterrupts();
        OffsetState s = {xo, yo, xoCmd, yoCmd, rampTx, rampTy};
        s = os_set(s, axis, v, scanningEnabled, rampEnabled, rampActive, rampThenScan);
        if (scanningEnabled && (s.xo != xo || s.yo != yo)) lineSlew = true;
        xo = s.xo; yo = s.yo; xoCmd = s.xoCmd; yoCmd = s.yoCmd;
        rampTx = s.rampTx; rampTy = s.rampTy;
        interrupts();
    }

    bool start_continuous_scan() {
        noInterrupts();
        // Audit A2: RUN while scanning (or ramping) first stops in place, like HALT;
        // resetting the counters under a live scan jumped X/Y to the start in one tick.
        // The ramp below then starts from where X/Y are now.
        scanningEnabled = false;
        rampThenScan    = false;
        rampActive      = false;
        stm_status.is_scanning = false;
        xo = xoCmd;                          // a slew cut short by HALT/RTRC/RUN ends here
        yo = yoCmd;
        lineSlew = false;
        lineClamp = false;
        lineMotor = false;
        interrupts();
        resetScanCounters();                 // also prepares the path (updateStepSizes)
        if (path.id != SP_RASTER &&
            (lineRepeat != 1 || sp_check(path, ticksPerFrame()) != 0)) {
            refuse("RUN ", "ERR path-geometry");
            return false;
        }
        if (!rampEnabled) {                  // FW 5.6: jump straight to the scan
            noInterrupts();
            rampActive              = false;
            scanningEnabled         = true;
            stm_status.is_scanning  = true;
            interrupts();
            return true;
        }
        // A6 (CR1): ramp from where X/Y are now to the first scan position at
        // the scan's own speed, then start from the reset counters.  FW 5.6
        // jumped there in one tick (a full-range step into a 158.7 Hz stage).
        int32_t sx, sy;
        scanStartPos(sx, sy);
        noInterrupts();
        x_pos        = ((int32_t)stm_status.dac_x - 32768) << SIGMA_SHIFT;
        y_pos        = ((int32_t)stm_status.dac_y - 32768) << SIGMA_SHIFT;
        sigmaX       = 0;
        sigmaY       = 0;
        rampTx       = sx;
        rampTy       = sy;
        rampV        = rampSpeed();
        rampThenScan = true;
        rampActive   = true;
        stm_status.is_scanning = true;       // running (ramp phase)
        interrupts();
        return true;
    }

    void stop_continuous_scan() {
        noInterrupts();
        scanningEnabled         = false;
        stm_status.is_scanning  = false;
        rampThenScan            = false;
        rampActive              = false;   // a start ramp in progress stops too
        xo                      = xoCmd;   // a slew in progress ends at the command
        yo                      = yoCmd;   // (used by the next RUN; X/Y do not move)
        // D62: X/Y stay exactly where they are, as in FW 5.2-5.6.  A HALT can follow
        // a crash or the clip guard (HALT then RTRC): any sideways move before the
        // retract would drag the tip across the surface.  The next RUN ramps from
        // here.  (Z stays under PI if pidEnabled.)
        interrupts();
    }

    // Engage the PI loop with bumpless transfer.
    // Returns false (and refuses to engage) if no setpoint has been programmed —
    // PI with setpointLog=0 would integrate at full rate until the tip retracts
    // to its stop, so we treat "no setpoint" as a safety abort.
    bool engage() {
        if (setpointLog == 0) {
            Serial.println("ENGA refused: no setpoint (use SETP first)");
            return false;
        }

        // Bumpless transfer: preload z_pos and iTermISR from the current
        // 16-bit DAC code so the first PI tick reproduces the present Z.
        int z_sync = (int)(((int64_t)stm_status.dac_z - 32768) << 4);
        if (z_sync >  MAX_Z_POS) z_sync =  MAX_Z_POS;
        if (z_sync < -MAX_Z_POS) z_sync = -MAX_Z_POS;

        noInterrupts();
        z_pos                       = z_sync;
        iTermISR                    = (int64_t)z_sync << 32;
        pidEnabled                  = true;
        stm_status.is_const_current = true;
        interrupts();
        return true;
    }

    void retract() {
        noInterrupts();
        pidEnabled                  = false;
        scanningEnabled             = false;
        rampActive                  = false;   // X/Y stay put
        rampThenScan                = false;
        xo                          = xoCmd;   // idle: applied = commanded
        yo                          = yoCmd;
        stm_status.is_const_current = false;
        stm_status.is_scanning      = false;
        interrupts();
        // Move Z to the fully retracted end (DAC 0, same as the GUI Z slider
        // pulled to "Away"). The old absolute 50000 sits near the approach
        // sweep's extended end, so RTRC moved the tip TOWARD the sample
        // whenever Z was below 50000 (F2, 2026-10-23).
        bool savedBlock = blockISRControl;
        blockISRControl = true;
        set_dac_z(0);
        noInterrupts();
        z_pos    = -MAX_Z_POS;                        // integrator matches the retracted Z
        iTermISR = (int64_t)z_pos << 32;
        interrupts();
        blockISRControl = savedBlock;
    }

    void setSetpoint(int sp) {
        if (sp > 32768) sp = 32768;          // logTable has 32769 entries
        if (sp < -32768) sp = -32768;
        setpointRaw = sp;
        noInterrupts();
        setpointLog = logTable[abs(sp)];
        interrupts();
    }

    // Convert legacy double gains (from PIDS command) to ISR integer gains.
    // Scaling: ISR z = (Kp*err + Ki*err*accumulation) >> 32.
    // A reasonable default scale maps to similar step sizes as the double PI.
    void setIsrGains(double kp, double ki) {
        noInterrupts();
        Kp_isr = (int)(kp * 65536.0);
        Ki_isr = (int)(ki * 65536.0);
        interrupts();
    }

    // Emit a completed line buffer over serial (called from loop()).
    // Phase 3: binary 'L' frame. Phase 2 ASCII path is commented below.
    void emitPendingLine() {
        if (!sendData) return;

        // A4 (CR3): claim the line BEFORE sending.  FW 5.6 cleared sendData
        // after the write, so a line completed during a slow USB write was
        // silently lost.  The just-filled buffer is the side NOT being filled.
        noInterrupts();
        int      side  = fillData1 ? 1 : 0;      // 0 = data1, 1 = data2
        uint16_t line  = pendingLineNumber;
        uint16_t ppl   = (uint16_t)pixelsPerLine;
        uint16_t seq0  = lineSeq;
        uint32_t tick  = bufTick[side];
        uint16_t seq   = bufSeq[side];
        uint16_t frame = bufFrame[side];
        uint8_t  flags = bufFlags[side];
        uint8_t  fmt   = lineFormat;
        sendData = false;
        interrupts();

        const uint8_t *buf = side == 0 ? data1 : data2;
        uint16_t crc = 0;
        if (fmt == 2) {
            crc = emitLineFrameV2Body(buf, side == 0 ? ext1 : ext2, line, ppl, tick, bootId,
                                      seq, frame, path.id, flags);
        } else {
            emitBinaryFrame(buf, line, ppl);
        }
        // A line completed while we were writing: the ISR has begun refilling
        // this buffer, so its tail may be from the next line (torn).
        bool torn = (lineSeq != seq0);
        if (torn) tornLines++;
        if (fmt == 2) {
            uint8_t st = torn ? 0x01 : 0x00;               // trailer status
            crc = crc16_update(crc, &st, 1);
            uint8_t t[4] = {st, (uint8_t)(crc >> 8), (uint8_t)(crc & 0xFF), 0x0A};
            Serial.write(t, sizeof(t));
        }
    }

    // =========================================================================
    // FW 5.7 — PDMP: commanded positions of the first n ticks of a frame,
    // computed off-line with the same code the ISR runs (raster: a local copy
    // of the step-1 counters).  For the PC to check against scan_paths.
    // =========================================================================
    void pathDump(long n, long frame) {
        if (n < 1) n = 1;
        if (n > 200000) n = 200000;
        static ScanPathCfg c;
        c = path;
        sp_prepare(c, ticksPerFrame(), scanSize, xo, yo);
        int64_t xc = -SCAN_COUNTER_LIMIT, yc = -SCAN_COUNTER_LIMIT;
        int xd = 1, yd = 1;
        int64_t xa = 0, ya = 0;
        int32_t xs = xStep, ys = yStep;
        int64_t xr = xRem, yr = yRem, xD = xDen, yD = yDen;
        Serial.print("PDMP BEGIN id="); Serial.print(c.id);
        Serial.print(" N=");            Serial.print((double)c.N, 0);
        Serial.print(" frame=");        Serial.println(frame);
        for (long k = 1; k <= n; k++) {
            int64_t x, y;
            if (c.id == SP_RASTER) {
                int64_t sx = xs; xa += xr; if (xa >= xD) { xa -= xD; sx++; }
                xc += xd * sx;
                if (xc >= SCAN_COUNTER_LIMIT) { xc = SCAN_COUNTER_LIMIT - (xc - SCAN_COUNTER_LIMIT); xd = -1; }
                else if (xc <= -SCAN_COUNTER_LIMIT) { xc = -SCAN_COUNTER_LIMIT + (-SCAN_COUNTER_LIMIT - xc); xd = 1; }
                int64_t sy = ys; ya += yr; if (ya >= yD) { ya -= yD; sy++; }
                yc += yd * sy;
                if (yc >= SCAN_COUNTER_LIMIT) { yc = SCAN_COUNTER_LIMIT - (yc - SCAN_COUNTER_LIMIT); yd = -1; }
                else if (yc <= -SCAN_COUNTER_LIMIT) { yc = -SCAN_COUNTER_LIMIT + (-SCAN_COUNTER_LIMIT - yc); yd = 1; }
                x = ((xc * (int64_t)scanSize) >> 31) + xo;
                y = ((yc * (int64_t)scanSize) >> 31) + yo;
            } else {
                sp_path(c, k, x, y);
            }
            sp_transform(c, x, y, (uint32_t)frame);
            Serial.print("PDMP "); Serial.print(k); Serial.print(' ');
            Serial.print((long)x); Serial.print(' '); Serial.println((long)y);
        }
        Serial.print("PDMP END "); Serial.println(n);
    }

    // =========================================================================
    // Phase 5 — raw ISR tap control (RAWD command)
    // =========================================================================

    void setRawDecim(int decim) {
        noInterrupts();
        rawDecim        = (decim <= 0) ? 0 : (unsigned int)decim;
        rawDecimCounter = 0;
        rawWriteIdx     = 0;
        rawWriteBlock   = 0;
        rawDroppedSamples = 0;
        for (unsigned int i = 0; i < RAW_N_BLOCKS; i++)
            rawBlocks[i].ready = false;
        interrupts();
        rawReadBlock = 0;
        rawSeq       = 0;
    }

    // Drain full raw blocks as binary 'R' frames (loop() context):
    //   'R' | u16 seq | u16 count | u32 t0_millis | u32 dropped_samples
    //   | count*10 bytes (i16 adc, i32 z, i32 err — big-endian, interleaved)
    //   | 0x0A
    void emitPendingRawBlocks() {
        while (rawBlocks[rawReadBlock].ready) {
            RawBlock &rb = rawBlocks[rawReadBlock];
            uint8_t h[13];
            h[0]  = 0x52;                                  // 'R'
            h[1]  = (uint8_t)((rawSeq >> 8) & 0xFF);
            h[2]  = (uint8_t)( rawSeq       & 0xFF);
            h[3]  = (uint8_t)((rb.count >> 8) & 0xFF);
            h[4]  = (uint8_t)( rb.count       & 0xFF);
            h[5]  = (uint8_t)((rb.t0 >> 24) & 0xFF);
            h[6]  = (uint8_t)((rb.t0 >> 16) & 0xFF);
            h[7]  = (uint8_t)((rb.t0 >>  8) & 0xFF);
            h[8]  = (uint8_t)( rb.t0        & 0xFF);
            uint32_t dropped = rawDroppedSamples;
            h[9]  = (uint8_t)((dropped >> 24) & 0xFF);
            h[10] = (uint8_t)((dropped >> 16) & 0xFF);
            h[11] = (uint8_t)((dropped >>  8) & 0xFF);
            h[12] = (uint8_t)( dropped        & 0xFF);
            Serial.write(h, sizeof(h));
            Serial.write(rb.data, (size_t)rb.count * 10);
            Serial.write(0x0A);
            rb.ready = false;                              // free for the ISR
            rawSeq++;
            rawReadBlock = (rawReadBlock + 1) % RAW_N_BLOCKS;
        }
    }

    // =========================================================================
    // Phase 5 — push-mode status streaming (STRM command)
    // The 9 Hz GSTS poll is PC-clocked; this pushes the same status tuple
    // unsolicited from loop() at up to 500 Hz so recordings aren't
    // poll-limited and status keeps flowing during continuous scans.
    // =========================================================================

    unsigned long streamIntervalUs = 0;   // 0 = streaming off
    elapsedMicros streamElapsed;

    void setStreamRate(int hz) {
        if (hz <= 0) { streamIntervalUs = 0; return; }
        if (hz > 500) hz = 500;
        streamIntervalUs = 1000000UL / (unsigned long)hz;
        streamElapsed = 0;
    }

    void emitStatusStream() {
        if (streamIntervalUs == 0) return;
        // Legacy paths (SCST/IV/noise/approach plunge) own the serial line
        // and SPI while blockISRControl is set — stay silent then, so their
        // ASCII replies aren't interleaved with binary frames.
        if (blockISRControl) return;
        if (streamElapsed < streamIntervalUs) return;
        // Drift-free pacing; resync if we fell far behind (USB stall).
        streamElapsed -= streamIntervalUs;
        if (streamElapsed > 10 * streamIntervalUs) streamElapsed = 0;

        uint8_t flags = (stm_status.is_approaching   ? 0x01 : 0)
                      | (stm_status.is_const_current ? 0x02 : 0)
                      | (stm_status.is_scanning      ? 0x04 : 0);
        emitStatusFrame(stm_status.time_millis,
                        (int16_t)stm_status.adc,
                        (uint16_t)stm_status.dac_z,
                        (uint16_t)stm_status.bias,
                        (int32_t)stm_status.steps,
                        flags);
    }

    // =========================================================================
    // Phase 4 — Lock-in dI/dV
    // Modulates bias at freq_hz, demodulates synchronously, returns (X, Y).
    // =========================================================================
    void lock_in_didv(int bias_center, int bias_amp_lsb,
                      int freq_hz, int n_periods) {
        // Bounds-check inputs to avoid divide-by-zero / overflow.
        if (freq_hz       <= 0) freq_hz       = 1000;
        if (bias_settle_uS <= 0) bias_settle_uS = 10;
        if (n_periods     <= 0) n_periods     = 1;

        bool savedBlock = blockISRControl;
        blockISRControl = true;

        // Steps per period: sample-rate / modulation-rate.
        int sample_rate_hz = 1000000 / bias_settle_uS;   // safe: settle > 0
        int steps_per_period = sample_rate_hz / freq_hz;
        if (steps_per_period < 2) steps_per_period = 2;

        // Use int32_t to avoid int16_t overflow when n_periods * spp > 32767.
        int32_t total_points = (int32_t)n_periods * (int32_t)steps_per_period;

        int64_t sumX = 0, sumY = 0;
        int saved_bias = stm_status.bias;

        for (int32_t pt = 0; pt < total_points; pt++) {
            // Sine-wave bias modulation (integer approximation)
            // Phase angle: 2*pi*pt / steps_per_period
            // sin ~ (pt % steps_per_period < steps_per_period/2) ? +1 : -1 (square wave)
            int half = steps_per_period / 2;
            int phase_pos = pt % steps_per_period;
            int mod = (phase_pos < half) ? bias_amp_lsb : -bias_amp_lsb;
            set_dac_bias(bias_center + mod);
            delayMicroseconds(bias_settle_uS);

            int adc = read_adc_raw();

            // Demodulate: reference is square wave ±1
            int ref = (phase_pos < half) ? 1 : -1;
            sumX += (int64_t)adc * ref;   // in-phase
            // Quadrature: 90° shifted
            int q_pos = (phase_pos + steps_per_period / 4) % steps_per_period;
            int qref = (q_pos < half) ? 1 : -1;
            sumY += (int64_t)adc * qref;

            // Emit one 'M' frame per period boundary
            if (phase_pos == steps_per_period - 1) {
                int32_t X = (int32_t)(sumX / steps_per_period);
                int32_t Y = (int32_t)(sumY / steps_per_period);
                emitLockInFrame((uint16_t)(pt / steps_per_period),
                                (int32_t)bias_center, X, Y);
                sumX = 0;
                sumY = 0;
            }
        }

        set_dac_bias(saved_bias);
        blockISRControl = savedBlock;
    }

    // =========================================================================
    // Motor control
    // =========================================================================

    void setMotorDirection(int dir) { MotorDirection = dir; }

    void move_motor(int steps) {
        steps = steps * MotorDirection;
        stepper_motor.step(steps);
        stm_status.steps     = stepper_motor.get_total_steps();
        stm_status.time_millis = millis();
        //stepper_motor.disable();
    }

    // FW 5.9: MTMV.  Queue the steps and return at once; serviceMotor() takes them.
    // Further MTMV while moving add to the queue (the net move is the same as the old
    // one-after-another execution).
    void queue_motor(int steps) { motorPending += (long)steps * MotorDirection; }

    bool motorBusy() const { return motorPending != 0; }

    // Called from loop(): at most one step per call, and only when the step interval
    // has passed, so it never waits.
    void serviceMotor() {
        if (motorPending == 0) return;
        int dir = motorPending > 0 ? 1 : -1;
        if (!stepper_motor.stepIfDue(dir)) return;
        motorPending -= dir;
        stm_status.steps       = stepper_motor.get_total_steps();
        stm_status.time_millis = millis();
        if (scanningEnabled) lineMotor = true;
        if (motorPending == 0 && motorOffWhenDone) {
            motorOffWhenDone = false;
            stepper_motor.disable();
        }
    }

    // MTOF during a queued move takes effect when the move ends (cutting the coils
    // mid-move would lose the remaining steps).
    void motoroff() {
        if (motorPending != 0) motorOffWhenDone = true;
        else stepper_motor.disable();
    }

    // =========================================================================
    // Reset
    // =========================================================================

    void reset() {
        bool wasRunning = _controlLoopRunning;
        if (wasRunning) stopControlLoop();

        stepper_motor.setSpeed(2);
        stepper_motor.reset();
        motorPending = 0;                    // FW 5.9: a reset drops any queued steps
        motorOffWhenDone = false;
        dac_x.reset();
        dac_y.reset();
        dac_z.reset();
        dac_bias.reset();
        stm_status = STMStatus();

        // Boot to NEUTRAL defaults instead of the DAC rails (operator
        // 2026-07-15): 0 counts = an arbitrary rail (+3 V bias / -5 V X,Y).
        // Bias +40 mV (operator 2026-10-30): a 0 V default let an approach
        // run with dead bias right after a flash (2026-10-29, 11,582 steps
        // into contact); power-on and RSET both land here.  Centered X/Y.
        // Z is DELIBERATELY LEFT RETRACTED (dac_z.reset) — it is the crash
        // axis; the tip may be near the surface at boot, so never auto-
        // extend it to mid-range.
        set_dac_bias(BIAS_DEFAULT_DAC);
        set_dac_x(32768);      // centered
        set_dac_y(32768);

        scanningEnabled = false;
        pidEnabled      = false;
        blockISRControl = false;
        // Audit A1: a RUN ramp in progress must not survive the reset (it stepped X/Y
        // from centre back to the old ramp position and started a scan on arrival).
        rampActive      = false;
        rampThenScan    = false;
        lineSlew        = false;
        lineClamp       = false;
        lineMotor       = false;
        xo = xoCmd;
        yo = yoCmd;
        x_pos = 0;                           // = DAC 32768, where X/Y were just set
        y_pos = 0;
        sigmaX = 0;
        sigmaY = 0;

        ltc2326.convert();

        if (wasRunning && _controlCallback) startControlLoop(_controlCallback);
    }

    // =========================================================================
    // DAC writes — guarded so ISR cannot preempt a main-thread SPI transaction
    // =========================================================================

    void set_dac_z(int value) {
        noInterrupts();
        dac_z.write(CMD_WR_UPDATE_DAC_REG, value);
        interrupts();
        stm_status.dac_z   = value;
        stm_status.time_millis = millis();
    }
    void set_dac_x(int value) {
        if (value < 0) value = 0;           // audit A17: status = what the DAC got (the
        if (value > 65535) value = 65535;   // RUN ramp starts from this readback)
        noInterrupts();
        dac_x.write(CMD_WR_UPDATE_DAC_REG, value);
        interrupts();
        stm_status.dac_x   = value;
        stm_status.time_millis = millis();
    }
    void set_dac_y(int value) {
        if (value < 0) value = 0;           // audit A17: status = what the DAC got (the
        if (value > 65535) value = 65535;   // RUN ramp starts from this readback)
        noInterrupts();
        dac_y.write(CMD_WR_UPDATE_DAC_REG, value);
        interrupts();
        stm_status.dac_y   = value;
        stm_status.time_millis = millis();
    }
    void set_dac_bias(int value) {
        noInterrupts();
        dac_bias.write(CMD_WR_UPDATE_DAC_REG, value);
        interrupts();
        stm_status.bias    = value;
        stm_status.time_millis = millis();
    }

    // =========================================================================
    // ADC — safe to call when blockISRControl = true (ISR won't contest SPI1)
    // =========================================================================

    int read_adc_raw() {
        int start_time = millis();
        while (ltc2326.busy() && millis() - start_time <= 1) {}
        int val = ltc2326.read();
        _add_adc_value(val);
        ltc2326.convert();
        return val;
    }
    int read_adc() {
        read_adc_raw();
        return _get_adc_avg();
    }
    void update() {
        int adc_val = read_adc_raw();
        stm_status.adc     = adc_val;
        stm_status.time_millis = millis();
    }

    STMStatus get_status() { return stm_status; }

    // =========================================================================
    // Approach
    // =========================================================================

    Approach_Config approach_config = Approach_Config();

    void start_approach(int target_adc, int max_motor_steps, int step_interval) {
        // FW 5.9: steps still queued (MTMV) are taken before the approach starts (loop()).
        approach_config.max_steps    = stepper_motor.get_total_steps() + (int)motorPending + max_motor_steps;
        approach_config.step_interval = step_interval;
        approach_config.target_dac   = target_adc;
        stm_status.is_approaching    = true;
    }

    bool approach() {
        int adc_val;
        if (!stm_status.is_approaching) return false;

        bool savedBlock = blockISRControl;
        blockISRControl = true;

        set_dac_z(10000);
        delayMicroseconds(piezo_z_settle_uS);

        if (stepper_motor.get_total_steps() < approach_config.max_steps) {
            move_motor(approach_config.step_interval);
            delay(2);
            for (int z_value = 10000; z_value <= 50000; z_value += 100) {
                set_dac_z(z_value);
                delayMicroseconds(piezo_z_settle_uS);
                update();
                adc_val = read_adc();
                if (adc_val > approach_config.target_dac ||
                    adc_val < -approach_config.target_dac) {
                    Serial.println("Approached!");
                    Serial.println(stm_status.adc);
                    stm_status.is_approaching = false;
                    stepper_motor.disable();
                    _syncZPos();
                    blockISRControl = savedBlock;
                    return true;
                }
            }
            for (int z_value = 50000; z_value > 10000; z_value -= 100) {
                set_dac_z(z_value);
                delayMicroseconds(piezo_z_settle_uS);
                update();
            }
            set_dac_z(10000);
            delayMicroseconds(piezo_z_settle_uS);
        } else {
            stm_status.is_approaching = false;
            // De-energize the coils on this exit path too — leaving holding
            // current flowing after a failed approach is heat + magnetic
            // noise at the tip (bench issue 2026-07-09; the hit path already
            // disables via stepper_motor.disable()).
            stepper_motor.disable();
            blockISRControl = savedBlock;
            return false;
        }

        blockISRControl = savedBlock;
        return false;
    }

    // =========================================================================
    // Legacy const-current (CCON/CCOF) — used by SCST scan loop
    // =========================================================================

    void turn_on_const_current(int target_adc) {
        this->adc_set_value = target_adc;
        double log_val = static_cast<double>(logTable[abs(target_adc)]);
        double z_val   = static_cast<double>(stm_status.dac_z);

        // Sync ISR integer PI setpoint & pre-load iTerm for bumpless transfer
        int z_sync = (int)(((int64_t)stm_status.dac_z - 32768) << 4);
        if (z_sync >  MAX_Z_POS) z_sync =  MAX_Z_POS;
        if (z_sync < -MAX_Z_POS) z_sync = -MAX_Z_POS;

        noInterrupts();
        this->adc_set_value_log  = log_val;
        this->dac_z_control_value = z_val;
        this->pTerm              = 0.0;
        this->iTerm              = 0.0;
        this->setpointLog        = logTable[abs(target_adc)];
        this->z_pos              = z_sync;
        this->iTermISR           = (int64_t)z_sync << 32;
        this->pidEnabled         = true;
        this->stm_status.is_const_current = true;
        interrupts();
    }

    // Legacy double-precision PI — called from start_scan() when blockISRControl = true
    int control_current(int adc_value) {
        this->adc_real_value_log = static_cast<double>(logTable[abs(adc_value)]);
        double error = this->adc_set_value_log - this->adc_real_value_log;
        pTerm  = Kp * error;
        iTerm += Ki * error;
        iTerm  = clamp_value(iTerm, -32768, 32768);
        int z  = static_cast<int>(pTerm + iTerm) + 32768;
        if (z > 50000) z = 50000;
        if (z < 10000) z = 10000;
        this->set_dac_z(z);
        return static_cast<int>(error);
    }

    void turn_off_const_current() {
        noInterrupts();
        this->stm_status.is_const_current = false;
        this->pidEnabled = false;
        interrupts();
    }

    // =========================================================================
    // Spectroscopy
    // =========================================================================

    void generate_iv_curve(int bias_start, int bias_end, int bias_step) {
        bool savedBlock = blockISRControl;
        blockISRControl = true;

        int i = 0;
        int init_bias = stm_status.bias;
        for (int bias = bias_start; bias < bias_end; bias += bias_step) {
            if (i >= 1000) break;
            set_dac_bias(bias);
            delayMicroseconds(bias_settle_uS);
            int adc = read_adc();
            iv_adc[i]  = adc;
            iv_bias[i] = bias;
            i++;
        }
        iv_N = i;
        set_dac_bias(init_bias);

        blockISRControl = savedBlock;
    }

    void send_iv_curve() {
        Serial.print("IV,");
        for (int i = 0; i < iv_N; ++i) {
            Serial.print(iv_bias[i]);
            Serial.print(",");
            Serial.print(iv_adc[i]);
            if (i < iv_N - 1) Serial.print(",");
        }
        Serial.print("\r\n");
    }

    void generate_iv_didv_curve(int bias_start, int bias_end, int bias_step) {
        bool savedBlock = blockISRControl;
        blockISRControl = true;

        int i = 0;
        int init_bias = stm_status.bias;

        for (int bias = bias_start; bias <= bias_end; bias += bias_step) {
            if (i >= 1000) break;
            set_dac_bias(bias);
            delayMicroseconds(bias_settle_uS);
            int adc = read_adc();
            iv_bias[i] = bias;
            iv_adc[i]  = adc;
            i++;
        }
        iv_N = i;

        for (int j = 1; j < iv_N - 1; j++) {
            int dI = iv_adc[j+1] - iv_adc[j-1];
            int dV = iv_bias[j+1] - iv_bias[j-1];
            di_adc[j] = (dV != 0) ? dI / dV : 0;
            di_z[j]   = iv_bias[j];
        }
        if (iv_N > 1) {
            di_adc[0]      = (iv_adc[1] - iv_adc[0]) / (iv_bias[1] - iv_bias[0]);
            di_adc[iv_N-1] = (iv_adc[iv_N-1] - iv_adc[iv_N-2]) /
                              (iv_bias[iv_N-1] - iv_bias[iv_N-2]);
        }
        di_N = iv_N;
        set_dac_bias(init_bias);

        blockISRControl = savedBlock;
    }

    void send_iv_didv_curve() {
        Serial.print("IVD,");
        Serial.print(iv_N);
        Serial.print(",");
        for (int i = 0; i < iv_N; i++) {
            Serial.print(iv_bias[i]);
            Serial.print(",");
            Serial.print(iv_adc[i]);
            Serial.print(",");
            Serial.print(di_adc[i]);
            if (i < iv_N - 1) Serial.print(",");
        }
        Serial.print("\r\n");
    }

    void generate_dIdZ_curve(int z_start, int z_end, int z_step) {
        bool savedBlock = blockISRControl;
        blockISRControl = true;

        int i = 0;
        const int delta_z = 100;

        for (int z = z_start; z < z_end; z += z_step) {
            if (i >= 1000) break;
            set_dac_z(z + delta_z);
            delayMicroseconds(piezo_z_settle_uS);
            int I_plus = read_adc();
            set_dac_z(z - delta_z);
            delayMicroseconds(piezo_z_settle_uS);
            int I_minus = read_adc();
            set_dac_z(z);
            delayMicroseconds(piezo_z_settle_uS);
            di_z[i]   = z;
            di_adc[i] = (I_plus - I_minus) / (2 * delta_z);
            i++;
        }
        di_N = i;

        blockISRControl = savedBlock;
    }

    void send_dIdZ_curve() {
        Serial.print("DI,");
        for (int i = 0; i < di_N; ++i) {
            Serial.print(di_z[i]);
            Serial.print(",");
            Serial.print(di_adc[i]);
            if (i < di_N - 1) Serial.print(",");
        }
        Serial.print("\r\n");
    }

    void start_grid_spectroscopy(int x_start, int x_end, int x_res,
                                  int y_start, int y_end, int y_res,
                                  int bias_start, int bias_end, int bias_points,
                                  uint8_t mode) {
        bool savedBlock = blockISRControl;
        blockISRControl = true;

        bool feedback_was = stm_status.is_const_current;
        int  saved_sp     = adc_set_value;
        turn_off_const_current();

        uint32_t x_step    = (x_end - x_start) / (x_res - 1);
        uint32_t y_step    = (y_end - y_start) / (y_res - 1);
        uint32_t bias_step = (bias_end - bias_start) / (bias_points - 1);

        for (int y = 0; y < y_res; y++) {
            set_dac_y(y_start + y * y_step);
            delayMicroseconds(piezo_y_settle_uS);
            // FW 5.5: ANY incoming serial byte aborts the grid dump.  A
            // GUI crash mid-receive used to leave the firmware streaming
            // binary until power cycle (2026-07-30) — now the reconnecting
            // host's first command ends it (byte is consumed here; the
            // command itself is sacrificed to the abort).
            if (Serial.available()) {
                while (Serial.available()) Serial.read();
                Serial.println("GSPC ABORTED (serial byte received)");
                break;
            }
            for (int x = 0; x < x_res; x++) {
                set_dac_x(x_start + x * x_step);
                delayMicroseconds(piezo_x_settle_uS);

                Serial.write('P'); Serial.write('X');
                Serial.write((uint8_t *)&x, 2);
                Serial.write((uint8_t *)&y, 2);
                Serial.write((uint8_t *)&bias_points, 2);
                Serial.write(mode);

                uint16_t prev_adc = 0;
                for (int i = 0; i < bias_points; i++) {
                    set_dac_bias(bias_start + i * bias_step);
                    delayMicroseconds(bias_settle_uS);
                    uint16_t adc = (uint16_t)read_adc();
                    if (mode == 0) {
                        Serial.write((uint8_t *)&adc, 2);
                    } else {
                        uint16_t didv = (i > 0) ? (adc - prev_adc) : 0;
                        prev_adc = adc;
                        Serial.write((uint8_t *)&didv, 2);
                    }
                }
            }
        }
        if (feedback_was) turn_on_const_current(saved_sp);

        blockISRControl = savedBlock;
    }

    // =========================================================================
    // Legacy one-shot scan (SCST) — unchanged from v1 semantics
    // =========================================================================

    void noise_scan(int x_resolution, int y_resolution,
                    int sample_per_pixel, int usDelay) {
        bool savedBlock = blockISRControl;
        blockISRControl = true;

        x_resolution   = 256; y_resolution   = 256;
        sample_per_pixel = 10; usDelay = 10;

        for (int x_i = 0; x_i < x_resolution; ++x_i) {
            delayMicroseconds(usDelay);
            int sample_count = 0, err_sum = 0;
            for (int y_i = 0; y_i < y_resolution * sample_per_pixel; ++y_i) {
                delayMicroseconds(usDelay);
                int adc_value = read_adc_raw();
                if (stm_status.is_const_current) adc_value = control_current(adc_value);
                err_sum += adc_value;
                sample_count++;
                if (sample_count == sample_per_pixel) {
                    scan_image_noise[y_i / sample_per_pixel] = err_sum / sample_per_pixel;
                    sample_count = 0; err_sum = 0;
                }
            }
            send_scan_line("N", x_i, scan_image_noise, y_resolution);
            for (int y_i = y_resolution * sample_per_pixel - 1; y_i >= 0; --y_i) {
                delayMicroseconds(usDelay);
                if (stm_status.is_const_current) control_current(read_adc_raw());
            }
        }
        Serial.println("D");

        blockISRControl = savedBlock;
    }

    void start_scan(int x_start, int x_end, int x_resolution,
                    int y_start, int y_end, int y_resolution,
                    int sample_per_pixel) {
        bool savedBlock = blockISRControl;
        blockISRControl = true;

        move_to(x_start, y_start);
        double x_step = 1.0f * (x_end - x_start) / x_resolution;
        double y_step = 1.0f * (y_end - y_start) / y_resolution / sample_per_pixel;

        for (int x_i = 0; x_i < x_resolution; ++x_i) {
            set_dac_x((int)(x_start + x_i * x_step));
            delayMicroseconds(piezo_x_settle_uS);
            int sample_count = 0, err_sum = 0, dacz_sum = 0;
            for (int y_i = 0; y_i < y_resolution * sample_per_pixel; ++y_i) {
                set_dac_y((int)(y_start + y_i * y_step));
                delayMicroseconds(piezo_y_settle_uS);
                int adc_value = read_adc_raw();
                if (stm_status.is_const_current) adc_value = control_current(adc_value);
                err_sum  += adc_value;
                dacz_sum += stm_status.dac_z;
                sample_count++;
                if (sample_count == sample_per_pixel) {
                    scan_image_adc[y_i / sample_per_pixel] = err_sum  / sample_per_pixel;
                    scan_image_z[y_i / sample_per_pixel]   = dacz_sum / sample_per_pixel;
                    sample_count = 0; err_sum = 0; dacz_sum = 0;
                }
            }
            send_scan_line("A", x_i, scan_image_adc, y_resolution);
            send_scan_line("Z", x_i, scan_image_z,   y_resolution);
            for (int y_i = y_resolution * sample_per_pixel - 1; y_i >= 0; --y_i) {
                set_dac_y((int)(y_start + y_i * y_step));
                delayMicroseconds(piezo_y_settle_uS);
                if (stm_status.is_const_current) control_current(read_adc_raw());
            }
        }
        Serial.println("D");

        // Sync z_pos with final scan DAC value for smooth ISR handoff
        _syncZPos();
        blockISRControl = savedBlock;
    }

    void send_scan_line(String prefix, int x_i, int *data, int num_points) {
        Serial.print(prefix);
        Serial.printf(",%d,", x_i);
        for (int i = 0; i < num_points; ++i) {
            Serial.print(data[i]);
            if (i < num_points - 1) Serial.print(",");
        }
        Serial.print("\r\n");
    }

    void move_to(int target_x, int target_y) {
        while (target_x != stm_status.dac_x) {
            if (stm_status.is_const_current) control_current(read_adc_raw());
            int diff = target_x - stm_status.dac_x;
            if (abs(diff) < MOVE_SPEED) set_dac_x(target_x);
            else set_dac_x(stm_status.dac_x + ((diff > 0) ? MOVE_SPEED : -MOVE_SPEED));
        }
        while (target_y != stm_status.dac_y) {
            if (stm_status.is_const_current) control_current(read_adc_raw());
            int diff = target_y - stm_status.dac_y;
            if (abs(diff) < MOVE_SPEED) set_dac_y(target_y);
            else set_dac_y(stm_status.dac_y + ((diff > 0) ? MOVE_SPEED : -MOVE_SPEED));
        }
    }

    void test_piezo() {
        bool savedBlock = blockISRControl;
        blockISRControl = true;
        for (int i = 0; i < 500; i++) { set_dac_z(50000); delayMicroseconds(500); set_dac_z(0); delayMicroseconds(500); }
        delay(1000);
        for (int i = 0; i < 500; i++) { set_dac_x(50000); delayMicroseconds(500); set_dac_x(0); delayMicroseconds(500); }
        delay(1000);
        for (int i = 0; i < 500; i++) { set_dac_y(50000); delayMicroseconds(500); set_dac_y(0); delayMicroseconds(500); }
        blockISRControl = savedBlock;
    }

    STMStatus stm_status = STMStatus();

private:
    AD5761 dac_x    = AD5761(DAC_1, 0b0000000000000101);  // ±5 V
    AD5761 dac_y    = AD5761(DAC_2, 0b0000000000000101);  // ±5 V
    AD5761 dac_z    = AD5761(DAC_3, 0b0000000000000000);  // ±10 V
    AD5761 dac_bias = AD5761(DAC_4, 0b0000000000000101);  // ±5 V

    LTC2326_16 ltc2326 = LTC2326_16(CS_ADC, CNV, BUSY);

    int _adc_buffer[5];
    int _current_index = 0;
    int _adc_sum = 0;
    void _add_adc_value(int value) {
        _current_index = (_current_index + 1) % 5;
        _adc_sum -= _adc_buffer[_current_index];
        _adc_buffer[_current_index] = value;
        _adc_sum += value;
    }
    int _get_adc_avg() { return static_cast<int>(_adc_sum / 5.0); }

    void (*_controlCallback)() = nullptr;
    bool _controlLoopRunning   = false;

    // Sync ISR z_pos from the current 16-bit DAC code for bumpless transfer
    void _syncZPos() {
        if (!pidEnabled) return;
        int z_sync = (int)(((int64_t)stm_status.dac_z - 32768) << 4);
        if (z_sync >  MAX_Z_POS) z_sync =  MAX_Z_POS;
        if (z_sync < -MAX_Z_POS) z_sync = -MAX_Z_POS;
        noInterrupts();
        z_pos    = z_sync;
        iTermISR = (int64_t)z_sync << 32;
        interrupts();
    }
};

#endif // STM_FIRMWARE_H
