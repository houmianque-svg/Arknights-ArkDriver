// 青岛雀食二次元主题餐厅 × 苏牧之丶 · 联合研发
#include <cstdio>
#include <initializer_list>
#include "../../firmware/belt_driver_m5_unitnfc/belt_startup.cpp"

static BeltBootState result;
static uint32_t preload, shownAt;
static int calls;
BeltBootState prepareBelt() {
  assert(M5.Display.visible() && calls++ == 0);
  shownAt = millis();
  delay(preload);
  return result;
}
void startBelt(BeltBootState state) {
  assert(M5.Display.visible() && state == result && calls++ == 1 && Serial.logged);
  const auto elapsed = uint32_t(millis() - shownAt);
  assert(elapsed >= 2000 && elapsed >= preload);
  assert(preload >= 2000 ? elapsed == preload : elapsed < 2005);
}
int main() {
  int cases = 0;
  for (auto state : {BeltBootState::Ready, BeltBootState::MissingCard, BeltBootState::MissingConfig})
  for (bool decode : {true, false})
  for (bool serial : {true, false})
  for (uint32_t start : {0u, 0xffffff00u})
  for (uint32_t ms : {0u, 105u, 1999u, 2000u, 3100u}) {
    now = start;
    Serial = {serial, false};
    M5.Display = {decode, false, 0};
    result = state;
    preload = ms;
    calls = 0;
    setup();
    assert(calls == 2);
    ++cases;
  }
  std::printf("PASS %d boot cases\n", cases);
}
