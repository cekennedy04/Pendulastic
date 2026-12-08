#pragma once
#include <cstdint>
struct EepromMock {
  uint8_t cell[64];
  EepromMock() { for (auto &c : cell) c = 0xFF; }
  uint8_t read(int i) { return cell[i]; }
  void write(int i, uint8_t v) { cell[i] = v; }
};
extern EepromMock EEPROM;
