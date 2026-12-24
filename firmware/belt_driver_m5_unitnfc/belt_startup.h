// 青岛雀食二次元主题餐厅 × 苏牧之丶 · 联合研发
#pragma once
#include <stdint.h>

constexpr uint8_t BRIGHT_ACTIVE = 90;
enum class BeltBootState : uint8_t { Ready, MissingCard, MissingConfig };

// 预载阶段不绘制界面。显示权在启动页结束后交给业务代码。
BeltBootState prepareBelt();
void startBelt(BeltBootState state);
void drawBeltCredits(int y);
