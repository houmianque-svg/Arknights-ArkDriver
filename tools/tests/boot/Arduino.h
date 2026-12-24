#pragma once
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstring>
#define PROGMEM
inline uint32_t now;
inline uint32_t millis() { return now; }
inline void delay(uint32_t ms) { now += ms; }
inline struct {
  bool pending, logged;
  void begin(int) {}
  void setTimeout(int) {}
  int available() { return pending; }
  void printf(const char*, const char* credit, const char*, unsigned long duration) {
    assert(!std::strcmp(credit, "青岛雀食二次元主题餐厅 × 苏牧之丶 · 联合研发"));
    assert(duration >= 2000);
    logged = true;
  }
} Serial;
