#pragma once
#include "Arduino.h"
constexpr int TFT_BLACK = 0, TFT_WHITE = 65535;
struct MockDisplay {
  bool decode, jpg;
  int rows;
  int width() const { return 320; }
  int height() const { return 240; }
  void setBrightness(int brightness) { assert(brightness > 0); }
  void fillScreen(int) { jpg = false; rows = 0; }
  bool drawJpg(const uint8_t*, size_t n, int x, int y) {
    assert(n == 24882 && x == 0 && y == 0);
    delay(40);
    return jpg = decode;
  }
  void drawXBitmap(int x, int y, const uint8_t*, int w, int h, int color) {
    assert(x == 0 && y == 100 + rows && w == 320 && color != TFT_BLACK);
    assert(h == (rows ? 16 : 24));
    rows += h;
    delay(6);
  }
  bool visible() const { return decode ? jpg : rows == 40; }
};
inline struct {
  struct Config { bool internal_spk; };
  Config config() { return {}; }
  void begin(Config cfg) { assert(cfg.internal_spk); }
  MockDisplay Display;
} M5;
