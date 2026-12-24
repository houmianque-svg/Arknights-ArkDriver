// Host-only stand-in for timing and audio. Include this directory only in the PC test.
#pragma once
#include <cstdint>
#include <cstddef>
#include <cstdio>
#include <cassert>
static uint32_t clockMs;
static uint32_t millis() { return clockMs; }
using portMUX_TYPE = int;
#define portMUX_INITIALIZER_UNLOCKED 0
#define portENTER_CRITICAL(p) (++*(p))
#define portEXIT_CRITICAL(p) (--*(p))
constexpr int ESP_OK = 0;
struct esp_timer_create_args_t {
  void (*callback)(void*);
  void* arg;
  const char* name;
};
using esp_timer_handle_t = esp_timer_create_args_t*;
static esp_timer_create_args_t timerArgs;
static int esp_timer_create(esp_timer_create_args_t* args, esp_timer_handle_t* handle) {
  timerArgs = *args;
  *handle = &timerArgs;
  return ESP_OK;
}
static int esp_timer_start_periodic(esp_timer_handle_t, int) { return ESP_OK; }
static void advanceTime(uint32_t delta) {
  while (delta--) { ++clockMs; if (!(clockMs & 7)) timerArgs.callback(timerArgs.arg); }
}
struct SpeakerStub {
  const uint8_t* active[4]{};
  uint8_t vol[4]{};
  unsigned starts = 0;
  void setChannelVolume(int ch, int v) {
    assert(ch >= 0 && ch < 4 && v >= 0 && v <= 255);
    vol[ch] = static_cast<uint8_t>(v);
  }
  bool playWav(const uint8_t* pcm, size_t n, uint32_t repeat, int ch, bool interrupt) {
    assert(pcm && n && interrupt && (repeat == 1 || repeat == UINT32_MAX));
    assert((ch < 2) == (repeat == 1));
    active[ch] = pcm;
    ++starts;
    return true;
  }
  bool isPlaying(int ch) { return active[ch] != nullptr; }
  void stop(int ch) { active[ch] = nullptr; }
};
static struct { SpeakerStub Speaker; } M5;
static struct {
  void println(const char*) {}
  void printf(const char*, ...) {}
} Serial;
