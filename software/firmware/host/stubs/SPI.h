// Host build: SPI is never reached (the DAC/ADC drivers are replaced by host models).
#ifndef QTPANDA_HOST_SPI_H
#define QTPANDA_HOST_SPI_H
#include <Arduino.h>

class SPISettings {
public:
    SPISettings() {}
    SPISettings(uint32_t, uint8_t, uint8_t) {}
};

class SPIClass {
public:
    void begin() {}
    void setSCK(int) {}
    void setCS(int) {}
    void setMISO(int) {}
    void setMOSI(int) {}
    void beginTransaction(const SPISettings &) {}
    void endTransaction() {}
    uint8_t transfer(uint8_t) { return 0; }
    uint16_t transfer16(uint16_t) { return 0; }
};
extern SPIClass SPI;
extern SPIClass SPI1;
#endif
