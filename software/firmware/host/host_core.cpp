// Host build: simulated time, IntervalTimer, Serial and the Print/Stream behaviour of the
// Teensy 4 core (cores/teensy4 1.60) that the firmware's output and argument parsing rely on.
#include <Arduino.h>
#include <SPI.h>
#include <Entropy.h>
#include "host.h"

// ---- simulated time ------------------------------------------------------------------------
uint64_t host_ns = 0;
volatile uint32_t host_cyccnt = 0;
bool host_in_isr = false;
static void (*g_isr)() = nullptr;
static uint64_t g_period_ns = 0, g_next_ns = 0;

void host_advance_to(uint64_t target_ns) {
    while (g_isr && g_next_ns <= target_ns) {
        host_ns = g_next_ns;
        host_cyccnt = (uint32_t)(host_ns * 600 / 1000);     // 600 MHz core clock
        host_in_isr = true;
        g_isr();
        host_in_isr = false;
        g_next_ns += g_period_ns;
    }
    if (target_ns > host_ns) host_ns = target_ns;
    host_cyccnt = (uint32_t)(host_ns * 600 / 1000);
}

bool IntervalTimer::begin(void (*fn)(), double us) {
    g_isr = fn;
    g_period_ns = (uint64_t)llround(us * 1000.0);
    if (g_period_ns == 0) g_period_ns = 1000;
    g_next_ns = host_ns + g_period_ns;
    return true;
}
void IntervalTimer::end() { g_isr = nullptr; }

uint32_t micros() { return (uint32_t)(host_ns / 1000); }
uint32_t millis() { return (uint32_t)(host_ns / 1000000); }
void delayMicroseconds(uint32_t us) { host_idle(us); }
void delay(uint32_t ms) { host_idle((uint64_t)ms * 1000); }
void yield() {}

static uint32_t g_rand = 12345;
long random(long hi) { return hi > 0 ? (long)(((g_rand = g_rand * 1103515245u + 12345u) >> 1) % (uint32_t)hi) : 0; }
long random(long lo, long hi) { return hi > lo ? lo + random(hi - lo) : lo; }
void randomSeed(unsigned long s) { g_rand = (uint32_t)s; }

uint32_t host_seed = 1;
EntropyClass Entropy;
uint32_t EntropyClass::random() { return host_seed * 2654435761u; }

SPIClass SPI, SPI1;

void String::trim() {
    size_t a = s.find_first_not_of(" \t\r\n"), b = s.find_last_not_of(" \t\r\n");
    s = (a == std::string::npos) ? std::string() : s.substr(a, b - a + 1);
}

// ---- Serial: RX from the driver, TX to the driver ---------------------------------------------
std::string host_rx, host_tx;
static size_t g_rx_pos = 0;
HostSerial Serial;

int HostSerial::available() { return (int)(host_rx.size() - g_rx_pos); }
int HostSerial::peek() { return available() ? (uint8_t)host_rx[g_rx_pos] : -1; }
int HostSerial::read() {
    if (!available()) return -1;
    int c = (uint8_t)host_rx[g_rx_pos++];
    if (g_rx_pos > 4096 && g_rx_pos * 2 > host_rx.size()) { host_rx.erase(0, g_rx_pos); g_rx_pos = 0; }
    return c;
}
size_t HostSerial::write(uint8_t b) { host_tx.push_back((char)b); return 1; }
size_t HostSerial::write(const uint8_t *buf, size_t n) { host_tx.append((const char *)buf, n); return n; }

// ---- Print (Teensy core Print.cpp semantics) ----------------------------------------------------
size_t Print::printNumber(unsigned long long n, int base, bool) {
    char buf[66];
    char *p = buf + sizeof(buf) - 1;
    *p = 0;
    if (base < 2) base = 10;
    do {
        int d = (int)(n % base);
        *--p = (char)(d < 10 ? '0' + d : 'A' + d - 10);
        n /= base;
    } while (n);
    return write(p);
}

size_t Print::printFloat(double number, int digits) {
    // Arduino/Teensy printFloat: nan/inf/ovf, round half up at the last digit, then digits
    if (std::isnan(number)) return print("nan");
    if (std::isinf(number)) return print("inf");
    if (number > 4294967040.0 || number < -4294967040.0) return print("ovf");
    size_t n = 0;
    if (number < 0.0) { n += print('-'); number = -number; }
    double rounding = 0.5;
    for (int i = 0; i < digits; ++i) rounding /= 10.0;
    number += rounding;
    unsigned long int_part = (unsigned long)number;
    double remainder = number - (double)int_part;
    n += print(int_part);
    if (digits > 0) n += print('.');
    while (digits-- > 0) {
        remainder *= 10.0;
        int d = (int)remainder;
        n += print((char)('0' + d));
        remainder -= d;
    }
    return n;
}

int Print::printf(const char *fmt, ...) {
    char buf[512];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    write(buf);
    return n;
}

// ---- Stream parsing (Teensy core Stream.cpp; see software/pc/qtpanda/fw_args.py) ----------------
// A peek that finds no byte waits up to the stream timeout, during which the ISR keeps running
// and new bytes may arrive (host_idle), exactly the stall the firmware's setTimeout(20) bounds.
int Stream::timedPeek() {
    uint64_t t_end = host_ns + (uint64_t)_timeout * 1000000ull;
    while (true) {
        int c = peek();
        if (c >= 0) return c;
        if (host_ns >= t_end) return -1;
        host_idle(100);
    }
}

int Stream::peekNextDigit(bool decimal) {
    while (true) {
        int c = timedPeek();
        if (c < 0 || c == '-' || (c >= '0' && c <= '9') || (decimal && c == '.')) return c;
        read();
    }
}

long Stream::parseInt() {
    bool neg = false;
    uint32_t value = 0;                       // 32-bit long, wraps like the core
    int c = peekNextDigit(false);
    if (c < 0) return 0;
    do {
        if (c == '-') neg = true;
        else if (c >= '0' && c <= '9') value = value * 10u + (uint32_t)(c - '0');
        read();
        c = timedPeek();
    } while (c >= '0' && c <= '9');
    if (neg) value = 0u - value;
    return (long)(int32_t)value;
}

float Stream::parseFloat() {
    bool neg = false, frac = false;
    uint32_t value = 0;
    float fraction = 1.0f;
    int c = peekNextDigit(true);
    if (c < 0) return 0.0f;
    do {
        if (c == '-') neg = true;
        else if (c == '.') frac = true;
        else if (c >= '0' && c <= '9') {
            value = value * 10u + (uint32_t)(c - '0');
            if (frac) fraction = (float)(fraction * 0.1);
        }
        read();
        c = timedPeek();
    } while ((c >= '0' && c <= '9') || (c == '.' && !frac));
    if (neg) value = 0u - value;
    float v = (float)(int32_t)value;
    return frac ? v * fraction : v;
}
