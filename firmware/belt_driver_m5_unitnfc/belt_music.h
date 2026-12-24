// 青岛雀食二次元主题餐厅 × 苏牧之丶 · 联合研发
#pragma once
#include <esp_timer.h>

// 0/1 alternate one-shots, 2/3 alternate beds. Only the main loop changes
// playback or owns PCM. The timer only changes gain, even while SD is busy.
class BeltMusic {
 public:
  static constexpr uint8_t Home = 136, Waiting = 242, Duck = 76;
  void begin() {
    esp_timer_create_args_t args{};
    args.callback = timerTick;
    args.arg = this;
    args.name = "beltGain";
    if (esp_timer_create(&args, &timer) == ESP_OK) {
      ticking = esp_timer_start_periodic(timer, 8000) == ESP_OK;
    }
    if (!ticking) Serial.println("[音乐] 使用主循环调音量");
  }

  void reset() {
    for (int i = 0; i < 4; ++i) fade(i, 0, 0);
    front = bed = -1;
    current = nullptr;
    duration = 0;
  }

  void silenceFront() {
    for (int i = 0; i <= 1; ++i) {
      if (M5.Speaker.isPlaying(i)) M5.Speaker.stop(i);
      fade(i, 0, 0);
    }
    front = -1;
    duration = 0;
  }

  void cancelFront() {
    if (front >= 0) fade(front, 0, 65);
    duration = 0;
  }

  bool play(const uint8_t* wav, size_t size, uint32_t lengthMs) {
    if (!lengthMs) return false;
    const int next = front == 0 ? 1 : 0;
    // The supplied action tracks already contain voice, effects and score.
    // Preserve the first transient. Ramp out the old phrase, not the new voice.
    fade(next, 248, 0);
    if (!M5.Speaker.playWav(wav, size, 1, next, true)) return false;
    if (front >= 0) fade(front, 0, 48);
    front = next;
    started = millis();
    duration = lengthMs;
    if (bed >= 0) fade(bed, Duck, 170);
    return true;
  }

  void update(const uint8_t* wav, size_t size, uint8_t volume) {
    if (!ticking) advance();
    // Retire silent channels here, never from the timer callback.
    for (int i = 0; i < 4; ++i) {
      if (i != front && i != bed && silent(i) && M5.Speaker.isPlaying(i))
        M5.Speaker.stop(i);
    }
    uint32_t elapsed = millis() - started;
    bool underVoice = front >= 0 && duration && elapsed < duration &&
                      duration - elapsed > 240 && M5.Speaker.isPlaying(front);
    if (underVoice && bed >= 0 && M5.Speaker.isPlaying(bed)) return;
    if (!wav || !size) {
      if (bed >= 0) fade(bed, 0, 240);
      current = nullptr;
      bed = -1;
      return;
    }
    const uint8_t level = underVoice ? Duck : volume;
    if (bed >= 0 && wav == current && M5.Speaker.isPlaying(bed)) {
      fade(bed, level, 310);
      return;
    }
    const int next = bed == 2 ? 3 : 2;
    fade(next, 0, 0);
    if (!M5.Speaker.playWav(wav, size, ~0u, next, true)) return;
    if (bed >= 0) fade(bed, 0, 300);
    fade(next, level, 300);
    bed = next;
    current = wav;
    Serial.printf("[音乐] 循环 ch%d %uB 音量=%u\n", bed, (unsigned)size, level);
  }

 private:
  struct Ramp { int from = 0, now = 0, goal = 0; uint32_t start = 0, span = 0; };
  Ramp gains[4];
  portMUX_TYPE lock = portMUX_INITIALIZER_UNLOCKED;
  esp_timer_handle_t timer = nullptr;
  bool ticking = false;
  int front = -1, bed = -1;
  const uint8_t* current = nullptr;
  uint32_t started = 0, duration = 0;

  static void timerTick(void* arg) { static_cast<BeltMusic*>(arg)->advance(); }
  bool silent(int i) {
    portENTER_CRITICAL(&lock);
    const bool done = !gains[i].goal && !gains[i].span;
    portEXIT_CRITICAL(&lock);
    return done;
  }
  void fade(int i, int level, uint32_t ms) {
    portENTER_CRITICAL(&lock);
    Ramp& r = gains[i];
    if (ms == 0 || r.goal != level) {
      r.from = r.now;
      r.goal = level;
      r.start = millis();
      r.span = ms;
      if (!ms) {
        r.now = level;
        M5.Speaker.setChannelVolume(i, level);
      }
    }
    portEXIT_CRITICAL(&lock);
  }
  void advance() {
    portENTER_CRITICAL(&lock);
    const uint32_t at = millis();
    for (int i = 0; i < 4; ++i) {
      Ramp& r = gains[i];
      if (!r.span) continue;
      const uint32_t dt = at - r.start;
      if (dt >= r.span) {
        r.now = r.goal;
        r.span = 0;
      } else {
        const int p = (dt * 1024) / r.span;
        const int smooth = (p * p / 1024) * (3072 - 2*p) / 1024;
        r.now = r.from + ((r.goal - r.from) * smooth / 1024);
      }
      M5.Speaker.setChannelVolume(i, r.now);
    }
    portEXIT_CRITICAL(&lock);
  }
};
