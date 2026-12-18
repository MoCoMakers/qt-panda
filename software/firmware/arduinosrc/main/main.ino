#include <Arduino.h>
#include <SPI.h>
#include "stm_firmware.hpp"
#include <Entropy.h>
#include <ctype.h>
#include <stdlib.h>

#define CMD_LENGTH 4
STM stm = STM();

// ISR wrapper — called by IntervalTimer every control_dt_us microseconds.
void controlISR() { stm.controlTick(); }

// ============================================================================
// Argument source (FW 5.7, A9).  PROT 1 (default): the FW 5.6 wire format —
// 4-char command, arguments read with Serial.parseInt/parseFloat.  PROT 2:
// newline-terminated lines; arguments parsed from the received line with the
// same skipping rules, and every command answers "OK <cmd>" or "ERR ...".
// ============================================================================

static char        g_line[192];
static int         g_lineLen = 0;
static const char *g_argp    = g_line;
static bool        g_known   = true;

long argInt() {
    if (stm.protMode != 2) return Serial.parseInt();
    while (*g_argp && !(isdigit((unsigned char)*g_argp) || *g_argp == '-')) g_argp++;
    char *end;
    long v = strtol(g_argp, &end, 10);
    if (end == g_argp) {                 // a bare '-': consume it, like Stream::parseInt (F6)
        if (*g_argp) g_argp++;
        return 0;
    }
    g_argp = end;
    return v;
}

float argFloat() {
    if (stm.protMode != 2) return Serial.parseFloat();
    while (*g_argp && !(isdigit((unsigned char)*g_argp) || *g_argp == '-' || *g_argp == '.')) g_argp++;
    char *end;
    double v = strtod(g_argp, &end);
    if (end == g_argp) {                 // a bare '-' or '.': consume it, like parseFloat
        if (*g_argp) g_argp++;
        return 0.0f;
    }
    g_argp = end;
    return (float)v;
}

// FW 5.8: the compile time as one token, yyyy-mm-dd_hh:mm:ss, from __DATE__
// ("Mmm dd yyyy", day space-padded) and __TIME__ ("hh:mm:ss"), so VERS names the
// flashed build without spaces.  It sits before " CAPS:" in the reply: the PC
// splits on "CAPS:" and then ",", so the capability names stay clean.
static const char *fwBuildStamp() {
    static char s[32] = "";
    if (s[0]) return s;
    static const char months[] = "JanFebMarAprMayJunJulAugSepOctNovDec";
    const char *d = __DATE__;
    int m = 0;
    for (int i = 0; i < 12; i++)
        if (d[0] == months[3 * i] && d[1] == months[3 * i + 1] && d[2] == months[3 * i + 2]) {
            m = i + 1;
            break;
        }
    snprintf(s, sizeof(s), "%.4s-%02d-%c%c_%.8s", d + 7, m, d[4] == ' ' ? '0' : d[4], d[5], __TIME__);
    return s;
}

// ============================================================================
// Serial command dispatcher
// ============================================================================

void serialCommandBody(String command, STM &stm);
void reportConfig(const String &command, STM &stm);

// D65: every command goes through here.  With CFGR 1, a command that runs while
// X/Y are busy (scan or ramp), or that starts them (RUN), is followed by one CFG
// line: the firmware's own state after it, stamped with the tick it took effect
// on.  The recording keeps these as the reference settings (the GUI's values
// are its intent).  Only while busy: the PC's scan reader owns the port then,
// so the line cannot desync the GSTS poll.  HALT/STOP/GSTS and queries never
// report.
void serialCommand(String command, STM &stm)
{
    if (command.length() != CMD_LENGTH) return;
    for (int i = 0; i < CMD_LENGTH; i++) stm.curCmd[i] = command[i];
    stm.cmdErr = false;
    bool busyBefore = stm.xyBusy();
    serialCommandBody(command, stm);
    if (!stm.cfgReport || !g_known) return;
    if (command == "HALT" || command == "STOP" || command == "GSTS" || command == "DIAG"
        || command == "RATE" || command == "VERS" || command == "PDMP" || command == "CFGR") return;
    if (busyBefore || stm.xyBusy()) reportConfig(command, stm);
}

void reportConfig(const String &command, STM &stm)
{
    noInterrupts();                          // one consistent snapshot
    uint32_t t    = stm.tickCount;
    bool     scan = stm.scanningEnabled, ramp = stm.rampActive, cc = stm.pidEnabled;
    int      xo = stm.xo, yo = stm.yo, xoc = stm.xoCmd, yoc = stm.yoCmd;
    unsigned int spp = stm.samplesPerPixel, ppl = stm.pixelsPerLine, lrpt = stm.lineRepeat;
    int      size = stm.scanSize;
    interrupts();
    Serial.print("CFG cmd=");   Serial.print(command);
    Serial.print(" ok=");       Serial.print(stm.cmdErr ? 0 : 1);
    Serial.print(" t=");        Serial.print(t);
    Serial.print(" boot=");     Serial.print(stm.bootId);
    Serial.print(" scan=");     Serial.print(scan ? 1 : 0);
    Serial.print(" ramping=");  Serial.print(ramp ? 1 : 0);
    Serial.print(" cc=");       Serial.print(cc ? 1 : 0);
    Serial.print(" size=");     Serial.print(size);
    Serial.print(" ppl=");      Serial.print(ppl);
    Serial.print(" spp=");      Serial.print(spp);
    Serial.print(" lrpt=");     Serial.print(lrpt);
    Serial.print(" lrat_c=");   Serial.print((long)lroundf(stm.lineRate * 100.0f));
    Serial.print(" sppx=");     Serial.print(stm.sppOverride);
    Serial.print(" sppr=");     Serial.print(stm.sppRound);
    Serial.print(" dt_us=");    Serial.print(stm.control_dt_us);
    Serial.print(" xo=");       Serial.print(xo);
    Serial.print(" yo=");       Serial.print(yo);
    Serial.print(" xoc=");      Serial.print(xoc);
    Serial.print(" yoc=");      Serial.print(yoc);
    Serial.print(" path=");     Serial.print(stm.path.id);
    Serial.print(" p=");        Serial.print(stm.path.p[0]); Serial.print(',');
    Serial.print(stm.path.p[1]); Serial.print(','); Serial.print(stm.path.p[2]);
    Serial.print(',');          Serial.print(stm.path.p[3]);
    Serial.print(" cos=");      Serial.print(stm.path.cosQ);
    Serial.print(" sin=");      Serial.print(stm.path.sinQ);
    Serial.print(" seq=");      Serial.print(stm.path.seq);
    Serial.print(" ramp=");     Serial.print(stm.rampEnabled ? 1 : 0);
    Serial.print(" lfmt=");     Serial.print(stm.lineFormat);
    Serial.print(" setp=");     Serial.print(stm.setpointRaw);
    Serial.print(" kp=");       Serial.print(stm.Kp, 9);
    Serial.print(" ki=");       Serial.print(stm.Ki, 9);
    Serial.print(" invz=");     Serial.print(stm.invertZ ? 1 : 0);
    Serial.print(" vthr=");     Serial.print(stm.vthrLo); Serial.print(','); Serial.print(stm.vthrHi);
    Serial.print(" vofs=");     Serial.print(stm.adcOffset);
    Serial.print(" dacx=");     Serial.print(stm.stm_status.dac_x);
    Serial.print(" dacy=");     Serial.print(stm.stm_status.dac_y);
    Serial.print(" dacz=");     Serial.print(stm.stm_status.dac_z);
    Serial.print(" bias=");     Serial.print(stm.stm_status.bias);
    Serial.print(" prot=");     Serial.println(stm.protMode);
}

void serialCommandBody(String command, STM &stm)
{
    g_known = true;

    // ---- Reset ---------------------------------------------------------------
    if (command == "RSET") {
        stm.reset();
    }
    // ---- Bias ----------------------------------------------------------------
    else if (command == "BIAS") {
        int value = argInt();
        stm.set_dac_bias(value);
    }
    // ---- Stepper motor -------------------------------------------------------
    else if (command == "MTMV") {
        int value = argInt();
        stm.queue_motor(value);              // FW 5.9: non-blocking (loop() steps it)
    }
    else if (command == "MTOF") {
        stm.motoroff();
    }
    else if (command == "MTDR") {
        int direction = argInt();
        stm.setMotorDirection(direction);
    }
    // ---- DAC direct writes ---------------------------------------------------
    // A5 (F9, FW 5.7): refused while the scan (or a RUN/HALT ramp) owns X/Y,
    // and DACZ while the PI loop owns Z.  The argument is always consumed.
    // PROT 1 stays silent (an unsolicited line would desync the GSTS poll);
    // the refusal is counted in DIAG.  PROT 2 answers "ERR busy <cmd>".
    else if (command == "DACX") {
        int value = argInt();
        if (stm.xyBusy()) stm.refuse("DACX", "ERR busy");
        else stm.set_dac_x(value);
    }
    else if (command == "DACY") {
        int value = argInt();
        if (stm.xyBusy()) stm.refuse("DACY", "ERR busy");
        else stm.set_dac_y(value);
    }
    else if (command == "DACZ") {
        int value = argInt();
        if (stm.pidEnabled) stm.refuse("DACZ", "ERR busy");
        else stm.set_dac_z(value);
    }
    // ---- ADC read ------------------------------------------------------------
    else if (command == "ADCR") {
        // Block the ISR while we own SPI1; the ISR's adc.read()/convert()
        // would otherwise race with read_adc()'s SPI traffic.
        bool savedBlock = stm.blockISRControl;
        stm.blockISRControl = true;
        int val = stm.read_adc();
        stm.blockISRControl = savedBlock;
        Serial.println(val);
    }
    // ---- Status --------------------------------------------------------------
    else if (command == "GSTS") {
        char buffer[100];
        stm.get_status().to_char(buffer);
        Serial.println(buffer);
    }
    // ---- Approach ------------------------------------------------------------
    else if (command == "APRH") {
        int adc_target = argInt();
        int steps      = argInt();
        stm.start_approach(adc_target, 10000, steps);
    }
    // ---- IV / dIdV -----------------------------------------------------------
    else if (command == "IVME") {
        int bias_start = argInt();
        int bias_end   = argInt();
        int bias_step  = argInt();
        stm.generate_iv_didv_curve(bias_start, bias_end, bias_step);
    }
    else if (command == "IVGE") {
        stm.send_iv_didv_curve();
    }
    // ---- dIdZ ----------------------------------------------------------------
    else if (command == "DIME") {
        int z_start = argInt();
        int z_end   = argInt();
        int z_step  = argInt();
        stm.generate_dIdZ_curve(z_start, z_end, z_step);
    }
    else if (command == "DIGE") {
        stm.send_dIdZ_curve();
    }
    // ---- Noise scan ----------------------------------------------------------
    else if (command == "NOIS") {
        int xres = argInt();
        int yres = argInt();
        int spp  = argInt();
        int uS   = argInt();
        stm.noise_scan(xres, yres, spp, uS);
    }
    // ---- Grid spectroscopy ---------------------------------------------------
    else if (command == "GSPC") {
        int x_start      = argInt();
        int x_end        = argInt();
        int x_res        = argInt();
        int y_start      = argInt();
        int y_end        = argInt();
        int y_res        = argInt();
        int bias_start   = argInt();
        int bias_end     = argInt();
        int bias_points  = argInt();
        int mode         = argInt();
        stm.start_grid_spectroscopy(x_start, x_end, x_res,
                                    y_start, y_end, y_res,
                                    bias_start, bias_end, bias_points, mode);
    }
    // ---- Const-current (legacy CCON/CCOF) ------------------------------------
    else if (command == "CCON") {
        int adc_target = argInt();
        stm.turn_on_const_current(adc_target);
    }
    else if (command == "CCOF") {
        stm.turn_off_const_current();
    }
    // ---- PID gains (legacy PIDS — also updates ISR gains) --------------------
    else if (command == "PIDS") {
        double Kp = argFloat();
        double Ki = argFloat();
        double Kd = argFloat();
        stm.Kp = Kp;
        stm.Ki = Ki;
        stm.Kd = Kd;
        stm.setIsrGains(Kp, Ki);
    }
    // ---- One-shot scan (SCST — deprecated, retained for backward compat) -----
    else if (command == "SCST") {
        int x_start      = argInt();
        int x_end        = argInt();
        int x_resolution = argInt();
        int y_start      = argInt();
        int y_end        = argInt();
        int y_resolution = argInt();
        int spp          = argInt();
        stm.start_scan(x_start, x_end, x_resolution,
                       y_start, y_end, y_resolution, spp);
    }
    // ---- Piezo test ----------------------------------------------------------
    else if (command == "TEST") {
        stm.test_piezo();
    }
    // ---- Stop all modes ------------------------------------------------------
    else if (command == "STOP") {
        stm.stm_status.is_approaching    = false;
        stm.stm_status.is_const_current  = false;
        stm.stm_status.is_scanning       = false;
        stm.stop_continuous_scan();
        stm.turn_off_const_current();
    }
    // ---- Settle times --------------------------------------------------------
    else if (command == "SETL") {
        stm.piezo_x_settle_uS = argInt();
        stm.piezo_y_settle_uS = argInt();
        stm.piezo_z_settle_uS = argInt();
        stm.bias_settle_uS    = argInt();
    }

    // ==========================================================================
    // Phase 2+ commands — continuous scan control
    // ==========================================================================

    // ---- Start / stop continuous scan ----------------------------------------
    else if (command == "RUN ") {
        stm.start_continuous_scan();         // refuses (counted) on a bad path geometry
    }
    else if (command == "HALT") {
        stm.stop_continuous_scan();
    }
    // ---- Tip engage / retract ------------------------------------------------
    else if (command == "ENGA") {
        // engage() returns false (and prints its own message) if there is
        // no setpoint — refuse silently here, don't ack with "OK".
        if (stm.engage()) Serial.println("ENGA OK");
    }
    else if (command == "RTRC") {
        stm.retract();
    }
    // ---- Scan geometry -------------------------------------------------------
    else if (command == "SCSZ") {
        long v = argInt();
        if (v < 0) v = 0;                    // audit A17: 2^20 = full range; 2x headroom,
        if (v > (1L << 21)) v = 1L << 21;    // keeps the path maths inside int64
        stm.scanSize = (int)v;
        stm.updateStepSizes();
    }
    else if (command == "IPLN") {
        int v = argInt();
        stm.emitPendingLine();               // audit A17: a finished line goes out in its own geometry
        if (v < 2) v = 2;
        if (v > MAX_PIXELS_PER_LINE) v = MAX_PIXELS_PER_LINE;
        stm.pixelsPerLine = (unsigned int)v;
        stm.updateStepSizes();
    }
    else if (command == "LRAT") {
        // Line rate in units of 0.01 Hz (e.g., 100 = 1.00 Hz)
        int v = argInt();
        stm.lineRate = v / 100.0f;
        stm.updateStepSizes();
    }
    // Offsets slew while scanning (FW 5.7, F5): see STM::setOffset.
    else if (command == "XOFS") {
        stm.setOffset(0, argInt());
    }
    else if (command == "YOFS") {
        stm.setOffset(1, argInt());
    }
    // ---- Feedback parameters -------------------------------------------------
    else if (command == "SETP") {
        stm.setSetpoint(argInt());
    }
    else if (command == "KPGA") {
        stm.Kp = argFloat();
        stm.setIsrGains(stm.Kp, stm.Ki);
    }
    else if (command == "KIGA") {
        stm.Ki = argFloat();
        stm.setIsrGains(stm.Kp, stm.Ki);
    }
    // ---- ISR period (SETD <microseconds>) ------------------------------------
    else if (command == "SETD") {
        int us = argInt();
        // Floor 5 µs (200 kHz): ISR measured at 2-5 µs worst case
        // (DIAG, 2026-07-31); ADC silicon caps at 250 ksps = 4 µs.
        if (us < 5) us = 5;
        if (us > 1000) us = 1000;
        stm.stopControlLoop();
        stm.control_dt_us = us;
        stm.isrOverruns  = 0;   // new budget -> fresh self-timing stats
        stm.isrMaxMicros = 0;
        stm.isrMaxCycles = 0;
        stm.startControlLoop(controlISR);
        stm.updateStepSizes();
    }
    // ---- FW 5.4: ISR self-timing report (DIAG) --------------------------------
    else if (command == "DIAG") {
        Serial.print("DIAG dt_us=");       Serial.print(stm.control_dt_us);
        Serial.print(" isr_max_us=");      Serial.print(stm.isrMaxMicros);
        Serial.print(" isr_overruns=");    Serial.print(stm.isrOverruns);
        Serial.print(" dropped_lines=");   Serial.print(stm.droppedLineFrames);
        // FW 5.7 (A11): appended fields; older readers ignore them.
        Serial.print(" torn_lines=");      Serial.print(stm.tornLines);
        Serial.print(" isr_max_cyc=");     Serial.print(stm.isrMaxCycles);
        Serial.print(" tick=");            Serial.print(stm.tickCount);
        Serial.print(" boot=");            Serial.print(stm.bootId);
        Serial.print(" refused=");         Serial.print(stm.refusedCmds);
        Serial.print(" last_refused=");    Serial.print(stm.lastRefused);
        Serial.print(" lfmt=");            Serial.print(stm.lineFormat);
        Serial.print(" path=");            Serial.print(stm.path.id);
        Serial.print(" ramp=");            Serial.print(stm.rampEnabled ? 1 : 0);
        Serial.print(" xo=");              Serial.print(stm.xo);     // applied (slewing)
        Serial.print(" yo=");              Serial.print(stm.yo);
        Serial.print(" xo_cmd=");          Serial.print(stm.xoCmd);  // last XOFS/YOFS
        Serial.print(" yo_cmd=");          Serial.print(stm.yoCmd);
        Serial.print(" prot=");            Serial.println(stm.protMode);
    }
    // ---- Phase 5: push-mode status streaming ----------------------------------
    else if (command == "STRM") {
        int hz = argInt();
        stm.setStreamRate(hz);
    }
    // ---- Phase 5: raw ISR tap (RAWD <decim>; 0=off, 1=every tick=25 kHz) ------
    else if (command == "RAWD") {
        int decim = argInt();
        stm.setRawDecim(decim);
    }
    // ---- Phase 5: samples/pixel override (SPPX <n>; 0 = auto from LRAT) -------
    else if (command == "SPPX") {
        int v = argInt();
        stm.sppOverride = (v < 0) ? 0 : (unsigned int)v;
        stm.updateStepSizes();
    }
    // ---- FW 5.3: line re-scan (LRPT <n>; average n passes per row, emit 1) ----
    else if (command == "LRPT") {
        int v = argInt();
        if (v < 1)  v = 1;
        if (v > 64) v = 64;
        if (v > 1 && stm.path.id != SP_RASTER) {   // LRPT averages one row: raster only
            stm.refuse("LRPT", "ERR path");
            return;
        }
        noInterrupts();
        stm.lineRepeat      = (unsigned int)v;
        stm.linePassCounter = 0;
        interrupts();
        stm.updateStepSizes();
    }
    // ---- Version / capability probe --------------------------------------------
    // FW 5.8: XORD = cross-hatch odd frames are transposed BEFORE the rotation
    // (scan_path_fw.hpp sp_transform; recordings say sequence version 2).
    else if (command == "VERS") {
        Serial.print("QTPANDA-FW 5.9 BUILD:");
        Serial.print(fwBuildStamp());
        Serial.println(" CAPS:RUN,STRM,RAWD,SPPX,LRPT,DIAG,GABT,"
                       "TICK,LFMT2,SPTH,PROT2,PDMP,RAMP,RATE,BUSY,R19FIX,OSLW,CFGR,XORD,MOTQ");
    }
    // ==========================================================================
    // FW 5.7 commands (pipeline v2).  Every default reproduces FW 5.6 output
    // except: R19 line numbering fixed, RUN ramps, offsets slew (RAMP 0 = old).
    // ==========================================================================
    // ---- A2: line frame format (LFMT 1 'L' | 2 'V'), current bands, offset ----
    else if (command == "LFMT") {
        int v = argInt();
        if (v != 1 && v != 2) { stm.refuse("LFMT", "ERR range"); return; }
        if (stm.xyBusy())     { stm.refuse("LFMT", "ERR busy"); return; }
        stm.emitPendingLine();               // audit A17: a finished line goes out in its own format
        stm.lineFormat = (uint8_t)v;
    }
    else if (command == "VTHR") {
        int lo = argInt();
        int hi = argInt();
        if (lo < 0 || hi <= lo || hi > 32768) { stm.refuse("VTHR", "ERR range"); return; }
        noInterrupts(); stm.vthrLo = lo; stm.vthrHi = hi; interrupts();
    }
    else if (command == "VOFS") {
        int v = argInt();
        noInterrupts(); stm.adcOffset = v; interrupts();
    }
    // ---- A8: realised rate query; spp rounding ------------------------------
    else if (command == "RATE") {
        float hz = 1000000.0f / ((float)stm.control_dt_us * (float)stm.samplesPerPixel
                                 * (float)stm.pixelsPerLine * (float)stm.lineRepeat);
        Serial.print("RATE hz=");  Serial.print(hz, 5);
        Serial.print(" spp=");     Serial.print(stm.samplesPerPixel);
        Serial.print(" ppl=");     Serial.print(stm.pixelsPerLine);
        Serial.print(" lrpt=");    Serial.print(stm.lineRepeat);
        Serial.print(" dt_us=");   Serial.print(stm.control_dt_us);
        Serial.print(" sppr=");    Serial.print(stm.sppRound);
        Serial.print(" sppx=");    Serial.println(stm.sppOverride);
    }
    else if (command == "SPPR") {
        int v = argInt();
        stm.sppRound = (v == 1) ? 1 : 0;
        stm.updateStepSizes();
    }
    // ---- A6: RUN ramp + offset slew (RAMP 0 = FW 5.6 jumps); HALT never moves X/Y
    else if (command == "RAMP") {
        int v = argInt();
        stm.rampEnabled = (v != 0);
    }
    // ---- A10: scan path, rotation, sequence, position dump ------------------
    else if (command == "SPTH") {
        int id = argInt();
        int p0 = argInt(), p1 = argInt(), p2 = argInt(), p3 = argInt();
        if (stm.xyBusy())                 { stm.refuse("SPTH", "ERR busy"); return; }
        if (id < 0 || id >= SP_N_PATHS)   { stm.refuse("SPTH", "ERR range"); return; }
        if (id != SP_RASTER && stm.lineRepeat != 1) { stm.refuse("SPTH", "ERR lrpt"); return; }
        ScanPathCfg c = stm.path;
        c.id = (uint8_t)id;
        c.p[0] = p0; c.p[1] = p1; c.p[2] = p2; c.p[3] = p3;
        if (sp_check(c, stm.ticksPerFrame()) != 0) { stm.refuse("SPTH", "ERR path-geometry"); return; }
        stm.path.id = c.id;
        for (int i = 0; i < 4; i++) stm.path.p[i] = c.p[i];
        stm.preparePath();
    }
    else if (command == "SROT") {
        int c = argInt();
        int sn = argInt();
        if (stm.xyBusy()) { stm.refuse("SROT", "ERR busy"); return; }
        if (c < -32768 || c > 32768 || sn < -32768 || sn > 32768) { stm.refuse("SROT", "ERR range"); return; }
        stm.path.cosQ = c; stm.path.sinQ = sn;
    }
    else if (command == "SSEQ") {
        int v = argInt();
        if (stm.xyBusy()) { stm.refuse("SSEQ", "ERR busy"); return; }
        stm.path.seq = (v == 1) ? 1 : 0;
    }
    else if (command == "PDMP") {
        long n = argInt();
        long frame = argInt();
        if (stm.xyBusy()) { stm.refuse("PDMP", "ERR busy"); return; }
        stm.pathDump(n, frame);
    }
    // ---- D65: config report on/off (CFGR 1: a CFG line after each command while busy) ----
    else if (command == "CFGR") {
        stm.cfgReport = (argInt() == 1);
    }
    // ---- A9: protocol (PROT 1 = FW 5.6 fixed 4-char; 2 = lines + OK/ERR) ----
    else if (command == "PROT") {
        int v = argInt();
        stm.protMode = (v == 2) ? 2 : 1;
        g_lineLen = 0;
    }
    // ---- Phase 4: lock-in dI/dV ----------------------------------------------
    else if (command == "LIDV") {
        int bias_center  = argInt();
        int bias_amp     = argInt();
        int freq_hz      = argInt();
        int n_periods    = argInt();
        stm.lock_in_didv(bias_center, bias_amp, freq_hz, n_periods);
    }
    else {
        g_known = false;                    // unknown command (silent in PROT 1)
    }
}

// ============================================================================

// PROT 2: one newline-terminated line -> 4-char command (short names padded
// with spaces, so "RUN" works) + arguments; then a single OK/ERR reply.
void dispatchLine(STM &stm)
{
    g_line[g_lineLen] = 0;
    int n = g_lineLen;
    g_lineLen = 0;
    if (n == 0) return;
    char cmd[CMD_LENGTH + 1];
    for (int i = 0; i < CMD_LENGTH; i++) cmd[i] = (i < n) ? g_line[i] : ' ';
    cmd[CMD_LENGTH] = 0;
    g_argp = g_line + (n < CMD_LENGTH ? n : CMD_LENGTH);
    stm.cmdErr = false;
    serialCommand(String(cmd), stm);
    if (stm.protMode != 2) return;          // "PROT 1" switched back: no reply (audit A16)
    if (!g_known)        { Serial.print("ERR unknown "); Serial.println(cmd); }
    else if (stm.cmdErr) { Serial.println(stm.cmdErrMsg); }
    else                 { Serial.print("OK "); Serial.println(cmd); }
}

void checkSerial(STM &stm)
{
    if (stm.protMode == 2) {
        while (Serial.available()) {
            char ch = (char)Serial.read();
            if (ch == '\r') continue;
            if (ch == '\n') { dispatchLine(stm); return; }
            if (g_lineLen < (int)sizeof(g_line) - 1) g_line[g_lineLen++] = ch;
        }
        return;
    }
    if (Serial.available() < CMD_LENGTH) return;

    String serialString;
    for (int i = 0; i < CMD_LENGTH; i++) {
        serialString += (char)Serial.read();
    }
    serialCommand(serialString, stm);
}

// ============================================================================

void setup()
{
    Serial.begin(921600);
    // PC commands carry no line terminator (the fixed CMD_LENGTH reader in
    // checkSerial() forbids one — a stray '\n' would corrupt the next 4-char
    // read). Without a trailing delimiter, Serial.parseInt()/parseFloat()
    // cannot return early and blocks for the full Stream timeout. The 1000 ms
    // default would stall loop() — and therefore emitPendingLine() — long
    // enough to overrun the ping-pong buffers on any mid-scan parameter
    // change (SMOKE_TEST.md D2/D6). At 921600 baud a whole command arrives in
    // well under 1 ms, so 20 ms is ample headroom while bounding the stall.
    Serial.setTimeout(20);
    SPI.begin();
    SPI1.setSCK(27);
    SPI1.setCS(38);
    SPI1.setMISO(39);
    SPI1.begin();
    stm.reset();
    stm.SetDefaults();
    // A1: random per-boot ID (hardware TRNG) so tick epochs from different
    // boots can never be confused (a reset restarts the tick counter at 0).
    Entropy.Initialize();
    stm.bootId = (uint16_t)(Entropy.random() & 0xFFFF);
    stm.startControlLoop(controlISR);
}

void loop()
{
    checkSerial(stm);

    // Emit any completed scan line (set by ISR via sendData flag)
    stm.emitPendingLine();

    // Push-mode status streaming (STRM <hz>), silent unless enabled
    stm.emitStatusStream();

    // Drain raw ISR-tap blocks (RAWD <decim>), silent unless enabled
    stm.emitPendingRawBlocks();

    // FW 5.9: queued motor steps (MTMV), one per step interval, never waiting.
    stm.serviceMotor();

    // Approach runs cooperatively from loop() — uses blockISRControl internally.
    // It starts only once the motor queue is empty.
    if (stm.stm_status.is_approaching && !stm.motorBusy()) {
        stm.approach();
    }
}
