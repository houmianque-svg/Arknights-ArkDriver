// 青岛雀食二次元主题餐厅 × 苏牧之丶 · 联合研发
#pragma once
#include <stdint.h>

// 把“还在接触”“控制器确认抬手”“暂时没有触点”“总线读失败”分开。
// 从按下到真正抬手只计时一次，控制器偶发丢点不会重新起算。
class BeltGesture {
 public:
  enum Result : uint8_t { None, Tap, Hold };
  enum Signal : uint8_t { Contact, Lift, Empty, Invalid };
  static constexpr uint32_t HoldMs = 2000;
  static constexpr uint32_t BounceMs = 120;
  static constexpr uint32_t LongGuardMs = 95;
  static constexpr uint32_t QuickMs = 300;

  // FT6336U: 0x02 低半字节是触点数，0x03 高两位为第一触点的事件。
  static Signal decode(bool ok, uint8_t status, uint8_t xHigh) {
    const uint8_t count = status & 0x0f;
    if (!ok || count > 2) return Invalid;
    if (count) return Contact;
    return xHigh >> 6 == 1 ? Lift : Empty;
  }

  Result step(uint32_t now, Signal signal, uint8_t zone, uint8_t context,
              bool writerOnHold) {
    if (recent_ && now - released_ >= BounceMs) recent_ = false;
    if (down_ && context != context_) consumed_ = true;
    if (signal == Contact) {
      if (!down_) {
        down_ = true;
        start_ = now;
        zone_ = zone;
        context_ = context;
        bounce_ = recent_;
        consumed_ = false;
        canWrite_ = writerOnHold && !recent_;
        gaps_ = 0;
      } else if (pending_) {
        ++gaps_;
      }
      pending_ = false;
      lastGood_ = now;
      if (!consumed_ && canWrite_ && writerOnHold && now - start_ >= HoldMs) {
        consumed_ = true;
        return Hold;
      }
      return None;
    }
    if (!down_) return None;
    if (signal == Invalid) {
      // 读不到数据时不推断抬手。长时间故障取消本次操作，禁止凭空触发。
      if (now - lastGood_ > 350) consumed_ = true;
      return None;
    }
    if (!pending_) {
      pending_ = true;
      up_ = now;
    }
    const uint32_t held = up_ - start_;
    // 短按且芯片明确上报 lift 时当轮触发。仅空读时须跨一次芯片刷新。
    // 持续按住后允许短暂的断触。判断 2 秒用第一次抬手的时间，不加确认时间。
    const uint32_t settle = held >= QuickMs ? LongGuardMs : signal == Lift ? 0 : 12;
    if (now - up_ < settle) return None;
    down_ = pending_ = false;
    recent_ = true;
    released_ = up_;
    if (consumed_ || (bounce_ && held < HoldMs)) return None;
    return held >= HoldMs ? Hold : Tap;
  }

  bool tracking() const { return down_; }
  bool armed(uint32_t now) const {
    return down_ && !consumed_ && duration(now) >= HoldMs;
  }
  uint8_t zone() const { return zone_; }
  uint32_t duration(uint32_t now) const {
    return (down_ && !pending_ ? now : up_) - start_;
  }
  uint16_t gaps() const { return gaps_; }

 private:
  uint32_t start_ = 0, released_ = 0, lastGood_ = 0, up_ = 0;
  uint8_t zone_ = 0, context_ = 0;
  uint16_t gaps_ = 0;
  bool down_ = false, pending_ = false, recent_ = false, consumed_ = false;
  bool bounce_ = false, canWrite_ = false;
};
