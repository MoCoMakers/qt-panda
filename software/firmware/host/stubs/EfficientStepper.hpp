// Host build: the coarse-approach stepper counts steps only (host_model.cpp reads the total).
#ifndef STEPPER_H
#define STEPPER_H
#include <Arduino.h>

void host_stepper_moved(int steps);

class EfficientStepper
{
public:
    EfficientStepper(int, int, int, int, int) {}
    void step(int steps) { _total_steps += steps; host_stepper_moved(steps); }
    void enable() {}
    void disable() {}
    void setSpeed(long) {}
    int get_total_steps() { return _total_steps; }
    void reset() { _total_steps = 0; }
private:
    int _total_steps = 0;
};
#endif
