// Host build: the TRNG boot ID comes from the driver's --seed (deterministic per run).
#ifndef QTPANDA_HOST_ENTROPY_H
#define QTPANDA_HOST_ENTROPY_H
#include <Arduino.h>

class EntropyClass {
public:
    void Initialize() {}
    uint32_t random();
};
extern EntropyClass Entropy;
#endif
