// Host build: the coarse-approach stepper counts steps (host_model.cpp reads the total) and
// takes the time the real one does: the Stepper library's step() waits one step interval per
// step (60 s / steps-per-rev / rpm; 7,324 us at 4096 steps/rev and 2 rpm), during which loop()
// does not run but the control ISR does.  stepIfDue is the FW 5.9 non-blocking single step.
#ifndef STEPPER_H
#define STEPPER_H
#include <Arduino.h>

void host_stepper_moved(int steps);
void host_stepper_enabled(bool on);

class EfficientStepper
{
public:
    EfficientStepper(int number_of_steps, int, int, int, int) : _number_of_steps(number_of_steps) {}
    void step(int steps) {
        if (!_enabled) enable();
        int n = steps < 0 ? -steps : steps, d = steps < 0 ? -1 : 1;
        for (int i = 0; i < n; i++) {
            unsigned long since = (unsigned long)(micros() - _last_step_us);
            if (since < _step_delay_us) delayMicroseconds(_step_delay_us - since);   // blocks loop(), ISR runs
            _total_steps += d; host_stepper_moved(d); _last_step_us = micros();
        }
    }
    bool stepIfDue(int dir) {
        if (dir == 0) return false;
        if (!_enabled) enable();
        if ((unsigned long)(micros() - _last_step_us) < _step_delay_us) return false;
        dir = dir > 0 ? 1 : -1;
        _total_steps += dir; host_stepper_moved(dir); _last_step_us = micros();
        return true;
    }
    unsigned long stepDelayUs() { return _step_delay_us; }
    void enable() { _enabled = true; host_stepper_enabled(true); }
    void disable() { _enabled = false; host_stepper_enabled(false); }
    bool enabled() { return _enabled; }
    void setSpeed(long speed) {
        if (speed > 0) _step_delay_us = 60UL * 1000UL * 1000UL / (unsigned long)_number_of_steps / (unsigned long)speed;
    }
    int get_total_steps() { return _total_steps; }
    void reset() { _total_steps = 0; }
private:
    int _total_steps = 0;
    int _number_of_steps = 1;
    unsigned long _step_delay_us = 0, _last_step_us = 0;
    bool _enabled = true;
};
#endif
