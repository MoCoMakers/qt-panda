// Host build: AD5761 DAC replaced by a register that the host model reads (host_model.cpp).
// Same interface and command constants as the firmware's driver.
#ifndef AD5761_H
#define AD5761_H
#include "Arduino.h"
#include <SPI.h>

#define CMD_NOP 0x0
#define CMD_WR_TO_INPUT_REG 0x1
#define CMD_UPDATE_DAC_REG 0x2
#define CMD_WR_UPDATE_DAC_REG 0x3
#define CMD_WR_CTRL_REG 0x4
#define CMD_NOP_ALT_1 0x5
#define CMD_NOP_ALT_2 0x6
#define CMD_SW_DATA_RESET 0x7
#define CMD_RESERVED 0x8
#define CMD_DIS_DAISY_CHAIN 0x9
#define CMD_RD_INPUT_REG 0xA
#define CMD_RD_DAC_REG 0xB
#define CMD_RD_CTRL_REG 0xC
#define CMD_NOP_ALT_3 0xD
#define CMD_NOP_ALT_4 0xE
#define CMD_SW_FULL_RESET 0xF

// host_model.cpp: the code each chip-select's DAC outputs, and the per-write X/Y step record
void host_dac_write(int cs, uint16_t value);

class AD5761
{
public:
  AD5761(byte cs, uint16_t mode) : _cs(cs), _mode(mode) {}
  void write(uint8_t reg_addr_cmd, uint16_t reg_data) {
    if (reg_addr_cmd == CMD_WR_UPDATE_DAC_REG || reg_addr_cmd == CMD_UPDATE_DAC_REG)
      host_dac_write(_cs, reg_data);
  }
  void write_volt(float) {}
  void read(uint8_t) {}
  void spi_init() {}
  void reset() { host_dac_write(_cs, 0); }   // software reset: output to code 0
private:
  byte _cs;
  uint16_t _mode;
};
#endif
