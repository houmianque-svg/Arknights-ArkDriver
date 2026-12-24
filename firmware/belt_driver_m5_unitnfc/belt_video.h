// 青岛雀食二次元主题餐厅 × 苏牧之丶 · 联合研发
#pragma once

#include <atomic>
#if __has_include(<esp_jpeg_dec.h>) && CONFIG_IDF_TARGET_ESP32S3
#include <esp_jpeg_dec.h>
#define BELT_PREDECODE 1
#else
#define BELT_PREDECODE 0
#endif

// Only the main loop touches SD and the display. The worker owns a private
// copy of one JPEG, so cancelling an animation can never free its input.
class BeltVideo {
 public:
  static constexpr int Width = 320, Height = 240, MaxJpeg = 65536;
  static constexpr int Bytes = Width * Height * 2;
  struct Intro { char dir[56]; uint8_t* pixels; uint8_t* second; size_t secondLen; };
  static constexpr int MaxIntros = 12;
  uint32_t hits = 0, misses = 0, errors = 0;
  int count = 0;

  void begin() {
#if BELT_PREDECODE
    if (task || ESP.getFreePsram() < 1024 * 1024) return;
    input = allocate(MaxJpeg);
    image = allocate(Bytes);
    alternate = allocate(Bytes);
    if (!input || !image || !alternate ||
        xTaskCreatePinnedToCore(worker, "beltJPEG", 6144, this, 1, &task, 0) != pdPASS) {
      free(input); free(image); free(alternate);
      input = image = alternate = nullptr;
      task = nullptr;
    }
    if (task) {
      dma = (uint8_t*)heap_caps_malloc(2 * Block, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
      if (dma) M5.Display.initDMA();
    }
    Serial.printf("[视频] 后台解码=%d\n", task != nullptr);
#endif
  }

  const uint8_t* intro(const char* dir) const {
    for (int i = 0; i < count; ++i)
      if (!strcmp(intros[i].dir, dir)) return intros[i].pixels;
    return nullptr;
  }

  // Called on the main thread, before the first animation is scheduled.
  void cacheIntro(const char* dir) {
    if (!task || state.load() != Empty || count >= MaxIntros || intro(dir) ||
        ESP.getFreePsram() < Bytes + 1536 * 1024) return;
    char name[72];
    snprintf(name, sizeof(name), "%s/f001.jpg", dir);
    File f = SD.open(name);
    if (!f) return;
    const size_t n = f.size();
    if (!n || n > MaxJpeg || f.read(input, n) != n) return;
    f.close();
    uint8_t* pixels = allocate(Bytes);
    if (!pixels || !decode(input, n, pixels)) { free(pixels); return; }
    strlcpy(intros[count].dir, dir, sizeof(intros[count].dir));
    intros[count++].pixels = pixels;
  }

  // Retain the second compressed frame after its first read. A rapid replay
  // can feed the decoder directly after drawing frame one, with no SD seek.
  void rememberSecond(const char* dir, const uint8_t* src, size_t len) {
    for (int i=0; i<count; ++i) {
      auto& item = intros[i];
      if (strcmp(item.dir, dir)) continue;
      if (item.second || len > MaxJpeg || ESP.getFreePsram() < 1152*1024+len) return;
      item.second = allocate(len);
      if (!item.second) return;
      memcpy(item.second, src, len);
      item.secondLen = len;
      return;
    }
  }
  size_t recallSecond(const char* dir, uint8_t* dst, size_t capacity) const {
    for (int i=0; i<count; ++i) {
      const auto& item = intros[i];
      if (!item.second || item.secondLen > capacity || strcmp(item.dir, dir)) continue;
      memcpy(dst, item.second, item.secondLen);
      return item.secondLen;
    }
    return 0;
  }
  bool primed(const char* dir) const {
    if (state.load() == Busy) return false;
    for (int i=0; i<count; ++i)
      if (intros[i].second && !strcmp(intros[i].dir, dir)) return true;
    return false;
  }
  void primeSecond(int i) {
    if (i >= count || state.load() != Empty || !input) return;
    char name[72];
    snprintf(name, sizeof(name), "%s/f002.jpg", intros[i].dir);
    File f = SD.open(name);
    if (!f) return;
    const size_t n = f.size();
    if (n && n <= MaxJpeg && f.read(input, n) == n) rememberSecond(intros[i].dir, input, n);
  }
  void dropIntros() {
    while (count) {
      auto& item = intros[--count];
      free(item.second);
      free(item.pixels);
      item = {};
    }
  }

  void queue(const char* dir, uint16_t frame, const uint8_t* src, size_t len) {
    if (!task || !src || !len || len > MaxJpeg || state.load() == Busy) return;
    // Keep the previous decoded frame intact during LCD transfer.
    uint8_t* previous = image;
    image = alternate;
    alternate = previous;
    memcpy(input, src, len);
    bytes = len;
    index = frame;
    strlcpy(folder, dir, sizeof(folder));
    state.store(Busy);
    xTaskNotifyGive(task);
  }

  const uint8_t* get(const char* dir, uint16_t frame) {
    if (frame == 1) {
      if (auto p = intro(dir)) { ++hits; return p; }
    }
    if (!task || index != frame || strcmp(folder, dir)) return nullptr;
    // A late decode must never stall input indefinitely.
    const uint32_t start = millis();
    while (state.load() == Busy && millis() - start < 32) delay(1);
    if (state.load() != Ready) return nullptr;
    ++hits;
    return image;
  }

  bool draw(const uint8_t* pixels) {
    if (!pixels) return false;
    auto& d = M5.Display;
    if (dma) {
      d.startWrite();
      d.setAddrWindow(0, 0, Width, Height);
      for (int off = 0, page = 0; off < Bytes; off += Block, page ^= 1) {
        uint8_t* tile = dma + page * Block;
        memcpy(tile, pixels + off, Block);
        d.waitDMA();
        d.writePixelsDMA(reinterpret_cast<const lgfx::swap565_t*>(tile), Block / 2);
      }
      d.waitDMA();
      d.endWrite();
    } else {
      d.pushImage(0, 0, Width, Height, reinterpret_cast<const lgfx::swap565_t*>(pixels));
    }
    return true;
  }

  bool drawCold(uint8_t* src, size_t len) {
    if (!task || state.load() == Busy) return false;
    ++misses;
    state.store(Empty);
    index = 0;
    if (!decode(src, len, image)) { ++errors; return false; }
    return draw(image);
  }

 private:
  enum Status : uint8_t { Empty, Busy, Ready, Failed };
  std::atomic<uint8_t> state{Empty};
  TaskHandle_t task = nullptr;
  Intro intros[MaxIntros]{};
  static constexpr int Block = 8 * Width * 2;
  static_assert(Bytes % Block == 0, "DMA tiles must cover the display");
  uint8_t *input = nullptr, *image = nullptr, *alternate = nullptr, *dma = nullptr;
  char folder[56] = {};
  uint16_t index = 0;
  size_t bytes = 0;

  static uint8_t* allocate(int size) {
    return (uint8_t*)heap_caps_aligned_alloc(16, size, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  }

  static bool decode(uint8_t* data, size_t len, uint8_t* out) {
#if BELT_PREDECODE
    jpeg_dec_config_t cfg = DEFAULT_JPEG_DEC_CONFIG();
    cfg.output_type = JPEG_PIXEL_FORMAT_RGB565_BE;
    jpeg_dec_handle_t dec = nullptr;
    if (jpeg_dec_open(&cfg, &dec) != JPEG_ERR_OK) return false;
    jpeg_dec_io_t io{};
    jpeg_dec_header_info_t info{};
    io.inbuf = data;
    io.inbuf_len = len;
    io.outbuf = out;
    int needed = 0;
    bool ok = jpeg_dec_parse_header(dec, &io, &info) == JPEG_ERR_OK &&
              info.width == Width && info.height == Height &&
              jpeg_dec_get_outbuf_len(dec, &needed) == JPEG_ERR_OK && needed == Bytes &&
              jpeg_dec_process(dec, &io) == JPEG_ERR_OK && io.out_size == Bytes;
    jpeg_dec_close(dec);
    return ok;
#else
    return false;
#endif
  }

  static void worker(void* context) {
    auto& self = *static_cast<BeltVideo*>(context);
    for (;;) {
      ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
      if (self.state.load() == Busy) {
        const bool ok = decode(self.input, self.bytes, self.image);
        self.state.store(ok ? Ready : Failed);
      }
    }
  }
};
