// Host build: what the DACs drive and what the ADC reads back.
//
// DACs: one register per chip select (X = 7, Z = 8, Y = 9, bias = 10, as in stm_firmware.hpp).
// Every write the ISR makes to X or Y is compared with the previous X/Y code, so the largest
// one-tick X/Y step is measurable (the jumps the A6 ramp, D61 slew and audit A1-A3 remove).
//
// ADC: a tunnelling junction over a bumpy surface.  Z code up = tip toward the sample (the
// firmware's convention: too little current -> z_pos rises -> extend).  Current
// I = amp * exp(-gap / LAMBDA), gap = surface(x, y) - z (DAC codes), amp grows with |bias|
// (bias code 32768 = 0 V = no current) and saturates at the ADC rail.  Deterministic noise.
#include <Arduino.h>
#include "host.h"

static uint16_t g_dac[64];
static bool g_init[64];
static uint32_t g_max_step[2], g_isr_writes[2];
static long g_steps = 0;
static uint32_t g_noise = 2463534242u;

static const double SURFACE = 40000.0, BUMP = 150.0, LAMBDA = 150.0;

void host_dac_write(int cs, uint16_t v) {
    if (cs < 0 || cs >= 64) return;
    int axis = cs == 7 ? 0 : (cs == 9 ? 1 : -1);
    if (axis >= 0 && host_in_isr && g_init[cs]) {
        uint32_t d = (uint32_t)abs((int)v - (int)g_dac[cs]);
        if (d > g_max_step[axis]) g_max_step[axis] = d;
        g_isr_writes[axis]++;
    }
    g_dac[cs] = v;
    g_init[cs] = true;
}

void host_stepper_moved(int steps) { g_steps += steps; }
static int g_motor_en = 1;
void host_stepper_enabled(bool on) { g_motor_en = on ? 1 : 0; }

int16_t host_adc_sample() {
    double x = g_dac[7], y = g_dac[9], z = g_dac[8], bias = g_dac[10];
    double surf = SURFACE + BUMP * std::sin(x * 2 * PI / 2000.0) * std::cos(y * 2 * PI / 2600.0);
    double gap = surf - z;
    double amp = 32767.0 * std::fmin(1.0, std::fabs(bias - 32768.0) / 3277.0);
    double I = gap <= 0 ? amp : amp * std::exp(-gap / LAMBDA);
    g_noise ^= g_noise << 13; g_noise ^= g_noise >> 17; g_noise ^= g_noise << 5;
    I += (double)(g_noise % 21) - 10.0;
    if (I > 32767.0) I = 32767.0;
    if (I < -32768.0) I = -32768.0;
    return (int16_t)I;
}

std::string host_state() {
    char b[400];
    snprintf(b, sizeof(b),
             "sim_us=%llu dacx=%u dacy=%u dacz=%u bias=%u adc=%d steps=%ld "
             "maxstep_x=%u maxstep_y=%u isr_writes_x=%u isr_writes_y=%u motor_en=%d",
             (unsigned long long)(host_ns / 1000), g_dac[7], g_dac[9], g_dac[8], g_dac[10],
             (int)host_adc_sample(), g_steps, g_max_step[0], g_max_step[1],
             g_isr_writes[0], g_isr_writes[1], g_motor_en);
    return b;
}

void host_reset_steps() {
    g_max_step[0] = g_max_step[1] = 0;
    g_isr_writes[0] = g_isr_writes[1] = 0;
}
