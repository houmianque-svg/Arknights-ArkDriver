// 青岛雀食二次元主题餐厅 × 苏牧之丶 · 联合研发
#include <initializer_list>
#include "../../firmware/belt_driver_m5_unitnfc/belt_gesture.h"
#include "../../firmware/belt_driver_m5_unitnfc/belt_music.h"

#include <cstdlib>
#undef assert
#define assert(e) do { if (!(e)) { fprintf(stderr, "FAIL line %d: %s\n", __LINE__, #e); std::exit(1); } } while(0)

using G = BeltGesture;
static void gestures() {
  for (uint32_t start : {0u, 1234u, 0xfffffff0u}) {
    for (uint32_t ms : {1u, 40u, 299u, 300u, 1999u, 2000u, 2001u, 12345u}) {
      G g;
      for (uint32_t n = 0; n < ms; n += 17) {
        assert(g.step(start + n, G::Contact, n ? 3 : 1, 42, false) == G::None);
        assert(g.armed(start+n) == (n>=2000));
      }
      auto r=g.step(start+ms,G::Lift,0,42,false);
      if (ms>=G::QuickMs) {
        assert(r==G::None);
        assert(g.step(start+ms+94,G::Empty,0,42,false)==G::None);
        r=g.step(start+ms+95,G::Empty,0,42,false);
      }
      assert(r == (ms >= 2000 ? G::Hold : G::Tap));
      assert(g.zone() == 1 && g.duration(start+ms+95) == ms);
      assert(g.step(start+ms+100,G::Contact,1,42,false) == G::None);
      assert(g.step(start+ms+115,G::Lift,1,42,false) == G::None);
      assert(g.step(start+ms+250,G::Contact,1,42,false) == G::None);
      assert(g.step(start+ms+280,G::Lift,1,42,false) == G::Tap);
    }
  }
  G writer;
  assert(writer.step(0,G::Contact,1,0,true) == G::None);
  assert(writer.step(2000,G::Contact,1,0,true) == G::Hold);
  assert(writer.step(2020,G::Lift,1,0,true) == G::None);
  assert(writer.step(2120,G::Empty,1,0,true) == G::None);
  G changed;
  assert(changed.step(50,G::Contact,1,22,false) == G::None);
  assert(changed.step(2300,G::Lift,1,49,false) == G::None);
  assert(changed.step(2400,G::Empty,1,49,false) == G::None);
}

static void contactLoss() {
  assert(G::decode(false,0,0)==G::Invalid);
  assert(G::decode(true,0x0f,0xff)==G::Invalid);
  assert(G::decode(true,1,0x80)==G::Contact);
  assert(G::decode(true,2,0x40)==G::Contact);
  assert(G::decode(true,0,0x41)==G::Lift);
  assert(G::decode(true,0,0xff)==G::Empty);
  // Hold through IRQ pulses, controller zeroes, failed reads and brief loss of contact.
  for (uint32_t start : {0u, 0xfffffcf0u}) {
    for (uint8_t zone : {1,3,4,5}) {
      G g;
      for (uint32_t t=0;t<3000;++t) {
        G::Signal s=G::Contact;
        if (t==133 || t==171) s=G::decode(true,1,0x80);
        if (t>=402 && t<469) s=G::Empty;
        if (t>=699 && t<783) s=G::Lift;
        if (t>=1500 && t<1590) s=G::Invalid;
        if (t>=1980 && t<2040) s=G::Empty;
        if (t>=2450 && t<2520) s=G::Empty;
        assert(g.step(start+t,s,zone,42,false)==G::None);
      }
      assert(g.armed(start+2999) && g.gaps()==4);
      assert(g.step(start+3000,G::Lift,0,42,false)==G::None);
      assert(g.step(start+3100,G::Empty,0,42,false)==G::Hold);
      assert(g.duration(start+3100)==3000);
      assert(g.step(start+3200,G::Empty,0,42,false)==G::None);
    }
  }
  G quick;
  assert(quick.step(100,G::Contact,1,42,false)==G::None);
  assert(quick.step(160,G::Empty,0,42,false)==G::None);
  assert(quick.step(172,G::Empty,0,42,false)==G::Tap);
  assert(quick.step(200,G::Contact,1,42,false)==G::None);
  assert(quick.step(2350,G::Contact,1,42,false)==G::None);
  assert(quick.step(2400,G::Lift,0,42,false)==G::None);
  assert(quick.step(2500,G::Empty,0,42,false)==G::Hold);
  G disconnected;
  assert(disconnected.step(10,G::Contact,1,42,false)==G::None);
  assert(disconnected.step(400,G::Invalid,0,42,false)==G::None);
  assert(disconnected.step(2800,G::Lift,0,42,false)==G::None);
  assert(disconnected.step(3000,G::Empty,0,42,false)==G::None);
}

static void mixing() {
  clockMs = 0xfffffff0u;
  BeltMusic music;
  auto& sp = M5.Speaker;
  const uint8_t a[] = {1}, b[] = {2}, action[] = {3};
  music.begin();
  music.reset();
  music.update(a, 1, BeltMusic::Home);
  advanceTime(310);
  assert(sp.active[2] == a && sp.vol[2] == BeltMusic::Home);
  for (int i = 0; i < 1000; ++i) {
    advanceTime(23);
    music.update(a, 1, BeltMusic::Home);
  }
  assert(sp.starts == 1);
  assert(music.play(action, 1, 800));
  assert(sp.active[0] == action && sp.vol[0] > 230);
  advanceTime(200);
  music.update(b, 1, BeltMusic::Waiting);
  assert(sp.vol[2] == BeltMusic::Duck && !sp.active[3]);
  advanceTime(360);
  music.update(b, 1, BeltMusic::Waiting);
  assert(sp.active[2] && sp.active[3] && sp.vol[3] == 0);
  for (int i = 0; i < 42; ++i) {
    const int old = sp.vol[2], fresh = sp.vol[3];
    advanceTime(8);
    music.update(b, 1, BeltMusic::Waiting);
    assert(sp.vol[2] <= old && sp.vol[3] >= fresh && (sp.vol[2] || sp.vol[3]));
  }
  assert(!sp.active[2] && sp.vol[3] == BeltMusic::Waiting);
  assert(music.play(action, 1, 2000));
  advanceTime(75);
  music.update(b, 1, BeltMusic::Waiting);
  assert(!sp.active[0] && sp.active[1] && sp.active[3]);
  for (int j = 0; j < 100; ++j) {
    assert(music.play(action, 1, 800));
    advanceTime(150);
    music.update(b, 1, BeltMusic::Waiting);
    assert(sp.active[3] && sp.vol[3]);
  }
  music.silenceFront();
  assert(!sp.active[0] && !sp.active[1] && sp.active[3]);
  music.update(a, 1, BeltMusic::Home);
  advanceTime(320);
  music.update(a, 1, BeltMusic::Home);
  assert(sp.active[2] == a && sp.vol[2] == BeltMusic::Home && !sp.active[3]);
  music.update(nullptr, 0, 0);
  advanceTime(260);
  music.update(nullptr, 0, 0);
  assert(!sp.active[2] && !sp.active[3]);
}
int main() {
  gestures();
  contactLoss();
  mixing();
  puts("PASS: FT6336U, dropouts, release edges, wraparound, bounce, writer, ramps, ducking, retrigger and return");
}
