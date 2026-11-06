// Host build of the STM firmware (firmware-in-the-loop emulator): the parts of the Teensy 4
// Arduino core the firmware uses, on the PC.  Single-threaded: the "ISR" (IntervalTimer
// callback) runs between loop() iterations and inside delay()/delayMicroseconds(), at its
// scheduled simulated time, so noInterrupts()/interrupts() need no locking.  Time is simulated
// (host_time.cpp); the driver (host_main.cpp) paces it to the wall clock.
#ifndef QTPANDA_HOST_ARDUINO_H
#define QTPANDA_HOST_ARDUINO_H

#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cstdarg>
#include <string>

typedef uint8_t byte;
typedef bool boolean;

#define HIGH 1
#define LOW 0
#define INPUT 0
#define OUTPUT 1
#define MSBFIRST 1
#define LSBFIRST 0
#define SPI_MODE0 0
#define SPI_MODE1 1
#define SPI_MODE2 2
#define SPI_MODE3 3
#define DEC 10
#define HEX 16
#define DMAMEM
#define FASTRUN
#define PROGMEM
#define F(s) (s)

#ifndef PI
#define PI 3.14159265358979323846
#endif

using std::abs;
using std::lroundf;
using std::floor;

template <class A, class B> inline auto min(A a, B b) -> decltype(a < b ? a : b) { return a < b ? a : b; }
template <class A, class B> inline auto max(A a, B b) -> decltype(a > b ? a : b) { return a > b ? a : b; }
template <class T, class L, class H> inline T constrain(T v, L lo, H hi) { return v < lo ? lo : (v > hi ? hi : v); }

// ---- simulated time (host_time.cpp) ---------------------------------------------------------
uint32_t micros();
uint32_t millis();
void delay(uint32_t ms);
void delayMicroseconds(uint32_t us);
void yield();
extern volatile uint32_t host_cyccnt;
#define ARM_DWT_CYCCNT (host_cyccnt)
inline void noInterrupts() {}
inline void interrupts() {}
inline void pinMode(int, int) {}
inline void digitalWrite(int, int) {}
inline void digitalWriteFast(int, int) {}
inline int digitalRead(int) { return 0; }
long random(long hi);
long random(long lo, long hi);
void randomSeed(unsigned long s);

class elapsedMicros {
    uint32_t t0;
public:
    elapsedMicros() : t0(micros()) {}
    operator uint32_t() const { return micros() - t0; }
    elapsedMicros &operator=(uint32_t v) { t0 = micros() - v; return *this; }
    elapsedMicros &operator-=(uint32_t v) { t0 += v; return *this; }
    elapsedMicros &operator+=(uint32_t v) { t0 -= v; return *this; }
};
class elapsedMillis {
    uint32_t t0;
public:
    elapsedMillis() : t0(millis()) {}
    operator uint32_t() const { return millis() - t0; }
    elapsedMillis &operator=(uint32_t v) { t0 = millis() - v; return *this; }
    elapsedMillis &operator-=(uint32_t v) { t0 += v; return *this; }
    elapsedMillis &operator+=(uint32_t v) { t0 -= v; return *this; }
};

// ---- IntervalTimer: one periodic callback, fired by the simulated clock ----------------------
class IntervalTimer {
public:
    bool begin(void (*fn)(), double us);
    bool begin(void (*fn)(), unsigned int us) { return begin(fn, (double)us); }
    bool begin(void (*fn)(), int us) { return begin(fn, (double)us); }
    void end();
    void priority(int) {}
    ~IntervalTimer() { end(); }
};

// ---- String (the subset the firmware uses) --------------------------------------------------
class String {
    std::string s;
public:
    String() {}
    String(const char *c) : s(c ? c : "") {}
    String(const std::string &x) : s(x) {}
    String(char c) : s(1, c) {}
    String(int v) : s(std::to_string(v)) {}
    unsigned int length() const { return (unsigned int)s.size(); }
    char operator[](unsigned int i) const { return i < s.size() ? s[i] : 0; }
    char charAt(unsigned int i) const { return (*this)[i]; }
    const char *c_str() const { return s.c_str(); }
    String &operator+=(char c) { s += c; return *this; }
    String &operator+=(const char *c) { s += c; return *this; }
    String &operator+=(const String &o) { s += o.s; return *this; }
    bool operator==(const char *c) const { return s == c; }
    bool operator==(const String &o) const { return s == o.s; }
    bool operator!=(const char *c) const { return s != c; }
    bool startsWith(const char *c) const { return s.rfind(c, 0) == 0; }
    void trim();
    int toInt() const { return atoi(s.c_str()); }
};

// ---- Print / Stream / Serial -----------------------------------------------------------------
class Print {
public:
    virtual size_t write(uint8_t b) = 0;
    virtual size_t write(const uint8_t *buf, size_t n) { for (size_t i = 0; i < n; i++) write(buf[i]); return n; }
    size_t write(const char *str) { return write((const uint8_t *)str, strlen(str)); }
    size_t print(const char *s) { return write(s); }
    size_t print(const String &s) { return write(s.c_str()); }
    size_t print(char c) { return write((uint8_t)c); }
    size_t print(unsigned char v, int base = DEC) { return printNumber((unsigned long long)v, base, false); }
    size_t print(int v, int base = DEC) { return printSigned(v, base); }
    size_t print(unsigned int v, int base = DEC) { return printNumber(v, base, false); }
    size_t print(long v, int base = DEC) { return printSigned(v, base); }
    size_t print(unsigned long v, int base = DEC) { return printNumber(v, base, false); }
    size_t print(long long v, int base = DEC) { return printSigned(v, base); }
    size_t print(unsigned long long v, int base = DEC) { return printNumber(v, base, false); }
    size_t print(double v, int digits = 2) { return printFloat(v, digits); }
    template <class T> size_t println(const T &v) { size_t n = print(v); return n + println(); }
    template <class T> size_t println(const T &v, int b) { size_t n = print(v, b); return n + println(); }
    size_t println() { return write((const uint8_t *)"\r\n", 2); }
    int printf(const char *fmt, ...);
private:
    size_t printSigned(long long v, int base) {
        if (base == DEC && v < 0) { size_t n = print('-'); return n + printNumber((unsigned long long)(-v), base, false); }
        return printNumber((unsigned long long)v, base, false);
    }
    size_t printNumber(unsigned long long v, int base, bool);
    size_t printFloat(double v, int digits);
};

class Stream : public Print {
public:
    virtual int available() = 0;
    virtual int read() = 0;
    virtual int peek() = 0;
    void setTimeout(unsigned long ms) { _timeout = ms; }
    long parseInt();
    float parseFloat();
protected:
    unsigned long _timeout = 1000;
    int timedPeek();
    int peekNextDigit(bool decimal);
};

class HostSerial : public Stream {
public:
    void begin(long) {}
    int available() override;
    int read() override;
    int peek() override;
    size_t write(uint8_t b) override;
    size_t write(const uint8_t *buf, size_t n) override;
    using Print::write;
    void flush() {}
    operator bool() const { return true; }
};
extern HostSerial Serial;

#endif
