// Host build: LTC2326-16 ADC replaced by the host tip/sample current model (host_model.cpp).
#ifndef LTC2326_16_h
#define LTC2326_16_h
#include <Arduino.h>
#include <SPI.h>

#define ADC_BITS 16
const int MAX_ADC_OUT = (1 << (ADC_BITS - 1)) - 1;
const int MIN_ADC_OUT = -(1 << (ADC_BITS - 1));

int16_t host_adc_sample();   // host_model.cpp

class LTC2326_16
{
public:
  LTC2326_16(byte, byte, byte) {}
  void convert() { _v = host_adc_sample(); }
  bool busy() { return false; }
  int16_t read() { return _v; }
  float read_volts() { return _v * 4.096f / 32768.0f; }
private:
  int16_t _v = 0;
};
#endif
