// 青岛雀食二次元主题餐厅 × 苏牧之丶 · 联合研发
// Arduino 固件入口。署名独立于 TF 卡、工坊、实拍开关和角色动作。
#include <Arduino.h>
#include <M5Unified.h>
#include "belt_startup.h"
#include "boot_credit.h"
#include "credit_strip.h"

namespace {
constexpr uint32_t CreditMs = 2000;
constexpr char Credits[] = "青岛雀食二次元主题餐厅 × 苏牧之丶 · 联合研发";

// 发现误替换的固件资源。原图与完整发布包另由发布工具核对。
template<size_t N>
constexpr uint32_t assetStamp(const uint8_t (&bytes)[N]) {
  uint32_t value = 2166136261u;
  for (const auto byte : bytes) value = (value ^ byte) * 16777619u;
  return value;
}
static_assert(sizeof(kBootCredit) == 24882 && assetStamp(kBootCredit) == 0xD03C250Fu,
              "Original boot credit required");
static_assert(sizeof(kCreditStrip) == 1600 && assetStamp(kCreditStrip) == 0xB7148C35u,
              "Original joint credit required");
}

void drawBeltCredits(int y) {
  const int x = (M5.Display.width()-320)/2;
  M5.Display.drawXBitmap(x, y, kCreditStrip, 320, 24, TFT_WHITE);
  M5.Display.drawXBitmap(x, y+24, kCreditStrip+24*40, 320, 16, 0xF64F);
}

void setup() {
  auto cfg = M5.config();
  cfg.internal_spk = true;
  M5.begin(cfg);
  Serial.begin(2000000);
  Serial.setTimeout(15);
  M5.Display.setBrightness(BRIGHT_ACTIVE);
  M5.Display.fillScreen(TFT_BLACK);
  const bool jpeg = M5.Display.drawJpg(kBootCredit, sizeof(kBootCredit), 0, 0);
  if (!jpeg) {
    M5.Display.fillScreen(TFT_BLACK);
    drawBeltCredits((M5.Display.height()-40)/2);
  }
  const uint32_t shownAt = millis();
  const BeltBootState state = prepareBelt();
  // 用初始化时间抵扣展示时间。串口有数据、缺卡和配置异常都不能提前切屏。
  while (uint32_t(millis()-shownAt) < CreditMs) delay(5);
  Serial.printf("[联合研发] %s | 开机画面=%s 展示=%lums\n", Credits, jpeg ? "JPEG" : "文字",
                (unsigned long)(millis()-shownAt));
  startBelt(state);
}
