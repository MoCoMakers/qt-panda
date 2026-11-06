// Host build driver: runs the real FW 5.7 setup()/loop() with the ISR on a simulated clock
// paced to the wall clock (x --speed), and talks to Python over stdin/stdout.
//
// Pipes (binary, little-endian):  kind u8 | length u32 | payload
//   stdin : 'S' serial bytes to the firmware;  'C' control text ("state", "reset_steps")
//   stdout: 'S' serial bytes from the firmware; 'C' control reply text
// The process exits when stdin closes.
#include "host.h"
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <thread>
#include <fcntl.h>
#include <io.h>
#include <windows.h>

void setup();
void loop();

static const uint64_t LOOP_NS = 2000;     // one idle loop() pass on the Teensy, roughly
static double g_speed = 1.0;
static bool g_closed = false;
static std::chrono::steady_clock::time_point g_wall0;
static uint64_t g_sim0 = 0;

static void out_frame(char kind, const char *p, size_t n) {
    uint8_t h[5] = {(uint8_t)kind, (uint8_t)n, (uint8_t)(n >> 8), (uint8_t)(n >> 16), (uint8_t)(n >> 24)};
    fwrite(h, 1, 5, stdout);
    if (n) fwrite(p, 1, n, stdout);
}

static void flush_tx() {
    if (!host_tx.empty()) {
        out_frame('S', host_tx.data(), host_tx.size());
        host_tx.clear();
    }
    fflush(stdout);
}

static std::string g_in;
static uint64_t wall_target_ns();
static void control(const std::string &cmd) {
    std::string reply;
    if (cmd == "state") {
        reply = host_state();
        reply += " wall_us=" + std::to_string(wall_target_ns() / 1000)
               + " speed_x1000=" + std::to_string((long long)(g_speed * 1000));
    }
    else if (cmd == "reset_steps") { host_reset_steps(); reply = "ok"; }
    else if (cmd.rfind("speed ", 0) == 0) { g_speed = atof(cmd.c_str() + 6); reply = "ok"; }
    else reply = "unknown";
    flush_tx();                               // serial bytes before the reply, in order
    out_frame('C', reply.data(), reply.size());
    fflush(stdout);
}

static void poll_input() {
    HANDLE h = GetStdHandle(STD_INPUT_HANDLE);
    DWORD avail = 0;
    if (!PeekNamedPipe(h, NULL, 0, NULL, &avail, NULL)) { g_closed = true; return; }
    while (avail) {
        char buf[65536];
        DWORD got = 0;
        if (!ReadFile(h, buf, avail < sizeof(buf) ? avail : sizeof(buf), &got, NULL) || !got) {
            g_closed = true;
            return;
        }
        g_in.append(buf, got);
        avail -= got;
    }
    while (g_in.size() >= 5) {
        uint32_t n = (uint8_t)g_in[1] | ((uint8_t)g_in[2] << 8) | ((uint8_t)g_in[3] << 16) | ((uint32_t)(uint8_t)g_in[4] << 24);
        if (g_in.size() < 5 + (size_t)n) break;
        std::string payload = g_in.substr(5, n);
        char kind = g_in[0];
        g_in.erase(0, 5 + n);
        if (kind == 'S') host_rx += payload;
        else if (kind == 'C') control(payload);
    }
}

static uint64_t wall_target_ns() {
    auto dt = std::chrono::steady_clock::now() - g_wall0;
    double ns = (double)std::chrono::duration_cast<std::chrono::nanoseconds>(dt).count() * g_speed;
    return g_sim0 + (uint64_t)ns;
}

// Keep simulated time within reach of the wall clock: never more than 100 ms behind (a slow
// host stretches time instead of bursting), and sleep when ahead.
static void pace() {
    uint64_t target = wall_target_ns();
    if (target > host_ns + 100000000ull) {
        g_wall0 = std::chrono::steady_clock::now();
        g_sim0 = host_ns;
        return;
    }
    // Ahead: wait for the wall clock (Sleep(1) with timeBeginPeriod(1); MinGW's sleep_for of
    // less than a millisecond returns at once, which let the simulation run free), still
    // taking input so commands land at the right simulated time.
    while (host_ns > wall_target_ns() + 1000000ull && !g_closed) {
        flush_tx();
        Sleep(1);
        poll_input();
    }
}

void host_idle(uint64_t us) {
    uint64_t t_end = host_ns + us * 1000ull;
    while (host_ns < t_end && !g_closed) {
        uint64_t step = t_end - host_ns < 100000ull ? t_end - host_ns : 100000ull;   // <= 100 us
        host_advance_to(host_ns + step);
        poll_input();
        pace();
    }
}

int main(int argc, char **argv) {
    _setmode(_fileno(stdin), _O_BINARY);
    _setmode(_fileno(stdout), _O_BINARY);
    for (int i = 1; i + 1 < argc; i++) {
        if (!strcmp(argv[i], "--speed")) g_speed = atof(argv[i + 1]);
        if (!strcmp(argv[i], "--seed")) host_seed = (uint32_t)strtoul(argv[i + 1], NULL, 10);
    }
    timeBeginPeriod(1);
    setup();
    g_wall0 = std::chrono::steady_clock::now();
    g_sim0 = host_ns;
    out_frame('C', "ready", 5);
    flush_tx();
    uint32_t n = 0;
    while (!g_closed) {
        loop();
        host_advance_to(host_ns + LOOP_NS);
        if ((++n & 63) == 0) {
            poll_input();
            if (!host_tx.empty()) flush_tx();
            pace();
        }
    }
    flush_tx();
    return 0;
}
