// Host build: the driver-side interface between the Arduino stand-ins and host_main.cpp.
#ifndef QTPANDA_HOST_H
#define QTPANDA_HOST_H
#include <cstdint>
#include <string>

extern uint64_t host_ns;              // simulated time (ns since boot)
extern bool host_in_isr;              // true while the IntervalTimer callback runs
extern uint32_t host_seed;            // --seed (boot ID)
extern std::string host_rx, host_tx;  // serial bytes in / out

void host_advance_to(uint64_t target_ns);   // run every ISR tick due up to target
void host_idle(uint64_t us);                // blocking wait in firmware code: time passes, ISR
                                            // runs, input arrives, output drains (host_main)
std::string host_state();                   // control "state" reply (host_model)
void host_reset_steps();
#endif
