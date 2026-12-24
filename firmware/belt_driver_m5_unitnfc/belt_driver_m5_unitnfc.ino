/*
 * =====================================================================
 *  明日方舟通行证 · NFC 变身腰带  固件 v3.9.3
 *  青岛雀食二次元主题餐厅 × 苏牧之丶 · 联合研发
 *  M5Stack CoreS3 + 官方Unit NFC(ST25R3916) + 屏幕光效 + WS2812灯带
 * =====================================================================
 *  v3.9.3 独立启动入口固定联合署名，写卡界面可查看原项目研发者。
 *  v3.9.2 触摸复核防止长按被拆成点按，按满 2 秒提示松手解除。
 *  v3.9.1 读卡提示异步恢复，缓存画面位置，精简重复读卡。
 *  v3.9.0 抬手判定、连续配乐、开机预载、全屏预解码。
 *  v3.8.7 内置联合研发开机画面，与 TF 卡和 NFC 初始化并行，仅在启动时显示。
 *  v3.8.6 可选 loopBgm，等待动画从预载缓存循环播放同名音乐。
 *  v3.8.5 变身后屏幕主体在首次松手时触发必杀，防抖仅抑制重复触发。
 *  v3.8.4 实拍模式: 干员 op.json 顶层 "camera": true 隐藏动画状态条，
 *         320×240 满屏帧直接覆盖上段，底边三键仍可操作。默认关闭。
 *  v3.8.3 音频缓冲保护、触摸分流、写卡校验、USB传输保护、状态栏布局
 *  v3.8.2 修触摸瞬断: isPressed短暂丢信号(<120ms)不清长按计时/不误判点按
 *         (症状: 长按解除失效+按住时连发必杀; 真机日志实锤修复)
 *  v3.8.1 修默认路径不放动画: defaultAction的7个带段触发漏设animMode=1
 *         (v3.7重构引入: 无op.json的角色永远只出声——朋友AI实测发现);
 *         带op.json的角色不受影响(覆盖路径显式设mode)
 *  v3.8 USB直传: 内置_sd_serialup协议(PING/SIZE/MKDIR/PUT2/RST), 素材工坊
 *         "USB刷入"按钮数据线直传素材, 免读卡器; 收到命令冻结游戏进传输模式,
 *         RST重启生效; Serial改2M(名义)+15ms读行超时
 *  v3.7.1 修预载饿死: 动画期预载保护窗口35→50ms(原值恒被帧解码+NFC探测
 *         挤过, 动画期间预载零进度, 音效全退化为触发时同步读卡62~576ms卡顿);
 *         预载队列重排=待机→变身→三键→确认→必杀→解除→语音, 变身音不再排队尾;
 *         真机验证: 全部音效缓存命中, 触发出声延迟≤2ms
 *  v3.7 op.json: 每个干员文件夹可放 op.json 覆盖任意"状态.事件"的
 *         声音/动画/灯效/爆闪/下一状态, 并支持任意命名的音效池;
 *         触发逻辑全部数据驱动(内置默认=原v3.6行为), 不放op.json零变化;
 *         支持 // # 注释和尾逗号; 依赖库 ArduinoJson
 *  v3.6 常动画面+状态条: 有角色的所有状态持续idle动画(反悔/无效卡恢复不再落静态UI);
 *         动画底部叠加状态条(角色名+状态+下一步提示); IDLE屏副标题呼吸动画
 *  v3.5 流畅动画: 15fps(源30fps隔帧) + 帧只存角色区域(box.txt偏移, 解码量-57%)
 *         + 预取双缓冲(到点只解码零IO) + NFC探测40→25ms + 预载避开帧截止窗口
 *  v3.4 音画同步: 触发时语音先启动、动画紧随(同帧对齐);
 *         帧数缓存+开机预热, 触发不再逐帧SD.exists; 音效(含语音)后台分块预载
 *  状态机:
 *    IDLE ──刷卡──▶ STANDBY(选定角色) ──点屏──▶ CONFIRMED ──再刷卡──▶ TRANSFORMED
 *    TRANSFORMED: 按A/B/C=attackA/B/C.wav | 点屏=必杀(finisher1~N随机)
 *                 刷有效卡=切到该卡并播随机语音(voice1~N) | 按满2秒后松手=解除
 *    任意状态刷无效卡: 红屏ACCESS DENIED + error.wav, 恢复原状态
 *    写卡模式: IDLE下长按屏幕2秒
 *
 *  TF卡(FAT32)结构(每角色一个文件夹, WAV 16bit PCM 单声道 44100Hz推荐/22050兼容):
 *    /swire/standby.wav     刷卡选定时的待机音效
 *    /swire/confirm1.wav …  确认音效(随机池)
 *    /swire/transform.wav   变身
 *    /swire/attackA.wav attackB.wav attackC.wav   三键攻击音
 *    /swire/finisher1.wav … finisherN.wav         必杀(随机池)
 *    /swire/voice1.wav … voiceN.wav               随机语音池
 *    /swire/release.wav     解除
 *    /swire/op.json         (可选)本干员行为覆盖: 触发逻辑/音效池/动画/灯效, 见下方引擎
 *    /error.wav             无效卡提示
 *    /belt.cfg              配置(角色表/音量/灯带; 条数按文件自动计数)
 *
 *  键位: A/B/C = 屏幕底边隐形触摸区(左/中/右) —— SE无实体键, 真机已验证
 *
 *  开发环境: 开发板 "M5Stack-CoreS3"; 库: M5Unified, M5Utility,
 *  M5UnitUnified, M5Unit-NFC, Adafruit NeoPixel, ArduinoJson
 * =====================================================================
 */

#include <M5Unified.h>
#include "belt_startup.h"
#include "belt_gesture.h"
#include <M5UnitUnified.h>
#include <M5UnitUnifiedNFC.h>
#include <M5Utility.h>
#include <Wire.h>
#include "FS.h"
#include "SD.h"
#include "SPI.h"
#include "esp_heap_caps.h"
#include <Adafruit_NeoPixel.h>
#include <ArduinoJson.h>
#include "belt_video.h"
#include "belt_music.h"

using namespace m5::nfc::a;
using namespace m5::nfc::ndef;

/* ==================== 配置(SD卡 /belt.cfg 可覆盖) ==================== */

#define MAX_CARDS   16
#define LED_ENABLE  1
#define CFG_PATH    "/belt.cfg"

struct Card {
  char     name[24];         // 写进贴纸的角色名(建议英文代号)
  char     dir[24];          // TF卡音频文件夹
  uint32_t color;            // 主题色 0xRRGGBB
  uint8_t  voiceCount;       // voiceN.wav 条数 (cfg不填=按文件自动计数)
  uint8_t  finisherCount;    // finisherN.wav 条数 (同上)
  uint8_t  confirmCount;     // confirmN.wav 条数 (同上)
};
Card     cards[MAX_CARDS];
uint8_t  cardCount = 0;

uint8_t  cfgVolume    = 200;
uint8_t  cfgLedOn     = 1;      // belt.cfg LED=0 可整体关灯带(SE没接灯带可关)
int32_t  cfgLedPin    = 9;
int32_t  cfgLedCount  = 12;
int32_t  cfgLedBright = 96;
uint32_t cfgCooldown  = 1200;
bool     cfgCameraIdle = false;  // 拍摄用空场，仍可刷卡和长按写卡

const uint32_t LONGPRESS_MS = BeltGesture::HoldMs;
const uint32_t SCREEN_DIM_MS = 15000;
const uint8_t  BRIGHT_DIM    = 8;
/* ==================================================================== */

m5::unit::UnitUnified Units;
m5::unit::UnitNFC     unit{};
m5::nfc::NFCLayerA    nfc_a{unit};

enum BeltState : uint8_t { ST_IDLE, ST_STANDBY, ST_CONFIRMED, ST_TRANSFORMED };
BeltState state        = ST_IDLE;
int8_t    activeCard   = -1;
uint32_t  lastTapMs    = 0;
uint32_t  lastActiveMs = 0;
uint32_t  screenFlashStart = 0;
bool deniedActive = false;
uint32_t deniedStart = 0;
char deniedResume[56] = {};

static uint8_t* s_buf = nullptr;
static size_t   s_cap = 0;

/* ---------- 小工具 ---------- */

char* strTrim(char* s) {
  size_t len = strlen(s);
  while (len && (unsigned char)s[len - 1] <= ' ') s[--len] = 0;
  char* p = s;
  while (*p && (unsigned char)*p <= ' ') p++;
  if (p != s) memmove(s, p, strlen(p) + 1);
  return s;
}
void strUpper(char* s) {
  for (; *s; s++) *s = toupper((unsigned char)*s);
}

/* ---------- 配置文件 ---------- */

// 统计 dir 下 "前缀N.wav" 的最大N (自动计数用)
uint8_t countFiles(const char* dir, const char* prefix) {
  char path[64];
  uint8_t n = 0;
  for (uint8_t i = 1; i <= 99; i++) {
    snprintf(path, sizeof(path), "%s/%s%d.wav", dir, prefix, i);
    if (!SD.exists(path)) break;
    n = i;
  }
  return n;
}

bool loadConfig() {
  File f = SD.open(CFG_PATH);
  if (!f) return false;
  cardCount = 0;
  char line[160];
  while (f.available()) {
    int n = f.readBytesUntil('\n', line, sizeof(line) - 1);
    line[n] = 0;
    char* s = strTrim(line);
    if (*s == '#' || *s == 0) continue;
    char* eq = strchr(s, '=');
    if (!eq) continue;
    *eq = 0;
    char* key = strTrim(s);
    char* val = strTrim(eq + 1);
    strUpper(key);
    if      (!strcmp(key, "VOLUME"))     cfgVolume    = constrain(atoi(val), 0, 255);
    else if (!strcmp(key, "LED"))        cfgLedOn     = atoi(val) ? 1 : 0;
    else if (!strcmp(key, "LED_COUNT"))  cfgLedCount  = atoi(val);
    else if (!strcmp(key, "LED_PIN"))    cfgLedPin    = atoi(val);
    else if (!strcmp(key, "LED_BRIGHT")) cfgLedBright = constrain(atoi(val), 0, 255);
    else if (!strcmp(key, "COOLDOWN"))   cfgCooldown  = (uint32_t)max(0, atoi(val));
    else if (!strcmp(key, "CAMERA_IDLE")) cfgCameraIdle = atoi(val) == 1;
    else if (cardCount < MAX_CARDS) {
      // 角色行:  NAME=文件夹,主题色[,语音条数,必杀条数,确认条数]
      // 条数全部可选——不填就按文件夹里的实际文件数自动计数
      char* hash = strchr(val, '#'); if (hash) *hash = 0;
      val = strTrim(val);
      char* v1 = val;
      char* v2 = strchr(val, ','); if (!v2) continue; *v2 = 0; v2++;
      char* v3 = strchr(v2, ',');                  // 第3~5段全部可选
      if (v3) { *v3 = 0; v3++; }
      char* v4 = v3 ? strchr(v3, ',') : nullptr;
      char* v5 = v4 ? strchr(v4 + 1, ',') : nullptr;
      if (v4) *v4 = 0;
      if (v5) *v5 = 0;
      Card& c = cards[cardCount];
      strTrim(v1);
      if (!*key || strlen(key) >= sizeof(c.name) || strlen(v1) >= sizeof(c.dir)) {
        Serial.printf("[配置] 跳过空名或超长的角色行 %s\n", key);
        continue;
      }
      strncpy(c.name, key, sizeof(c.name) - 1); c.name[sizeof(c.name)-1] = 0;
      strncpy(c.dir,  strTrim(v1), sizeof(c.dir) - 1); c.dir[sizeof(c.dir)-1] = 0;
      c.color        = (uint32_t)strtol(strTrim(v2), NULL, 0);
      // 限制为自动计数相同范围，避免 255 让 uint8_t 预载循环回绕。
      c.voiceCount    = v3 ? constrain(atoi(strTrim(v3)), 0, 99) : 0;
      c.finisherCount = v4 ? constrain(atoi(strTrim(v4 + 1)), 0, 99) : 0;
      c.confirmCount  = v5 ? constrain(atoi(strTrim(v5 + 1)), 0, 99) : 0;
      if (c.dir[0] == '/') cardCount++;
    }
  }
  f.close();
  if (cardCount == 0) return false;
  if (cfgLedCount <= 0 || cfgLedCount > 65535 / 3 || cfgLedPin < 0 || cfgLedPin >= GPIO_NUM_MAX)
    cfgLedOn = 0;
  // 自动计数: cfg没填条数的角色, 按文件夹实际文件数统计
  for (uint8_t i = 0; i < cardCount; i++) {
    Card& c = cards[i];
    if (c.voiceCount == 0)    c.voiceCount    = countFiles(c.dir, "voice");
    if (c.finisherCount == 0) c.finisherCount = countFiles(c.dir, "finisher");
    if (c.confirmCount == 0)  c.confirmCount  = countFiles(c.dir, "confirm");
    Serial.printf("[角色] %s 语音%d 必杀%d 确认%d\n",
                  c.name, c.voiceCount, c.finisherCount, c.confirmCount);
  }
  return cardCount > 0;
}

/* ---------- UID绑定(克隆贴纸兜底) ---------- */

// ISO14443-A 的 UID 最长 10 字节，不能把不同卡截成同一个前缀。
struct UidBind { char uid[21]; char name[24]; };
UidBind  uidBinds[MAX_CARDS * 2];
uint8_t  uidBindCount = 0;
const char UID_MAP[] = "/uidmap.cfg";
const char UID_TMP[] = "/uidmap.tmp";
const char UID_BAK[] = "/uidmap.bak";
bool uidMapWritable = true;

void loadUidMap() {
  uidBindCount = 0;
  uidMapWritable = true;
  // 上次若断电在两次改名之间，恢复已提交的表，不采信未提交的临时文件。
  const char* path = UID_MAP;
  if (!SD.exists(UID_MAP)) {
    if (!SD.exists(UID_BAK)) return;
    if (!SD.rename(UID_BAK, UID_MAP)) {
      path = UID_BAK;
      uidMapWritable = false;
    }
  }
  File f = SD.open(path);
  if (!f) { uidMapWritable = false; return; }
  char line[96];
  while (f.available()) {
    int n = f.readBytesUntil('\n', line, sizeof(line) - 1);
    line[n] = 0;
    if (n == sizeof(line) - 1) { uidMapWritable = false; break; }
    strTrim(line);
    if (!line[0] || line[0] == '#') continue;
    char* eq = strchr(line, '=');
    if (!eq) { uidMapWritable = false; continue; }
    *eq = 0;
    char* uid = strTrim(line);
    char* nm  = strTrim(eq + 1);
    strUpper(nm);
    if (!strncasecmp(uid, "0x", 2)) uid += 2;
    if (!uid[0] || !nm[0] || strlen(uid) >= sizeof(uidBinds[0].uid)
        || strlen(nm) >= sizeof(uidBinds[0].name) || uidBindCount >= MAX_CARDS * 2) {
      uidMapWritable = false;  // 避免下次改绑时覆盖未完整读入的表
      continue;
    }
    strcpy(uidBinds[uidBindCount].uid, uid);
    strcpy(uidBinds[uidBindCount].name, nm);
    uidBindCount++;
  }
  if (f.position() != f.size()) uidMapWritable = false;
  f.close();
  if (!uidMapWritable) Serial.println("[UID] 表异常或超限，本次只读");
}

bool saveUidMap() {
  if (!uidMapWritable) return false;
  File f = SD.open(UID_TMP, FILE_WRITE);
  if (!f) return false;
  bool ok = true;
  for (int i = 0; i < uidBindCount; i++) {
    const auto& entry = uidBinds[i];
    if (f.printf("%s=%s\n", entry.uid, entry.name) != strlen(entry.uid) + strlen(entry.name) + 2) {
      ok = false;
      break;
    }
  }
  f.close();
  // FAT 缓存可能到 close 才落盘。回读比对完整内容后才替换正式文件。
  if (!ok) return false;
  f = SD.open(UID_TMP);
  if (!f) return false;
  for (int i = 0; i < uidBindCount; i++) {
    char expected[48], actual[48];
    size_t len = snprintf(expected, sizeof(expected), "%s=%s\n", uidBinds[i].uid, uidBinds[i].name);
    if (len >= sizeof(expected) || f.read((uint8_t*)actual, len) != len || memcmp(expected, actual, len)) {
      ok = false;
      break;
    }
  }
  ok = ok && f.position() == f.size();
  f.close();
  if (!ok) return false;
  bool hadMap = SD.exists(UID_MAP);
  if (SD.exists(UID_BAK) && (!hadMap || !SD.remove(UID_BAK))) return false;
  if (hadMap && !SD.rename(UID_MAP, UID_BAK)) return false;
  if (!SD.rename(UID_TMP, UID_MAP)) {
    if (hadMap && !SD.rename(UID_BAK, UID_MAP)) uidMapWritable = false;
    return false;
  }
  if (hadMap) SD.remove(UID_BAK);
  return true;
}

int8_t findCardByUid(const char* uid) {
  if (!uid[0]) return -1;
  for (int i = 0; i < uidBindCount; i++)
    if (!strcasecmp(uid, uidBinds[i].uid))
      for (int c = 0; c < cardCount; c++)
        if (!strcasecmp(uidBinds[i].name, cards[c].name)) return c;
  return -1;
}

// 返回空指针表示成功，非空为屏幕错误提示。name 为空时清除旧的本机覆盖。
const char* bindUid(const char* uid, const char* name) {
  if (!uid[0] || strlen(uid) >= sizeof(uidBinds[0].uid)) return "NO UID";
  uint8_t i = 0;
  while (i < uidBindCount && strcasecmp(uid, uidBinds[i].uid)) ++i;
  const uint8_t oldCount = uidBindCount;
  if (!name && i == oldCount) return nullptr;
  if (i == oldCount && oldCount >= MAX_CARDS * 2) return "UID TABLE FULL";
  if (!uidMapWritable) return "UID MAP ERROR";
  const UidBind previous = uidBinds[i];
  if (!name) {
    uidBinds[i] = uidBinds[--uidBindCount];
  } else {
    if (strlen(name) >= sizeof(previous.name)) return "NAME TOO LONG";
    strcpy(uidBinds[i].uid, uid);
    strcpy(uidBinds[i].name, name);
    if (i == oldCount) uidBindCount++;
  }
  if (saveUidMap()) return nullptr;
  uidBinds[i] = previous;
  uidBindCount = oldCount;
  return "UID SAVE FAIL";
}

/* ---------- 动画播放器(TF卡 JPG帧序列, 15fps) ---------- */

struct AnimStep { char dir[56]; uint8_t loops; };    // loops: 1=播一遍 3=三遍 255=无限
AnimStep animQ[6];
uint8_t  animQLen = 0, animQHead = 0;
char     animDir[56];
uint16_t animFrame = 0, animFrames = 0;
uint8_t  animLoopLeft = 0;
uint32_t animEpoch = 0;
bool     animOn = false;
bool     animCamera = false;                 // 由触发角色决定，解除动画期间 activeCard 已清空
bool     animFirstDrawn = false;             // 调试: 段首帧上屏打点
// 每秒 15 帧。截止时间按 1/3 ms 保存余数，不把轮询和解码耗时累加到下一帧。
uint32_t animDue = 0;
uint8_t animThird = 0;
uint16_t animBoxX = 0, animBoxY = 0;                // 角色区域屏幕偏移(box.txt)
bool     animNeedBg = false;                        // 段首帧画前先铺底色(同帧完成不闪屏)
uint16_t animBg = 0;                                // 底色RGB565, setup里算

// 帧字节缓冲×2: 一个在屏上解, 一个预取下一帧 -> 到点零IO只解码
struct FrameBuf {
  uint8_t* buf = nullptr; size_t size = 0, cap = 0;
  char dir[56]; uint16_t frame = 0; bool valid = false;
};
FrameBuf fbDraw, fbNext;
BeltVideo video;

// 目录帧数缓存: 首次计数后记住(SD内容运行期不变), 触发动画不再逐帧SD.exists卡顿
struct DirCount { char dir[56]; uint16_t n, x, y; };
DirCount dirCounts[MAX_CARDS * 8];
uint8_t  dirCountN = 0;

void readFrameBox(const char* dir, uint16_t& x, uint16_t& y) {
  x = y = 0;
  char path[72], line[32];
  snprintf(path, sizeof(path), "%s/box.txt", dir);
  File file = SD.open(path);
  if (!file) return;
  // 按文件长度读，末尾没有换行的 box.txt 也不会等 Stream 超时。
  const size_t bytes = file.read(reinterpret_cast<uint8_t*>(line), sizeof(line) - 1);
  if (!bytes || bytes >= sizeof(line)) return;
  line[bytes] = '\0';
  int bx = -1, by = -1;
  if (sscanf(line, "%d %d", &bx, &by) == 2 &&
      bx >= 0 && bx < M5.Display.width() && by >= 0 && by < M5.Display.height()) {
    x = (uint16_t)bx;
    y = (uint16_t)by;
  }
}

uint16_t frameInfo(const char* dir, uint16_t& x, uint16_t& y) {
  for (uint8_t i = 0; i < dirCountN; i++) {
    const auto& entry = dirCounts[i];
    if (!strcmp(dir, entry.dir)) {
      x = entry.x;
      y = entry.y;
      return entry.n;
    }
  }
  // 每个目录只读一次。FAT 返回顺序未必连续，以第一个缺号为界。
  uint8_t found[125] = {};
  File folder = SD.open(dir);
  const bool directory = folder && folder.isDirectory();
  if (directory) {
    while (true) {
      bool isDir = false;
      const String entry = folder.getNextFileName(&isDir);
      if (!entry.length()) break;
      const char* file = strrchr(entry.c_str(), '/');
      file = file ? file + 1 : entry.c_str();
      if (isDir || strlen(file) != 8 || (file[0] != 'f' && file[0] != 'F') ||
          strcasecmp(file+4, ".jpg") || !isdigit((unsigned char)file[1]) ||
          !isdigit((unsigned char)file[2]) || !isdigit((unsigned char)file[3])) continue;
      const unsigned k = (file[1]-'0')*100 + (file[2]-'0')*10 + file[3]-'0';
      found[k >> 3] |= (1u << (k & 7));
    }
    folder.close();
  }
  uint16_t n = 0;
  while (n < 999 && (found[(n+1)>>3] & (1u << ((n+1)&7)))) ++n;
  // 目录枚举被中断时，逐文件读完余下的连续序列。
  if (directory) {
    char p[72];
    while (n < 999) {
      snprintf(p, sizeof(p), "%s/f%03d.jpg", dir, n+1);
      if (!SD.exists(p)) break;
      ++n;
    }
  }
  x = y = 0;
  if (n) readFrameBox(dir, x, y);
  if (dirCountN < MAX_CARDS * 8) {
    auto& entry = dirCounts[dirCountN++];
    strlcpy(entry.dir, dir, sizeof(entry.dir));
    entry.n = n;
    entry.x = x;
    entry.y = y;
  }
  return n;
}

uint16_t countFrames(const char* dir) {              // f001.jpg .. f999.jpg
  uint16_t x, y;
  return frameInfo(dir, x, y);
}

bool loopBgm = false;
BeltMusic music;
void animQueueClear() {
  deniedActive = false;             // 新动作优先，旧提示不能在稍后覆盖它
  ++animEpoch;
  animQLen = 0; animQHead = 0; animOn = false;
  animDue = millis(); animThird = 0;
}

void animEnqueue(const char* dir, uint8_t loops) {
  if (animQLen >= 6) return;
  strlcpy(animQ[animQLen].dir, dir, sizeof(animQ[animQLen].dir));
  animQ[animQLen].loops = loops;
  animQLen++;
}

void animStartNext() {                               // 取下一段; 队列空则回UI画面
  animOn = false;
  while (animQHead < animQLen) {
    strlcpy(animDir, animQ[animQHead].dir, sizeof(animDir));
    animLoopLeft = animQ[animQHead].loops;
    animQHead++;
    animFrames = frameInfo(animDir, animBoxX, animBoxY);
    if (animFrames == 0) continue;                   // 段缺失→跳过
    animFrame = 1;
    animOn = true;
    animFirstDrawn = false;
    Serial.printf("[动画] 段=%s 帧=%u t=%lu\n", animDir, animFrames, millis());
    animNeedBg = true;                               // 首帧画前铺底色(与首帧同tick, 不闪)
    return;
  }
  animQLen = 0;
  animQHead = 0;
  uiRestore();                                       // 动画放完回到状态画面
}

// 不依赖 box.txt 声明的宽高。跳过 APP、量化表等段，核对基线 JPEG 的实际尺寸。
// 这里只决定首帧是否预先清屏；解码结果仍以 drawJpg 的返回值为准。
bool isScreenJpeg(const uint8_t* data, size_t size) {
  if (size < 4 || data[0] != 0xff || data[1] != 0xd8 ||
      data[size - 2] != 0xff || data[size - 1] != 0xd9) return false;
  size_t pos = 2;
  while (pos < size && data[pos] == 0xff) {
    while (pos < size && data[pos] == 0xff) ++pos;
    if (size - pos < 3) return false;
    const uint8_t marker = data[pos++];
    const size_t len = (data[pos] << 8) | data[pos + 1];
    if (len < 2 || len > size - pos) return false;
    if (marker == 0xc0) {
      if (len < 8 || data[pos + 2] != 8) return false;
      const int h = (data[pos + 3] << 8) | data[pos + 4];
      const int w = (data[pos + 5] << 8) | data[pos + 6];
      return w == M5.Display.width() && h == M5.Display.height();
    }
    if (marker == 0xda || marker == 0xd9) return false;
    pos += len;
  }
  return false;
}

// 主循环负责 SPI。将下一帧放到另一块缓冲区，让 JPEG 解码与当前帧刷屏重叠。
void prefetchFrame(uint16_t frame) {
  fbNext.valid = false;
  if (animCamera && frame == 1 && !animBoxX && !animBoxY && video.intro(animDir)) return;
  if (!fbNext.buf || fbNext.cap < 65536) {
    free(fbNext.buf);
    fbNext.cap = 65536;
    fbNext.buf = (uint8_t*)heap_caps_malloc(fbNext.cap, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  }
  if (!fbNext.buf) return;
  const bool second = animCamera && frame == 2 && !animBoxX && !animBoxY;
  size_t sz = second ? video.recallSecond(animDir, fbNext.buf, fbNext.cap) : 0;
  if (!sz) {
    char p[72];
    snprintf(p, sizeof(p), "%s/f%03d.jpg", animDir, frame);
    File f = SD.open(p);
    if (!f) return;
    sz = f.size();
    if (!sz || sz > fbNext.cap || f.read(fbNext.buf, sz) != sz) return;
    f.close();
    if (second) video.rememberSecond(animDir, fbNext.buf, sz);
  }
  strlcpy(fbNext.dir, animDir, sizeof(fbNext.dir));
  fbNext.frame = frame;
  fbNext.size = sz;
  fbNext.valid = true;
  if (animCamera && !animBoxX && !animBoxY && isScreenJpeg(fbNext.buf, sz))
    video.queue(animDir, frame, fbNext.buf, sz);
}

void animUpdate() {
  if (!animOn) return;
  const uint32_t now = millis();
  const int32_t lag = (int32_t)(now - animDue);
  if (lag < 0) return;
  if (animFrame > animFrames) { animStartNext(); return; }  // 实拍尾帧停留满一个帧周期
  // 大画幅解码或读卡慢时跳过已经错过的中间帧，保留段首、末帧。
  const uint32_t skipped = animFirstDrawn ?
    min((uint32_t)(animFrames - animFrame), (uint32_t)lag * 3U / 200U) : 0;
  animFrame += skipped;
  const uint32_t thirds = animThird + 200U * (skipped + 1);
  animDue += thirds / 3;
  animThird = thirds % 3;
  // -- 1.取当前帧字节: 预取命中则零IO --
  const uint8_t* prepared = animCamera && !animBoxX && !animBoxY ? video.get(animDir, animFrame) : nullptr;
  if (prepared) {
    fbDraw.valid = false;
    fbNext.valid = false;
  } else if (fbNext.valid && fbNext.frame == animFrame && !strcmp(fbNext.dir, animDir)) {
    FrameBuf t = fbDraw; fbDraw = fbNext; fbNext = t;   // 交换
    fbNext.valid = false;
  } else {
    fbDraw.valid = false;                             // 防止加载失败时用到旧帧
    char p[72];
    snprintf(p, sizeof(p), "%s/f%03d.jpg", animDir, animFrame);
    File f = SD.open(p);
    if (f) {
      size_t sz = f.size();
      if (sz && sz <= 65536) {
        if (!fbDraw.buf || sz > fbDraw.cap) {
          if (fbDraw.buf) free(fbDraw.buf);
          fbDraw.cap = 65536;
          fbDraw.buf = (uint8_t*)heap_caps_malloc(fbDraw.cap, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        }
        if (fbDraw.buf && f.read(fbDraw.buf, sz) == sz) {
          strlcpy(fbDraw.dir, animDir, sizeof(fbDraw.dir));
          fbDraw.frame = animFrame; fbDraw.size = sz; fbDraw.valid = true;
        }
      }
      f.close();
    }
  }
  // -- 2.实拍满屏帧直接覆盖，局部帧、缺帧和解码失败时仍有底色兜底 --
  const bool full = prepared || (animCamera && fbDraw.valid && !animBoxX && !animBoxY &&
                                 isScreenJpeg(fbDraw.buf, fbDraw.size));
  if (animNeedBg && !full) M5.Display.fillScreen(animBg);
  // CPU0 解下一帧时 CPU1 用 DMA 输出当前帧。冷启动不让下一帧的读卡拖延首帧。
  const bool ahead = prepared && animFrame < animFrames &&
                     (animFirstDrawn || video.primed(animDir));
  if (ahead) {
    prefetchFrame(animFrame + 1);
    // TF 读完立即再采一次手势。若动作已切段，丢掉旧图，避免过期帧和旧指针。
    const uint32_t epoch = animEpoch;
    M5.update();
    pollScreenAction();
    if (animEpoch != epoch) return;
  }
  if (prepared) video.draw(prepared);
  else if (fbDraw.valid && !(full && video.drawCold(fbDraw.buf, fbDraw.size)) &&
           !M5.Display.drawJpg(fbDraw.buf, fbDraw.size, animBoxX, animBoxY) && animCamera)
    M5.Display.fillScreen(animBg);
  animNeedBg = full;  // 若满屏帧之后混入裁切帧，需要重新铺底
  if (!animFirstDrawn) { animFirstDrawn = true; Serial.printf("[首帧] %s t=%lu\n", animDir, millis()); }
  if (!animCamera) drawStatusBar();
  drawHoldCue();
  // -- 3.推进(循环/下一段) --
  animFrame++;
  if (animFrame > animFrames) {
    if (animLoopLeft == 255 || animLoopLeft > 1) {
      if (animLoopLeft != 255) animLoopLeft--;
      animFrame = 1;
    } else if (animCamera && animQHead == animQLen) {
      return;  // 避免最后一帧刚画完就被 uiRestore() 覆盖
    } else {
      animStartNext();
    }
  }
  if (animOn && !ahead) prefetchFrame(animFrame);
}

// 两段式场景: a段(loopsA遍)后接b段(loopsB遍, 可空); 任一段不存在返回false走旧UI
bool animCharScene(int8_t idx, const char* a, uint8_t la, const char* b, uint8_t lb) {
  if (idx < 0 || idx >= cardCount) return false;
  char d[48];
  snprintf(d, sizeof(d), "%s/anim/%s", cards[idx].dir, a);
  if (countFrames(d) == 0) return false;
  animQueueClear();
  animEnqueue(d, la);
  if (b) {
    snprintf(d, sizeof(d), "%s/anim/%s", cards[idx].dir, b);
    if (countFrames(d) > 0) animEnqueue(d, lb);
  }
  animStartNext();
  return true;
}

/* ---------- 光效(WS2812) ---------- */

#if LED_ENABLE
Adafruit_NeoPixel strip(1, 2, NEO_GRB + NEO_KHZ800);

enum LedFx : uint8_t { FX_IDLE, FX_TRANSFORM, FX_FINISHER, FX_RELEASE, FX_DENIED };
uint8_t  ledFx      = FX_IDLE;
uint32_t ledFxStart = 0;
uint32_t ledColor   = 0x4FC3F7;

uint32_t dimColor(uint32_t c, uint8_t pct) {
  uint8_t r = ((c >> 16) & 0xFF) * pct / 100;
  uint8_t g = ((c >> 8) & 0xFF) * pct / 100;
  uint8_t b = (c & 0xFF) * pct / 100;
  return strip.Color(r, g, b);
}
uint32_t toWhite(uint32_t c) {
  uint8_t r = ((c >> 16) & 0xFF), g = ((c >> 8) & 0xFF), b = (c & 0xFF);
  return strip.Color(r + (255 - r) * 3 / 5, g + (255 - g) * 3 / 5, b + (255 - b) * 3 / 5);
}
void ledSetFx(uint8_t fx, uint32_t color) {
  if (!cfgLedOn) return;
  ledFx = fx; ledFxStart = millis();
  if (color) ledColor = color;
}

// 15 fps 实拍时间线。两侧向中心聚光，亮度只做连续过渡，不用频闪。
uint8_t ledPeak(uint32_t t, int center, int halfWidth) {
  int delta = abs((int)t - center);
  return delta >= halfWidth ? 0 : 100 - delta * 100 / halfWidth;
}

void cameraLights(uint32_t t) {
  const uint32_t amber = 0xFF982B;
  if (ledFx == FX_TRANSFORM && t < 5000) {
    const uint32_t c = t < 2467 ? amber : ledColor;
    const int peak = max(ledPeak(t, 1200, 330), max(ledPeak(t, 2467, 420), ledPeak(t, 4400, 470)));
    for (int i = 0; i < cfgLedCount; ++i) {
      const int edge = min(i, (int)cfgLedCount - i - 1);
      const int delayMs = 2 * edge * 900 / cfgLedCount;
      const int wave = ledPeak(t, delayMs + (t < 2467 ? 200 : 2550), 420);
      strip.setPixelColor(i, dimColor(c, 25 + max(wave, peak) * 3 / 4));
    }
  } else if (ledFx == FX_FINISHER && t < 4400) {
    const int peak = max(ledPeak(t, 1200, 620), ledPeak(t, 2867, 1100));
    strip.fill(dimColor(ledColor, 28 + peak * 7 / 10));
  } else if (ledFx == FX_RELEASE) {
    if (t >= 2000) strip.clear();
    else strip.fill(dimColor(t < 930 ? ledColor : amber, (2000 - t) * 60 / 2000));
  } else {
    ledFx = FX_IDLE;
    uint8_t b = 24 + (uint8_t)(8 * (1 - cos(t * 0.002618)));
    strip.fill(dimColor(state == ST_TRANSFORMED ? ledColor : amber, b));
  }
}

void ledUpdate() {
  if (!cfgLedOn) return;
  uint32_t t = millis() - ledFxStart;
  if (ledFx != FX_DENIED) {
    if (state == ST_IDLE && !animOn && cfgCameraIdle) {
      strip.clear(); strip.show(); return;
    }
    if (animCamera && animOn) {
      cameraLights(t); strip.show(); return;
    }
  }
  switch (ledFx) {
    case FX_IDLE: {
      uint8_t b = 10 + (uint8_t)(10 * (0.5 + 0.5 * sin(t * 0.004)));
      strip.fill(dimColor(0x2A4D6E, b));
      break;
    }
    case FX_TRANSFORM:
      if (t < 1800) {
        int lit = (int)(cfgLedCount * t / 1800.0);
        for (int i = 0; i < cfgLedCount; i++)
          strip.setPixelColor(i, i < lit ? ledColor : 0);
      } else if (t < 2400) {
        strip.fill(((t / 90) % 2) == 0 ? ledColor : 0);
      } else { ledSetFx(FX_IDLE, 0); strip.fill(dimColor(0x2A4D6E, 15)); }
      break;
    case FX_FINISHER:
      if (t < 3600) {
        uint8_t amp = (t < 2000) ? 100 : (t < 3000 ? 50 : 20);
        strip.fill(((t / 70) % 2) == 0 ? dimColor(toWhite(ledColor), amp) : 0);
      } else { ledSetFx(FX_IDLE, 0); strip.fill(dimColor(0x2A4D6E, 15)); }
      break;
    case FX_RELEASE:
      strip.fill(dimColor(ledColor, t < 1200 ? (uint8_t)(60 * (1 - t / 1200.0)) : 0));
      if (t > 1300) ledSetFx(FX_IDLE, 0);
      break;
    case FX_DENIED:
      strip.fill(((t / 110) % 2) == 0 ? dimColor(0xFF2020, 90) : 0);
      if (t > 900) ledSetFx(FX_IDLE, 0);
      break;
  }
  strip.show();
}
#endif

/* ---------- 音效PSRAM预载(后台分块加载, 不卡动画不卡触发) ---------- */

struct Clip { char path[48]; uint8_t* data; size_t size; };
Clip     clips[20];
Clip     errorClip{};                      // 不随角色切换重复读取
Clip     homeLoop{};                       // 空场循环在切换角色时仍有效，只保留一份
int8_t   homeCard = -1;
uint8_t  clipCount = 0;
int8_t   clipCard  = -1;

// 后台加载器: clipsLoadAsync只排队, 主循环clipLoadStep每轮读一小块
// 动画期间根据帧截止时间读取 4 或 12 KiB，非动画阶段每轮最多 128 KiB。
struct LoadJob { char path[48]; };
LoadJob  loadQ[24];
uint8_t  loadQLen = 0, loadQHead = 0;      // [loadQHead, loadQLen) = 未完成(含在途)
File     loadFile;
uint8_t* loadBuf = nullptr;
size_t   loadSz = 0, loadGot = 0;
bool     loading = false;

void loadCancel() {                          // 丢弃在途任务(切角色/释放缓存时)
  if (!loading) return;
  if (loadFile) loadFile.close();
  if (loadBuf) free(loadBuf);
  loadBuf = nullptr;
  loading = false;
}

// stop 只是向扬声器任务提交请求。播放中的 WAV 仍引用原始字节，
// 必须等任务释放通道再改写或释放缓冲；超时则保留原缓冲。
bool stopForBufferReuse() {
  music.reset();
  M5.Speaker.stop();
  const uint32_t started = millis();
  while (M5.Speaker.isPlaying() || M5.Speaker.isPlaying(0) || M5.Speaker.isPlaying(1) ||
         M5.Speaker.isPlaying(2) || M5.Speaker.isPlaying(3)) {
    if (millis() - started >= 150) {
      Serial.println("[音频] 停止超时，保留缓冲");
      return false;
    }
    delay(1);
  }
  return true;
}

bool clipsFree() {
  loadQLen = 0; loadQHead = 0;
  loadCancel();
  if (!stopForBufferReuse()) return false;
  free(s_buf); s_buf = nullptr; s_cap = 0;
  for (uint8_t i = 0; i < clipCount; i++)
    if (clips[i].data != homeLoop.data) free(clips[i].data);
  // 首帧按目录查找，切到小角色时仍可保留。内存不足时再退让。
  clipCount = 0; clipCard = -1;
  return true;
}

void loadQueueAdd(const char* path) {
  if (loadQLen >= 24 || (homeLoop.data && !strcmp(path, homeLoop.path))) return;
  for (uint8_t i = 0; i < clipCount; i++)                 // 已载好
    if (!strcmp(path, clips[i].path)) return;
  for (uint8_t i = loadQHead; i < loadQLen; i++)          // 已排队/在途
    if (!strcmp(path, loadQ[i].path)) return;
  strncpy(loadQ[loadQLen].path, path, 47);
  loadQ[loadQLen].path[47] = 0;
  loadQLen++;
}

void clipsLoadAsync(int8_t idx, bool includeLoops) {
  if (idx < 0 || idx >= cardCount) return;
  // 同一角色的音轨在第一次排队时已全部列出，缺少的可选音效也不用每次重新探测。
  if (clipCard == idx || !clipsFree()) return;
  clipCard = idx;
  char path[48];
  // 实拍音乐版先读首个确认和必杀，短时间连续操作也能命中。队列自动去重。
  snprintf(path, sizeof(path), "%s/standby.wav", cards[idx].dir); loadQueueAdd(path);
  if (includeLoops) {
    if (homeCard == idx) loadQueueAdd(homeLoop.path);
    if (cards[idx].confirmCount) {
      snprintf(path, sizeof(path), "%s/confirm1.wav", cards[idx].dir); loadQueueAdd(path);
    }
    if (cards[idx].finisherCount) {
      snprintf(path, sizeof(path), "%s/finisher1.wav", cards[idx].dir); loadQueueAdd(path);
    }
    snprintf(path, sizeof(path), "%s/transform.wav", cards[idx].dir); loadQueueAdd(path);
    snprintf(path, sizeof(path), "%s/release.wav", cards[idx].dir); loadQueueAdd(path);
    snprintf(path, sizeof(path), "%s/idle.wav", cards[idx].dir); loadQueueAdd(path);
    snprintf(path, sizeof(path), "%s/ready.wav", cards[idx].dir); loadQueueAdd(path);
    snprintf(path, sizeof(path), "%s/awake.wav", cards[idx].dir); loadQueueAdd(path);
  }
  snprintf(path, sizeof(path), "%s/transform.wav", cards[idx].dir); loadQueueAdd(path);
  snprintf(path, sizeof(path), "%s/attackA.wav", cards[idx].dir); loadQueueAdd(path);
  snprintf(path, sizeof(path), "%s/attackB.wav", cards[idx].dir); loadQueueAdd(path);
  snprintf(path, sizeof(path), "%s/attackC.wav", cards[idx].dir); loadQueueAdd(path);
  for (uint8_t i = 1; i <= cards[idx].confirmCount; i++) {
    snprintf(path, sizeof(path), "%s/confirm%d.wav", cards[idx].dir, i); loadQueueAdd(path);
  }
  for (uint8_t i = 1; i <= cards[idx].finisherCount; i++) {
    snprintf(path, sizeof(path), "%s/finisher%d.wav", cards[idx].dir, i); loadQueueAdd(path);
  }
  snprintf(path, sizeof(path), "%s/release.wav", cards[idx].dir); loadQueueAdd(path);
  for (uint8_t i = 1; i <= cards[idx].voiceCount; i++) {  // 语音也预载: interact零延迟
    snprintf(path, sizeof(path), "%s/voice%d.wav", cards[idx].dir, i); loadQueueAdd(path);
  }
}

void clipLoadStep() {                        // 主循环里调, 每次一小块
  // 不让全屏动画占满所有预载窗口。余量不足时每 100ms 至少推进一个小块。
  static uint32_t lastRead = 0;
  const bool tight = animOn && (int32_t)(animDue - millis()) < 12;
  if (animOn && (!animFirstDrawn || (tight && millis() - lastRead < 100))) return;
  if (!loading) {
    if (clipCount >= 20) loadQHead = loadQLen;
    if (loadQHead >= loadQLen) return;
    File f = SD.open(loadQ[loadQHead].path);
    if (!f) { loadQHead++; return; }                 // 缺文件: 跳过(播放时SD直读兜底)
    size_t sz = f.size();
    if (sz < 44) { f.close(); loadQHead++; return; }
    if (video.count && sz + 256*1024ULL > ESP.getFreePsram()) video.dropIntros();
    if (sz + 256*1024ULL > ESP.getFreePsram()) { f.close(); loadQHead++; return; }
    uint8_t* p = (uint8_t*)heap_caps_malloc(sz, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!p) { f.close(); loadQHead++; return; }      // PSRAM不够: 跳过
    loadFile = f; loadBuf = p; loadSz = sz; loadGot = 0;
    loading = true;
  }
  size_t want = loadSz - loadGot;
  size_t chunk = tight ? 4096 : animOn ? 12288 : 131072;
  lastRead = millis();
  if (want > chunk) want = chunk;
  int n = loadFile.read(loadBuf + loadGot, want);
  if (n <= 0) {                              // 读错误: 放弃本条
    loadFile.close(); free(loadBuf); loadBuf = nullptr; loading = false; loadQHead++;
    return;
  }
  loadGot += n;
  if (loadGot < loadSz) return;              // 没读完, 下轮继续
  loadFile.close();
  if (clipCount < 20 && wavDurationMs(loadBuf, loadSz)) {  // 校验后才允许播放
    strncpy(clips[clipCount].path, loadQ[loadQHead].path, 47);
    clips[clipCount].path[47] = 0;
    clips[clipCount].data = loadBuf;
    clips[clipCount].size = loadSz;
    if (!strcmp(clips[clipCount].path, homeLoop.path)) homeLoop = clips[clipCount];
    Serial.printf("[预载+] %s (%uKB)\n", clips[clipCount].path, (unsigned)(loadSz / 1024));
    clipCount++;
  } else {
    free(loadBuf);
  }
  loadBuf = nullptr;
  loading = false;
  loadQHead++;
}

const uint8_t* clipFind(const char* path, size_t& sz) {
  if (errorClip.data && !strcmp(errorClip.path, path)) { sz = errorClip.size; return errorClip.data; }
  if (homeLoop.data && !strcmp(homeLoop.path,path)) { sz = homeLoop.size; return homeLoop.data; }
  for (uint8_t i = 0; i < clipCount; i++)
    if (!strcmp(path, clips[i].path)) { sz = clips[i].size; return clips[i].data; }
  return nullptr;
}

/* ---------- 音频 ---------- */

// M5Unified 的 playWav 按 RIFF 头里的长度扫描。先检查每个块都在文件内，
// 避免断电残留的半个 WAV 被当作完整 PCM 交给扬声器。
uint32_t wavU32(const uint8_t* p) {
  uint32_t n;
  memcpy(&n, p, sizeof(n));  // ESP32 little-endian
  return n;
}

// Match M5Unified's PCM layout and calculate the transition from actual samples.
uint32_t wavDurationMs(const uint8_t* p, size_t size) {
  if (!p || size < 44 || memcmp(p, "RIFF", 4) || memcmp(p+8, "WAVEfmt ", 8)) return 0;
  const size_t riff = wavU32(p+4);
  const size_t format = wavU32(p+16);
  if (riff < 36 || riff > size-8 || format < 16 || format > riff-20) return 0;
  const uint32_t rate = wavU32(p+24);
  const unsigned channels = p[22] | (p[23]<<8);
  const unsigned bits = p[34] | (p[35]<<8);
  if (p[20] != 1 || p[21] || !rate || rate > 192000 || !channels || channels > 2 ||
      (bits != 8 && bits != 16)) return 0;
  const unsigned frame = channels * (bits/8);
  for (size_t at = 20 + format; at <= riff;) {
    const size_t n = wavU32(p+at+4);
    if (n > riff-at) return 0;
    if (!memcmp(p+at, "data", 4)) {
      if (n < frame || n % frame) return 0;
      return ((uint64_t)n * 1000 + rate * frame - 1) / (rate * frame);
    }
    if (n & 1) return 0; // M5Unified advances unpadded chunks.
    at += 8+n;
  }
  return 0;
}

void updateLoopMusic() {
  if (state == ST_IDLE) {
    music.update(homeLoop.data, homeLoop.size, BeltMusic::Home);
    return;
  }
  if (!loopBgm || activeCard < 0 || activeCard != clipCard) {
    music.update(nullptr, 0, 0);
    return;
  }
  const char* dir = state == ST_CONFIRMED ? "ready" : state == ST_TRANSFORMED ? "awake" : "idle";
  if (animOn && animLoopLeft == 255) {
    const char* slot = strrchr(animDir, '/');
    if (slot && (!strcmp(slot+1,"idle") || !strcmp(slot+1,"ready") || !strcmp(slot+1,"awake")))
      dir = slot + 1;
  }
  char path[48];
  snprintf(path,sizeof(path),"%s/%s.wav",cards[activeCard].dir,dir);
  size_t size = 0;
  const uint8_t* data = clipFind(path,size);
  // The current bed bridges a cold read on role change.
  if (!data && (loading || loadQHead < loadQLen)) return;
  if (!data) { data = homeLoop.data; size = homeLoop.size; }
  music.update(data, size, BeltMusic::Waiting);
}

void playFile(const char* path) {
  size_t csz = 0;
  const uint8_t* cp = clipFind(path, csz);          // PSRAM缓存命中=零读取延迟
  if (cp) {
    if (!music.play(cp, csz, wavDurationMs(cp, csz))) {
      Serial.printf("[音频] 无法播放 %s\n", path);
      return;
    }
    Serial.printf("[播放*] %s\n", path);
    return;
  }
  File f = SD.open(path);
  if (!f) { Serial.printf("[缺文件] %s\n", path); return; }
  size_t sz = f.size();
  if (sz < 44) { f.close(); return; }
  if (s_buf) {
    music.silenceFront();      // 只回收动作声，保留正在循环的背景乐
    const uint32_t wait = millis();
    while (M5.Speaker.isPlaying(0) || M5.Speaker.isPlaying(1)) {
      if (millis() - wait > 150) { f.close(); return; }
      delay(1);
    }
  }
  if (!s_buf || sz > s_cap) {
    free(s_buf);
    s_cap = 0;
    s_buf = (uint8_t*)heap_caps_malloc(sz, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!s_buf && video.count) {
      ++animEpoch;        // 若在帧中途由触摸触发，丢弃仍指向首帧的局部指针
      video.dropIntros();
      s_buf = (uint8_t*)heap_caps_malloc(sz, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    }
    if (!s_buf && (clipCount || loading) && clipsFree()) {
      // 让用户刚触发的声音优先于后台预载。
      s_buf = (uint8_t*)heap_caps_malloc(sz, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    }
    if (!s_buf) {
      Serial.printf("[音频] 内存不足 %s (%u B)\n", path, (unsigned)sz);
      f.close(); return;
    }
    s_cap = sz;
  }
  if (f.read(s_buf, sz) != sz) { f.close(); return; }
  f.close();
  if (!music.play(s_buf, sz, wavDurationMs(s_buf, sz))) {
    Serial.printf("[音频] 无法播放 %s\n", path);
    return;
  }
  Serial.printf("[播放] %s\n", path);
}

void playCardTrack(int8_t idx, const char* name) {
  if (idx < 0 || idx >= cardCount) return;
  char path[64];
  snprintf(path, sizeof(path), "%s/%s.wav", cards[idx].dir, name);
  playFile(path);
}

void playFinisher(int8_t idx) {          // 必杀: finisher1~N 随机
  if (idx < 0 || idx >= cardCount || !cards[idx].finisherCount) return;
  char path[64];
  snprintf(path, sizeof(path), "%s/finisher%d.wav", cards[idx].dir,
           (int)random(1, cards[idx].finisherCount + 1));
  playFile(path);
}

void playConfirm(int8_t idx) {           // 确认: confirm1~N 随机
  if (idx < 0 || idx >= cardCount || cards[idx].confirmCount == 0) return;
  char path[64];
  snprintf(path, sizeof(path), "%s/confirm%d.wav", cards[idx].dir,
           (int)random(1, cards[idx].confirmCount + 1));
  playFile(path);
}

void playRandomVoice(int8_t idx) {
  if (idx < 0 || cards[idx].voiceCount == 0) return;
  char path[64];
  snprintf(path, sizeof(path), "%s/voice%d.wav", cards[idx].dir,
           (int)random(1, cards[idx].voiceCount + 1));
  playFile(path);
}

/* ==================== 干员行为配置引擎(每角色可选 op.json) ====================
 * 约定优于配置: 文件夹里没有 op.json 时一切按内置默认(=惯例文件名, v3.6行为);
 * 有 op.json 时按 "状态.事件" 覆盖任意触发的 声音/动画/灯效/爆闪/下一状态,
 * 并可给音效起任意池名(不再局限于 standby/voiceN/finisherN 惯例命名)。
 * JSON 支持 // 行注释、# 行注释 和尾逗号(加载时自动剥离, 方便手写)。
 * 顶层 camera: true 隐藏本角色动画状态条，无动画时仍显示静态操作界面。
 *
 * 触发键 = "状态.事件"
 *   状态: idle / standby / confirmed / transformed
 *   事件: scan(刷有效卡) / tap(点屏) / longpress(长按屏2秒) / btnA / btnB / btnC
 * 动作字段(全部可选, 不写=用默认, null=关闭该项):
 *   sound : 音效池名(sounds{}里定义) / 内置名(standby,confirm,transform,release,
 *           voice,finisher,attackA~C) / 直接写文件名(不带.wav, 相对角色文件夹,
 *           '/'开头=TF卡绝对路径)
 *   anim  : 动画段列表 ["目录:遍数", …](*=无限循环), 目录在 <角色>/anim/ 下;
 *           null=停当前动画回静态画面
 *   led   : idle / transform / finisher / release / denied
 *   flash : true=动画段全缺失时爆闪兜底 / "always"=必定爆闪(跳过动画) / false=不闪
 *   next  : 动作完成后切到的状态 idle/standby/confirmed/transformed(不写=默认走向)
 *
 * 实拍角色 loopBgm=true 开启音乐循环。homeBgm=false 单独关闭无角色时的音乐。
 * 示例(完整见 docs/示例行为.json):
 *   { "sounds": { "voice": ["voice1","voice2"] },
 *     "actions": { "transformed.btnB": { "sound":"attackB", "anim":["attack:1","idle:*"] } } }
 * ==================================================================== */

#define OPJSON_MAX   8192                 // op.json 大小上限
#define SND_POOL_MAX 6                    // 每个音效池最多条目
#define ANIM_SEG_MAX 6                    // 每个动作动画最多段

// 事件编号(与状态组合成触发键: trig = 状态*6 + 事件)
enum : uint8_t { EV_SCAN, EV_TAP, EV_HOLD, EV_BTN_A, EV_BTN_B, EV_BTN_C };
#define TRIG(st, ev) ((uint8_t)(ST_##st) * 6 + (EV_##ev))
#define TRIG_COUNT   (4 * 6)

// 触发键名表(下标 = 状态*6+事件, 与 BeltState 的取值顺序一致)
const char* TRIG_KEYS[TRIG_COUNT] = {
  "idle.scan", "idle.tap", "idle.longpress", "idle.btnA", "idle.btnB", "idle.btnC",
  "standby.scan", "standby.tap", "standby.longpress", "standby.btnA", "standby.btnB", "standby.btnC",
  "confirmed.scan", "confirmed.tap", "confirmed.longpress", "confirmed.btnA", "confirmed.btnB", "confirmed.btnC",
  "transformed.scan", "transformed.tap", "transformed.longpress", "transformed.btnA", "transformed.btnB", "transformed.btnC",
};

// 内置惯例音效(sndB)
enum : int8_t { SND_STANDBY = 0, SND_CONFIRM, SND_TRANSFORM, SND_RELEASE,
                SND_VOICE, SND_FINISHER, SND_ATK_A, SND_ATK_B, SND_ATK_C,
                SND_BUILTIN_COUNT };
const char* SND_NAMES[SND_BUILTIN_COUNT] = {
  "standby", "confirm", "transform", "release",
  "voice", "finisher", "attackA", "attackB", "attackC",
};

struct OvSound {                          // op.json 里一个动作的声音覆盖
  bool  set = false, mute = false;
  int8_t b = -1;                          // >=0: 用内置惯例音效
  uint8_t poolN = 0;                      // >0: 自定义池(文件名, 不带.wav)
  char  pool[SND_POOL_MAX][20];
};
struct OvAnim {                           // 动画覆盖
  bool  set = false;
  uint8_t mode = 0;                       // 0=不写(用默认) 1=段序列 2=null(停动画)
  uint8_t n = 0;
  char  dir[ANIM_SEG_MAX][24];            // 段目录(相对 <角色>/anim/)
  uint8_t loop[ANIM_SEG_MAX];             // 遍数, 255=*
};
struct OvAction {                         // 一个触发的全部覆盖项
  OvSound snd; OvAnim anim;
  bool ledSet = false; int8_t led = -1;
  bool flashSet = false; uint8_t flash = 0;   // 0不闪 1兜底 2必定
  bool nextSet = false; int8_t next = -1;
};
struct OpOv {                             // 一个角色 op.json 的解析结果
  bool loopMusic = false;
  bool homeMusic = false;
  bool camera = false;
  bool colorSet = false; uint32_t color = 0;
  bool used[TRIG_COUNT] = {false};
  OvAction act[TRIG_COUNT];
};

struct ActionCfg {                        // 一次触发的最终动作(默认+op.json合并)
  bool   defined = false;                 // 该触发有动作(否则忽略操作)
  int8_t sndB = -1;                       // >=0: 内置惯例音效
  uint8_t sndPoolN = 0;                   // >0: 自定义池(优先于sndB)
  char   sndPool[SND_POOL_MAX][20];
  uint8_t animMode = 0;                   // 0=不碰画面 1=放段序列 2=停动画回静态UI
  uint8_t segN = 0;
  char   segDir[ANIM_SEG_MAX][24];
  uint8_t segLoop[ANIM_SEG_MAX];
  int8_t led = -1;                        // -1=不动灯
  uint8_t flashMode = 0;                  // 0=不闪 1=动画缺失兜底 2=必定
  int8_t next = -1;                       // -1=保持状态
  uint8_t preload = 0;                    // 内部: 1=预载常规音 2=含变身音(op.json不可配)
};

uint8_t* opJson[MAX_CARDS] = {nullptr};   // 角色op.json原文(PSRAM, 已剥离注释)
OpOv     g_ov;                            // 当前角色的解析缓存
int8_t   g_ovIdx = -2;                    // 缓存对应角色(-2未初始化, -1无配置)
ActionCfg g_act;                          // buildAction 的合并输出

// 加载时整理JSON: 去掉 // 与 # 行注释、尾逗号(JSON不容许, 手写易犯)
void jsonTidy(char* s, size_t& len) {
  bool inStr = false; size_t w = 0;
  for (size_t r = 0; r < len; r++) {      // 第一遍: 去注释(字符串内不动)
    char c = s[r];
    if (inStr) {
      s[w++] = c;
      if (c == '\\' && r + 1 < len) s[w++] = s[++r];
      else if (c == '"') inStr = false;
      continue;
    }
    if (c == '"') { inStr = true; s[w++] = c; continue; }
    if ((c == '/' && r + 1 < len && s[r + 1] == '/') || c == '#') {
      while (r < len && s[r] != '\n') r++;
      if (r < len) s[w++] = '\n';
      continue;
    }
    s[w++] = c;
  }
  size_t n1 = w;
  inStr = false; w = 0;
  for (size_t r = 0; r < n1; r++) {       // 第二遍: 去尾逗号(后面是 } 或 ] 的逗号)
    char c = s[r];
    if (inStr) {
      s[w++] = c;
      if (c == '\\' && r + 1 < n1) s[w++] = s[++r];
      else if (c == '"') inStr = false;
      continue;
    }
    if (c == '"') inStr = true;
    if (c == ',') {
      size_t q = r + 1;
      while (q < n1 && (s[q] == ' ' || s[q] == '\t' || s[q] == '\r' || s[q] == '\n')) q++;
      if (q < n1 && (s[q] == '}' || s[q] == ']')) continue;
    }
    s[w++] = c;
  }
  s[w] = 0;
  len = w;
}

// 开机把每个角色的 op.json 读进PSRAM(顺手剥离注释)
void loadOpBlobs() {
  for (uint8_t i = 0; i < cardCount; i++) {
    char p[48];
    snprintf(p, sizeof(p), "%s/op.json", cards[i].dir);
    File f = SD.open(p);
    if (!f) continue;
    size_t sz = f.size();
    if (sz > OPJSON_MAX) {
      Serial.printf("[op.json] %s 超大(%uKB)忽略\n", cards[i].name, (unsigned)(sz / 1024));
      f.close(); continue;
    }
    char* buf = (char*)heap_caps_malloc(sz + 1, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!buf) { f.close(); continue; }
    size_t n = f.read((uint8_t*)buf, sz);
    f.close();
    if (n != sz) { free(buf); continue; }
    buf[n] = 0;
    size_t tidy = n;
    jsonTidy(buf, tidy);
    buf[tidy] = 0;
    opJson[i] = (uint8_t*)buf;
    Serial.printf("[op.json] %s 载入 %uB\n", cards[i].name, (unsigned)tidy);
  }
}

int8_t trigFromKey(const char* k) {
  for (uint8_t i = 0; i < TRIG_COUNT; i++)
    if (!strcmp(k, TRIG_KEYS[i])) return i;
  return -1;
}
int8_t sndBuiltinFromName(const char* s) {
  for (int8_t i = 0; i < SND_BUILTIN_COUNT; i++)
    if (!strcasecmp(s, SND_NAMES[i])) return i;
  return -1;
}
int8_t ledFromName(const char* s) {
  if (!strcasecmp(s, "idle"))      return FX_IDLE;
  if (!strcasecmp(s, "transform")) return FX_TRANSFORM;
  if (!strcasecmp(s, "finisher"))  return FX_FINISHER;
  if (!strcasecmp(s, "release"))   return FX_RELEASE;
  if (!strcasecmp(s, "denied"))    return FX_DENIED;
  return -1;
}
int8_t stateFromName(const char* s) {
  if (!strcasecmp(s, "idle"))        return ST_IDLE;
  if (!strcasecmp(s, "standby"))     return ST_STANDBY;
  if (!strcasecmp(s, "confirmed"))   return ST_CONFIRMED;
  if (!strcasecmp(s, "transformed")) return ST_TRANSFORMED;
  return -1;
}

// 解析 idx 角色的 op.json 到 g_ov 缓存(角色切换时重新解析, 单角色几ms)
void parseOpJson(int8_t idx) {
  memset(&g_ov, 0, sizeof(g_ov));
  g_ovIdx = idx;
  if (idx < 0 || !opJson[idx]) return;
  JsonDocument doc;
  DeserializationError err = deserializeJson(doc, (const char*)opJson[idx]);
  if (err) {
    Serial.printf("[op.json] %s 解析失败: %s (按默认行为)\n", cards[idx].name, err.c_str());
    return;
  }
  g_ov.camera = doc["camera"].is<bool>() && doc["camera"].as<bool>();
  g_ov.loopMusic = doc["loopBgm"].is<bool>() && doc["loopBgm"].as<bool>();
  g_ov.homeMusic = g_ov.loopMusic && (doc["homeBgm"].is<bool>() ? doc["homeBgm"].as<bool>() : g_ov.camera);
  // 主题色: "RRGGBB" 或 "#RRGGBB"
  JsonVariant cv = doc["color"];
  if (cv.is<const char*>()) {
    const char* cs = cv.as<const char*>();
    g_ov.colorSet = true;
    g_ov.color = (uint32_t)strtoul(cs[0] == '#' ? cs + 1 : cs, NULL, 16);
  }
  JsonObject sndRoot = doc["sounds"];
  JsonObject actRoot = doc["actions"];
  if (actRoot.isNull()) return;
  for (JsonPair kv : actRoot) {
    int8_t t = trigFromKey(kv.key().c_str());
    if (t < 0) {
      Serial.printf("[op.json] %s 未知触发键 \"%s\" (跳过)\n", cards[idx].name, kv.key().c_str());
      continue;
    }
    g_ov.used[t] = true;
    OvAction& oa = g_ov.act[t];
    for (JsonPair m : kv.value().as<JsonObject>()) {
      const char* fld = m.key().c_str();
      if (!strcmp(fld, "sound")) {
        oa.snd.set = true;
        if (m.value().is<const char*>()) {
          const char* nm = m.value().as<const char*>();
          JsonVariant pv = sndRoot[nm];                       // 池名?
          if (pv.is<JsonArray>()) {
            for (JsonVariant fe : pv.as<JsonArray>()) {
              if (!fe.is<const char*>() || oa.snd.poolN >= SND_POOL_MAX) break;
              strncpy(oa.snd.pool[oa.snd.poolN], fe.as<const char*>(), 19);
              oa.snd.pool[oa.snd.poolN][19] = 0;
              strTrim(oa.snd.pool[oa.snd.poolN]);
              if (oa.snd.pool[oa.snd.poolN][0]) oa.snd.poolN++;
            }
          } else if (pv.is<const char*>()) {                  // 单文件池
            strncpy(oa.snd.pool[0], pv.as<const char*>(), 19);
            oa.snd.pool[0][19] = 0;
            strTrim(oa.snd.pool[0]);
            oa.snd.poolN = oa.snd.pool[0][0] ? 1 : 0;
          } else {
            int8_t b = sndBuiltinFromName(nm);                // 内置名?
            if (b >= 0) oa.snd.b = b;
            else {                                             // 字面文件名
              strncpy(oa.snd.pool[0], nm, 19);
              oa.snd.pool[0][19] = 0;
              strTrim(oa.snd.pool[0]);
              oa.snd.poolN = oa.snd.pool[0][0] ? 1 : 0;
            }
          }
        } else oa.snd.mute = true;                            // null=静音
      } else if (!strcmp(fld, "anim")) {
        oa.anim.set = true;
        if (m.value().is<JsonArray>()) {
          oa.anim.mode = 1;
          for (JsonVariant sv : m.value().as<JsonArray>()) {
            if (!sv.is<const char*>() || oa.anim.n >= ANIM_SEG_MAX) break;
            char sd[28];
            strncpy(sd, sv.as<const char*>(), 27); sd[27] = 0;
            char* colon = strchr(sd, ':');
            uint8_t lp = 1;
            if (colon) {
              *colon = 0;
              lp = (colon[1] == '*' || colon[1] == 'x') ? 255 : (uint8_t)atoi(colon + 1);
              if (lp == 0) lp = 1;
            }
            strTrim(sd);
            if (!sd[0]) continue;
            strncpy(oa.anim.dir[oa.anim.n], sd, 23);
            oa.anim.dir[oa.anim.n][23] = 0;
            oa.anim.loop[oa.anim.n] = lp;
            oa.anim.n++;
          }
          if (oa.anim.n == 0) oa.anim.mode = 2;               // 空数组=同null
        } else oa.anim.mode = 2;                              // null=停动画
      } else if (!strcmp(fld, "led")) {
        if (m.value().is<const char*>()) {
          oa.ledSet = true;
          oa.led = ledFromName(m.value().as<const char*>());
        }
      } else if (!strcmp(fld, "flash")) {
        oa.flashSet = true;
        if (m.value().is<bool>()) oa.flash = m.value().as<bool>() ? 1 : 0;
        else if (m.value().is<const char*>() &&
                 !strcasecmp(m.value().as<const char*>(), "always")) oa.flash = 2;
      } else if (!strcmp(fld, "next")) {
        if (m.value().is<const char*>()) {
          int8_t st = stateFromName(m.value().as<const char*>());
          if (st >= 0) { oa.nextSet = true; oa.next = st; }
        }
      }
    }
  }
  uint8_t usedN = 0;
  for (uint8_t i = 0; i < TRIG_COUNT; i++) if (g_ov.used[i]) usedN++;
  Serial.printf("[op.json] %s 覆盖 %d 个触发\n", cards[idx].name, usedN);
}

// 内置默认动作(= v3.6 行为); trig = 状态*6+事件
void defaultAction(uint8_t trig) {
  memset(&g_act, 0, sizeof(g_act));
  g_act.sndB = -1;
  g_act.led = -1; g_act.next = -1;
  switch (trig) {
    case TRIG(STANDBY, SCAN):               // 刷卡=选定(入场→idle循环)
      g_act.defined = true; g_act.sndB = SND_STANDBY;
      strcpy(g_act.segDir[0], "start"); g_act.segLoop[0] = 1;
      strcpy(g_act.segDir[1], "idle");  g_act.segLoop[1] = 255;
      g_act.segN = 2; g_act.animMode = 1;
      g_act.next = ST_STANDBY; g_act.preload = 1; break;
    case TRIG(STANDBY, TAP):                // 点屏=确认(attack动画)
      g_act.defined = true; g_act.sndB = SND_CONFIRM;
      strcpy(g_act.segDir[0], "attack"); g_act.segLoop[0] = 1;
      strcpy(g_act.segDir[1], "idle");   g_act.segLoop[1] = 255;
      g_act.segN = 2; g_act.animMode = 1;
      g_act.next = ST_CONFIRMED; g_act.preload = 2; break;
    case TRIG(CONFIRMED, SCAN):             // 再刷=变身(再次入场+灯带推进)
      g_act.defined = true; g_act.sndB = SND_TRANSFORM;
      strcpy(g_act.segDir[0], "start"); g_act.segLoop[0] = 1;
      strcpy(g_act.segDir[1], "idle");  g_act.segLoop[1] = 255;
      g_act.segN = 2; g_act.animMode = 1;
      g_act.led = FX_TRANSFORM; g_act.next = ST_TRANSFORMED; g_act.preload = 2; break;
    case TRIG(CONFIRMED, TAP):              // 点屏=反悔(回idle循环)
      g_act.defined = true;
      strcpy(g_act.segDir[0], "idle"); g_act.segLoop[0] = 255;
      g_act.segN = 1; g_act.animMode = 1;
      g_act.next = ST_STANDBY; break;
    case TRIG(TRANSFORMED, SCAN):           // 刷卡=随机语音(interact)
      g_act.defined = true; g_act.sndB = SND_VOICE;
      strcpy(g_act.segDir[0], "interact"); g_act.segLoop[0] = 1;
      strcpy(g_act.segDir[1], "idle");     g_act.segLoop[1] = 255;
      g_act.segN = 2; g_act.animMode = 1; break;
    case TRIG(TRANSFORMED, TAP):            // 点屏=必杀(三段+爆闪兜底)
      g_act.defined = true; g_act.sndB = SND_FINISHER;
      strcpy(g_act.segDir[0], "skill3_begin"); g_act.segLoop[0] = 1;
      strcpy(g_act.segDir[1], "skill3_loop");  g_act.segLoop[1] = 3;
      strcpy(g_act.segDir[2], "skill3_end");   g_act.segLoop[2] = 1;
      strcpy(g_act.segDir[3], "idle");         g_act.segLoop[3] = 255;
      g_act.segN = 4; g_act.animMode = 1;
      g_act.led = FX_FINISHER; g_act.flashMode = 1; break;
    case TRIG(TRANSFORMED, HOLD):           // 长按=解除(die)
      g_act.defined = true; g_act.sndB = SND_RELEASE;
      strcpy(g_act.segDir[0], "die"); g_act.segLoop[0] = 1;
      g_act.segN = 1; g_act.animMode = 1;
      g_act.led = FX_RELEASE; g_act.next = ST_IDLE; break;
    case TRIG(TRANSFORMED, BTN_A): g_act.defined = true; g_act.sndB = SND_ATK_A; break;
    case TRIG(TRANSFORMED, BTN_B): g_act.defined = true; g_act.sndB = SND_ATK_B; break;
    case TRIG(TRANSFORMED, BTN_C): g_act.defined = true; g_act.sndB = SND_ATK_C; break;
  }
}

// 默认 + op.json覆盖 合并出最终动作(角色不同则重新解析其op.json)
void buildAction(int8_t idx, uint8_t trig) {
  defaultAction(trig);
  if (idx < 0) return;
  if (g_ovIdx != idx) parseOpJson(idx);
  if (!g_ov.used[trig]) return;
  g_act.defined = true;                      // 内置没有的组合, op.json也能定义
  OvAction& oa = g_ov.act[trig];
  if (oa.snd.set) {
    g_act.sndB = oa.snd.mute ? -1 : oa.snd.b;
    g_act.sndPoolN = oa.snd.poolN;
    for (uint8_t i = 0; i < oa.snd.poolN; i++) strcpy(g_act.sndPool[i], oa.snd.pool[i]);
  }
  if (oa.anim.set) {
    g_act.animMode = oa.anim.mode;
    g_act.segN = oa.anim.n;
    for (uint8_t i = 0; i < oa.anim.n; i++) {
      strcpy(g_act.segDir[i], oa.anim.dir[i]);
      g_act.segLoop[i] = oa.anim.loop[i];
    }
  }
  if (oa.ledSet)   g_act.led = oa.led;
  if (oa.flashSet) g_act.flashMode = oa.flash;
  if (oa.nextSet)  g_act.next = oa.next;
}

void playActionSound(int8_t idx) {
  if (g_act.sndPoolN) {                      // 自定义池: 随机一条
    const char* f = g_act.sndPool[(int)random(0, g_act.sndPoolN)];
    char path[64];
    if (f[0] == '/') snprintf(path, sizeof(path), "%s.wav", f);
    else snprintf(path, sizeof(path), "%s/%s.wav", cards[idx].dir, f);
    playFile(path);
    return;
  }
  switch (g_act.sndB) {
    case SND_STANDBY:   playCardTrack(idx, "standby");  break;
    case SND_CONFIRM:   playConfirm(idx);               break;
    case SND_TRANSFORM: playCardTrack(idx, "transform"); break;
    case SND_RELEASE:   playCardTrack(idx, "release");  break;
    case SND_VOICE:     playRandomVoice(idx);           break;
    case SND_FINISHER:  playFinisher(idx);              break;
    case SND_ATK_A:     playCardTrack(idx, "attackA");  break;
    case SND_ATK_B:     playCardTrack(idx, "attackB");  break;
    case SND_ATK_C:     playCardTrack(idx, "attackC");  break;
  }
}

// 统一触发入口: 查默认表+op.json覆盖 → 换状态/预载/放声/放动画/灯效
void fireAction(int8_t idx, uint8_t trig) {
  if (idx < 0 || idx >= cardCount) return;
  uint32_t dbg0 = millis();
  buildAction(idx, trig);
  if (!g_act.defined) return;                // 该状态此操作无动作(可被op.json扩展)
  const bool wasCamera = animCamera;
  animCamera = g_ov.camera;                 // 切到无配置的干员时同步复原默认显示
  loopBgm = g_ov.loopMusic;
  uint32_t dbg1 = millis();
  Serial.printf("[触发] %s %s t=%lu\n", cards[idx].name, TRIG_KEYS[trig], dbg0);
  const BeltState oldState = state;
  BeltState nextState = (g_act.next >= 0) ? (BeltState)g_act.next : state;
  if (g_act.preload || (nextState != ST_IDLE && clipCard != idx)) clipsLoadAsync(idx, loopBgm);
  state = nextState;
  activeCard = (nextState == ST_IDLE) ? -1 : idx;   // 解除=回无角色; 其余跟随本次角色
  if (!g_act.sndPoolN && g_act.sndB < 0 && oldState != state) music.cancelFront();
  playActionSound(idx);                      // 音画同步: 声先启动
  uint32_t dbg2 = millis();
  if (g_act.animMode || g_act.flashMode == 2) screenFlashStart = 0;
  if (g_act.flashMode == 2) {                // "always"=必定爆闪(跳过动画, 纯声)
    animQueueClear();
    screenFlashStart = millis();
  } else if (g_act.animMode == 2) {          // 显式停动画: 回静态画面
    animQueueClear();
    uiRestore();
  } else if (g_act.animMode == 1) {
    animQueueClear();
    char d[56];
    for (uint8_t i = 0; i < g_act.segN; i++) {
      snprintf(d, sizeof(d), "%s/anim/%s", cards[idx].dir, g_act.segDir[i]);
      if (countFrames(d) > 0) animEnqueue(d, g_act.segLoop[i]);
    }
    if (animQLen > 0) { animStartNext(); }
    else if (g_act.flashMode == 1 && !animCamera) { // 实拍素材缺失时仅回静态界面
      screenFlashStart = millis();
    } else uiRestore();                      // 段全缺失且不闪: 静态画面兜底
  }
  // 纯音效保持现有动画。自定义动作若同时切换状态，更新静态提示或退出角色。
  if (!g_act.animMode && g_act.flashMode != 2 && oldState != state && (!animOn || state == ST_IDLE)) {
    screenFlashStart = 0;
    animQueueClear();
    uiRestore();
  }
  Serial.printf("[计时] t=%lu build=%dms 声=%dms 动画=%dms 段=%d\n",
                dbg0, (int)(dbg1 - dbg0), (int)(dbg2 - dbg1),
                (int)(millis() - dbg2), (int)animQLen);
#if LED_ENABLE
  if (g_act.led >= 0) ledSetFx(g_act.led, cards[idx].color);
  else if (animCamera || wasCamera) ledSetFx(FX_IDLE, cards[idx].color);
#endif
}

/* ---------- 屏幕 ---------- */

// 动画播放时的底部状态条: 角色名(主题色) + 状态(白) + 下一步提示(灰)
// 动画盖掉了原STANDBY/CONFIRMED静态UI, 状态全靠这条传达; 画在帧之后, 每帧刷新
void drawStatusBar() {
  if (!animOn || activeCard < 0) return;
  auto& d = M5.Display;
  d.fillRect(0, 221, 320, 19, d.color565(18, 14, 10));
  d.setFont(&fonts::FreeSans9pt7b);
  const char* st = (state == ST_STANDBY) ? "STANDBY" :
                   (state == ST_CONFIRMED) ? "READY" : "EX";
  const char* hint = (state == ST_STANDBY) ? "TAP:OK" :
                     (state == ST_CONFIRMED) ? "SCAN PASS" : "TAP:EX HOLD:OFF";
  const int sx = 314 - (int)d.textWidth(hint) - 12 - (int)d.textWidth(st);
  d.setTextDatum(middle_right);
  d.setTextColor(0xBBBBBB);
  d.drawString(hint, 314, 231);
  d.setTextDatum(middle_left);
  d.setTextColor(TFT_WHITE);
  d.drawString(st, sx, 231);
  d.setFont(&fonts::FreeSansBold9pt7b);
  d.setTextColor(cards[activeCard].color);
  char label[sizeof(cards[0].name)];
  strlcpy(label, cards[activeCard].name, sizeof(label));
  size_t len = strlen(label);
  while (len && (int)d.textWidth(label) > sx - 16) {
    do { --len; } while (len && (label[len] & 0xC0) == 0x80);
    label[len] = 0;
  }
  d.drawString(label, 6, 231);
}

// IDLE待机屏呼吸动画: 无卡可显示角色, 副标题灰→暖光呼吸, 画面保持常动
void idlePulseUpdate() {
  if (cfgCameraIdle || state != ST_IDLE || animOn || deniedActive) return;
  static uint32_t t0 = 0;
  if (millis() - t0 < 100) return;
  t0 = millis();
  auto& d = M5.Display;
  float v = 0.5 + 0.5 * sin(millis() * 0.0016);          // ~4s呼吸周期
  d.fillRect(0, 130, 320, 28, TFT_BLACK);
  d.setTextDatum(middle_center);
  d.setFont(&fonts::FreeSansBold9pt7b);
  d.setTextColor(d.color565((uint8_t)(100 + v * 85), (uint8_t)(100 + v * 45), 100), TFT_BLACK);
  d.drawString("[ SCAN PASS ]", d.width() / 2, d.height() / 2 + 24);
}

void uiIdle() {
  auto& d = M5.Display;
  d.fillScreen(TFT_BLACK);
  if (cfgCameraIdle) return;
  d.setTextDatum(middle_center);
  d.setTextColor(TFT_WHITE, TFT_BLACK);
  d.setFont(&fonts::FreeSansBold18pt7b);
  d.drawString("RHODES ISLAND", d.width() / 2, d.height() / 2 - 24);
  d.setFont(&fonts::FreeSansBold9pt7b);
  d.setTextColor(0xAAAAAA, TFT_BLACK);
  d.drawString("[ SCAN PASS ]", d.width() / 2, d.height() / 2 + 24);
}

void uiStandby(int8_t idx) {              // 选定角色, 等待确认
  auto& d = M5.Display;
  d.fillScreen(TFT_BLACK);
  d.fillRoundRect(24, 30, d.width() - 48, 84, 10, cards[idx].color);
  d.setTextDatum(middle_center);
  d.setTextColor(TFT_BLACK);
  d.setFont(&fonts::FreeSansBold24pt7b);
  d.drawString(cards[idx].name, d.width() / 2, 72);
  d.setTextColor(TFT_WHITE, TFT_BLACK);
  d.setFont(&fonts::FreeSansBold12pt7b);
  d.drawString("STANDBY", d.width() / 2, 140);
  d.setFont(&fonts::FreeSansBold9pt7b);
  d.setTextColor(TFT_YELLOW, TFT_BLACK);
  d.drawString("[TAP SCREEN] CONFIRM", d.width() / 2, 172);
  d.setTextColor(0x888888, TFT_BLACK);
  d.drawString("scan another = switch", d.width() / 2, 196);
}

void uiConfirmed(int8_t idx) {            // 已确认, 等待刷卡变身
  auto& d = M5.Display;
  d.fillScreen(cards[idx].color);
  d.setTextDatum(middle_center);
  d.setTextColor(TFT_BLACK);
  d.setFont(&fonts::FreeSansBold24pt7b);
  d.drawString(cards[idx].name, d.width() / 2, d.height() / 2 - 26);
  d.setFont(&fonts::FreeSansBold12pt7b);
  d.drawString("CONFIRMED", d.width() / 2, d.height() / 2 + 14);
  d.setFont(&fonts::FreeSansBold9pt7b);
  d.drawString("SCAN PASS TO TRANSFORM", d.width() / 2, d.height() / 2 + 44);
}

void uiTransformed(int8_t idx) {
  auto& d = M5.Display;
  d.fillScreen(cards[idx].color);
  d.setTextDatum(middle_center);
  d.setTextColor(TFT_BLACK);
  d.setFont(&fonts::FreeSansBold24pt7b);
  d.drawString(cards[idx].name, d.width() / 2, d.height() / 2 - 8);
  d.setFont(&fonts::FreeSansBold9pt7b);
  d.drawString("TAP:EX ATTACK  HOLD:OFF", d.width() / 2, d.height() / 2 + 44);
}

void uiDenied() {
  auto& d = M5.Display;
  d.fillScreen(TFT_RED);
  d.setTextDatum(middle_center);
  d.setTextColor(TFT_WHITE, TFT_RED);
  d.setFont(&fonts::FreeSansBold18pt7b);
  d.drawString("ACCESS DENIED", d.width() / 2, d.height() / 2);
}

void uiRestore() {                        // 恢复当前状态画面(红屏后)
  if (state == ST_TRANSFORMED && activeCard >= 0) uiTransformed(activeCard);
  else if (state == ST_CONFIRMED && activeCard >= 0) uiConfirmed(activeCard);
  else if (state == ST_STANDBY && activeCard >= 0) uiStandby(activeCard);
  else uiIdle();
}

void preloadErrorSound() {
  // 常用的短提示只读一次；大文件仍允许走原有按需播放路径。
  const char* path = "/error.wav";
  File file = SD.open(path);
  if (!file) return;
  const size_t len = file.size();
  if (len < 44 || len > 65536 || ESP.getFreePsram() < len + 1024*1024) return;
  auto* data = (uint8_t*)heap_caps_malloc(len, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  if (!data) return;
  if (file.read(data, len) != len || !wavDurationMs(data, len)) {
    free(data);
    return;
  }
  strlcpy(errorClip.path, path, sizeof(errorClip.path));
  errorClip.data = data;
  errorClip.size = len;
}

void showDenied() {
  if (!deniedActive) {
    deniedResume[0] = 0;
    if (animOn && animQLen && animQ[animQLen-1].loops == 255)
      strlcpy(deniedResume, animQ[animQLen-1].dir, sizeof(deniedResume));
  }
  animQueueClear();
  screenFlashStart = 0;
  playFile("/error.wav");
  uiDenied();
  deniedActive = true;
  deniedStart = millis();
#if LED_ENABLE
  ledSetFx(FX_DENIED, 0);
#endif
}

// 保留 900ms 的提示时间。期间主循环照常接收手势、刷新混音和处理 USB。
void updateDenied() {
  if (!deniedActive || millis() - deniedStart < 900) return;
  deniedActive = false;
  if (activeCard < 0 || state == ST_IDLE) {
    uiRestore();
  } else if (deniedResume[0]) {
    animQueueClear();
    animEnqueue(deniedResume, 255);
    animStartNext();
  } else if (!animCharScene(activeCard, "idle", 255, nullptr, 0)) {
    uiRestore();
  }
}

void screenFlashUpdate() {                // 必杀屏幕爆闪
  if (screenFlashStart == 0) return;
  uint32_t t = millis() - screenFlashStart;
  if (t < 1200) {
    static uint32_t lastStart = 0;
    static uint8_t step = 255;
    if (lastStart != screenFlashStart || t / 100 != step) {
      lastStart = screenFlashStart;
      step = t / 100;
      M5.Display.fillScreen((step % 2) ? TFT_WHITE : TFT_BLACK);
    }
  } else {
    screenFlashStart = 0;
    uiRestore();
  }
}

/* ---------- NFC ---------- */

// M5Unit-NFC 的 payloadAsString() 已剥离状态字节和语言码，只接受文本记录。
bool readActiveName(char* name, size_t nameSize) {
  name[0] = 0;
  TLV msg{};
  if (!nfc_a.ndefRead(msg) || !msg.isMessageTLV()) return false;
  for (auto&& r : msg.records()) {
    if (r.tnf() != TNF::Wellknown || strcmp(r.type(), "T")) continue;
    const auto text = r.payloadAsString();
    if (text.empty() || text.size() >= nameSize || text.find('\0') != std::string::npos) continue;
    strcpy(name, text.c_str());
    strUpper(strTrim(name));
    if (*name) return true;
  }
  return false;
}

void onCard(uint8_t idx) {
  // IDLE刷卡=进入选定; 触发键=当前状态.scan, 动作(声音/动画/灯效/走向)由配置决定
  BeltState st = (state == ST_IDLE) ? ST_STANDBY : state;
  fireAction(idx, (uint8_t)st * 6 + EV_SCAN);
}

void pollNfc() {
  // detect 会将卡送入 HALT。冷却期不要提前探测，否则持续贴着的新卡会被吃掉。
  static bool tapped = false;
  if (tapped && millis() - lastTapMs < cfgCooldown) return;
  PICC picc{};
  // detect 至少发一次 REQA，发现卡后一次完成选卡。避免无卡时反复轮询 25ms。
  if (!nfc_a.detect(picc, 1)) return;
  // 只读贴纸改绑后，卡面可能仍有旧名。显式本机绑定优先，未知类型也能用 UID。
  int8_t idx = findCardByUid(picc.uidAsString().c_str());
  char name[24] = {};
  if (idx < 0 && nfc_a.identify(picc) && picc.supportsNDEF() && nfc_a.reactivate(picc)) {
    bool valid{};
    if (nfc_a.ndefIsValidFormat(valid) && valid && readActiveName(name, sizeof(name))) {
      for (uint8_t i = 0; i < cardCount; i++)
        if (!strcasecmp(name, cards[i].name)) { idx = i; break; }
    }
    nfc_a.deactivate();
  }

  if (idx >= 0) Serial.printf("[刷卡] %s\n", cards[idx].name);
  else          Serial.printf("[刷卡] 未知卡 名=\"%s\"\n", name);

  tapped = true;
  lastTapMs = millis();
  lastActiveMs = millis();

  if (idx >= 0) onCard(idx);
  else showDenied();
  // 触发后不delay: 动画第一帧要立刻上屏跟语音对齐; 重触发由cfgCooldown(默认1200ms)限流
}

/* ---------- 屏幕触摸 + 按键 ---------- */

BeltGesture press;
bool verifyTouch = false;
bool holdCue = false;

BeltGesture::Signal readPanelContact() {
  uint8_t regs[2] = {};
  const bool ok = M5.In_I2C.readRegister(0x38, 0x02, regs, sizeof(regs), 400000);
  return BeltGesture::decode(ok, regs[0], regs[1]);
}

// 等到确实按满两秒再亮起。覆盖在画面上沿，给戴着腰带的人一个抬手信号。
void drawHoldCue() {
  if (!holdCue || state != ST_TRANSFORMED) return;
  static const uint8_t label[] = {  // 松手解除，80×20，Noto Sans SC Bold
    0x00,0x00,0x00,0x00,0x04,0x00,0x00,0x00,0x00,0x00,
    0x30,0x00,0x00,0xf8,0x0f,0x30,0x00,0x00,0x00,0x03,
    0x30,0xdc,0x80,0xff,0x0f,0x30,0xfc,0xc3,0x0f,0x03,
    0x30,0xcc,0x80,0x7f,0x00,0xf8,0xfd,0xc3,0x8f,0x07,
    0x30,0xcc,0x00,0x60,0x00,0xf8,0x31,0xc3,0xc6,0x0f,
    0xfc,0xce,0x01,0x60,0x00,0xdc,0x38,0xc3,0xf6,0x3c,
    0xfc,0x86,0x81,0xff,0x1f,0xfc,0xdb,0xc3,0x7e,0x38,
    0x30,0x97,0x83,0xff,0x1f,0xfc,0xdf,0xc1,0xf6,0x3f,
    0x78,0x3f,0x03,0x60,0x00,0x78,0x0f,0xc0,0xe6,0x0f,
    0xf8,0x3b,0x01,0x60,0x00,0xf8,0xdb,0xc0,0x06,0x03,
    0xf8,0x18,0xc0,0xff,0x3f,0xf8,0xfb,0xc3,0xfc,0x3f,
    0xfc,0x1d,0xc0,0xff,0x3f,0x78,0xff,0xc3,0xfc,0x3f,
    0xbc,0xdd,0x00,0x60,0x00,0x78,0xcf,0xc0,0x0e,0x03,
    0x3e,0xcc,0x01,0x60,0x00,0xf8,0xc3,0xc0,0x27,0x1b,
    0x34,0x8e,0x01,0x60,0x00,0xf8,0xff,0xc3,0x77,0x3b,
    0x30,0xee,0x03,0x60,0x00,0x6c,0xff,0xc3,0x30,0x33,
    0x30,0xff,0x03,0x7e,0x00,0x6c,0xc3,0xc0,0x38,0x73,
    0x30,0x7f,0x03,0x3c,0x00,0xcc,0xc3,0xc0,0xd0,0x23,
    0x30,0x00,0x01,0x00,0x00,0x84,0xc1,0xc0,0xc0,0x01,
    0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,
  };
  auto& d = M5.Display;
  d.fillRect(113, 5, 94, 24, 0xef7d);
  d.drawXBitmap(120, 7, label, 80, 20, (uint16_t)0x1084, (uint16_t)0xef7d);
}

const uint8_t NO_TOUCH_EVENT = 255;
uint8_t pollScreen() {
  const uint32_t now = millis();
  const bool wasTracking = press.tracking();
  static uint16_t recovered = 0, badReads = 0;
  uint8_t zone = EV_TAP;
  auto signal = BeltGesture::Empty;
  // 底层会保留刚抬起的触点，数量不一定等于实际按下的手指数。
  for (size_t i = 0; i < M5.Touch.getCount(); ++i) {
    const auto& point = M5.Touch.getDetail(i);
    if (!point.isPressed()) continue;
    const auto& raw = M5.Touch.getTouchPointRaw(i);
    if ((!animCamera && point.y >= 221) || raw.y >= 240)
      zone = raw.x < 107 ? EV_BTN_A : raw.x < 214 ? EV_BTN_B : EV_BTN_C;
    signal = BeltGesture::Contact;
    break;
  }
  // CoreS3 的显示驱动由中断引脚决定是否访问触控芯片。引脚短暂变高
  // 不等于手指已离开，必须从内置 I2C 总线复核实际触点。
  if (wasTracking && signal != BeltGesture::Contact && verifyTouch) {
    signal = readPanelContact();
    if (signal == BeltGesture::Contact) ++recovered;
    if (signal == BeltGesture::Invalid) ++badReads;
  }
  const uint8_t context = (uint8_t)state * (MAX_CARDS + 1) + (activeCard + 1);
  const auto result = press.step(now, signal, zone, context, state == ST_IDLE && !animOn);
  if (!wasTracking && press.tracking()) {
    recovered = badReads = 0;
    Serial.printf("[触控] 按下 state=%d t=%lu\n", state, (unsigned long)now);
  }
  const bool armed = state == ST_TRANSFORMED && press.armed(now);
  if (armed && !holdCue) {
    holdCue = true;
    Serial.printf("[长按] 已就绪 %lums 等待抬手\n", (unsigned long)press.duration(now));
    if (!animOn) drawHoldCue();
  }
  if (!armed) holdCue = false;
  if (wasTracking && !press.tracking()) {
    Serial.printf("[触控] 复核按住=%u 断续=%u 读失败=%u 末次=%d 时长=%lums\n",
                  recovered, press.gaps(), badReads, (int)signal, (unsigned long)press.duration(now));
  }
  if (result == BeltGesture::None) return NO_TOUCH_EVENT;
  Serial.printf("[手势] %lums %s\n", (unsigned long)press.duration(now), press.tracking() ? "writer" : "up");
  return result == BeltGesture::Hold ? (uint8_t)EV_HOLD : press.zone();
}

void pollScreenAction() {
  uint8_t evt = pollScreen();
  if (evt == NO_TOUCH_EVENT) return;
  lastActiveMs = millis();
  Serial.printf("[触摸] evt=%d state=%d\n", evt, state);

  if (state == ST_IDLE && evt == EV_HOLD && !animOn) {     // 长按屏=写卡/绑定模式(系统功能, 不走配置)
    animQueueClear();
    stopForBufferReuse();
    writerLoop();
    return;
  }
  if (activeCard < 0) return;
  const uint8_t base = (uint8_t)state * 6;
  // 变身前底边仍可点屏确认/反悔，除非干员专门配置了该键。
  if (evt >= EV_BTN_A && state != ST_TRANSFORMED) {
    if (g_ovIdx != activeCard) parseOpJson(activeCard);
    if (!g_ov.used[base + evt]) evt = EV_TAP;
  }
  fireAction(activeCard, base + evt);
}

/* ---------- 写卡模式 ---------- */

void uiWriter(int8_t sel) {
  auto& d = M5.Display;
  d.fillScreen(TFT_BLACK);
  d.setTextDatum(middle_center);
  d.setFont(&fonts::FreeSansBold12pt7b);
  d.setTextColor(TFT_ORANGE, TFT_BLACK);
  d.drawString("WRITER MODE", d.width() / 2, 18);
  d.fillRoundRect(20, 48, d.width() - 40, 52, 8, cards[sel].color);
  d.setTextColor(TFT_BLACK);
  d.setFont(&fonts::FreeSansBold18pt7b);
  d.drawString(cards[sel].name, d.width() / 2, 74);
  d.setTextColor(TFT_WHITE, TFT_BLACK);
  d.setFont(&fonts::FreeSans9pt7b);
  d.drawString("tap:next  hold:exit", d.width() / 2, 130);
  d.drawString("tap card: write/bind", d.width() / 2, 152);
  drawBeltCredits(185);
}

bool writeNameToSticker(PICC& picc, int8_t sel) {
  // detect 已让卡进入 HALT。复用同一张卡的 UID 唤醒，不能再探测另一张卡。
  if (!nfc_a.identify(picc) || !picc.supportsNDEF() || !nfc_a.reactivate(picc)) return false;
  bool valid{};
  Record r{};
  bool verified = false;
  if (nfc_a.ndefIsValidFormat(valid) && (valid || nfc_a.mifareUltralightChangeFormatToNDEF())
      && r.setTextPayload(cards[sel].name, "en")) {
    TLV msg{};
    msg.push_back(r);
    char name[24];
    verified = nfc_a.ndefWrite(msg) && readActiveName(name, sizeof(name))
               && !strcasecmp(name, cards[sel].name);
  }
  nfc_a.deactivate();
  return verified;
}

void writerLoop() {
  int8_t sel = 0;
  std::string lastWrittenUid;
  uiWriter(sel);
  Serial.println("=== 写卡模式: 点屏切换角色, 长按退出, 贴卡写入或本机绑定 ===");
  while (true) {
    M5.update();
    Units.update();
    uint8_t evt = pollScreen();
    if (evt == EV_HOLD) {                             // 长按屏退出
      nfc_a.deactivate();
      state = ST_IDLE;
      lastActiveMs = millis();
      uiIdle();
      Serial.println("[写卡] 退出");
      return;
    }
    if (evt != NO_TOUCH_EVENT && cardCount > 0) {      // 点屏切换角色
      sel = (sel + 1) % cardCount;
      uiWriter(sel);
    }
    PICC probe{};
    if (!nfc_a.detect(probe, 25)) {
      lastWrittenUid.clear();
    } else {
      const auto tapUid = probe.uidAsString();
      // 对不遵守 HALT 的贴纸，一次贴卡只写一次，等待移开期间仍允许长按退出。
      if (!tapUid.empty() && tapUid == lastWrittenUid) { delay(20); continue; }
      lastWrittenUid = tapUid;
      const bool byUid = !writeNameToSticker(probe, sel);
      // 可写卡通过回读后清理旧绑定；只读卡必须成功落盘，才能显示本机绑定成功。
      const char* error = bindUid(tapUid.c_str(), byUid ? cards[sel].name : nullptr);
      const bool ok = !error;
      M5.Speaker.tone(ok ? 2600 : 400, 80);
      auto& d = M5.Display;
      d.fillScreen(ok ? TFT_DARKGREEN : TFT_RED);
      d.setTextDatum(middle_center);
      d.setTextColor(TFT_WHITE);
      d.setFont(&fonts::FreeSansBold18pt7b);
      d.drawString(ok ? (byUid ? "BOUND (UID)" : "WRITE OK") : "WRITE FAIL",
                   d.width() / 2, d.height() / 2 - 14);
      d.setFont(&fonts::FreeSans9pt7b);
      d.drawString(ok ? cards[sel].name : error, d.width() / 2, d.height() / 2 + 24);
      Serial.printf("[写卡] %s -> %s\n", cards[sel].name,
                    ok ? (byUid ? "BOUND (UID)" : "WRITE OK") : error);
      delay(1200);
      uiWriter(sel);
    }
    delay(20);
  }
}

/* ---------- USB素材直传: PING3 -> BELT3, CRC/PUT3, 兼容旧版 PUT2 ---------- */
#include <esp_rom_crc.h>
bool usbXfer = false;
uint32_t usbActivity = 0;
uint16_t usbOk = 0, usbFail = 0;
uint32_t usbBytes = 0;
char usbLast[32] = "--";

// FAT 不支持直接覆盖式 rename。独占串口传输期间，根目录只保留一个在途事务。
const char* USB_TMP = "/beltusb.tmp";
const char* USB_BAK = "/beltusb.bak";
const char* USB_TXN = "/beltusb.txn";

bool usbPathOk(const String& path) {
  if (path.length() < 2 || path.length() > 192 || path[0] != '/' ||
      path.endsWith("/") || path.indexOf("//") >= 0 || path.indexOf("/.") >= 0 ||
      path.indexOf('\\') >= 0 || path.indexOf(':') >= 0) return false;
  String lower = path;
  lower.toLowerCase();
  return !lower.startsWith("/beltusb.") && !lower.startsWith("/uidmap.");
}

bool usbReadCrc(const String& path, size_t& size, uint32_t& crc) {
  File f = SD.open(path);
  if (!f || f.isDirectory()) return false;
  static uint8_t buf[4096];
  size = f.size();
  crc = 0;
  for (size_t left = size; left; ) {
    size_t n = left > sizeof(buf) ? sizeof(buf) : left;
    if (f.read(buf, n) != n) return false;
    crc = esp_rom_crc32_le(crc, buf, n);
    left -= n;
  }
  return true;
}

String usbJournal(const String& path) {
  uint32_t crc = esp_rom_crc32_le(0, (const uint8_t*)path.c_str(), path.length());
  return path + "\n" + String(crc, HEX);
}

String usbReadJournal() {
  File f = SD.open(USB_TXN);
  char buf[211];
  if (!f || f.size() >= sizeof(buf) || f.read((uint8_t*)buf, f.size()) != f.size()) return "";
  buf[f.size()] = 0;
  return String(buf);
}

bool usbRecoverPending() {
  if (SD.exists(USB_BAK)) {
    String record = usbReadJournal();
    int sep = record.indexOf('\n');
    String path = record.substring(0, sep);
    if (sep < 1 || !usbPathOk(path) || record != usbJournal(path)) return false;
    if (!SD.exists(path)) {
      if (!SD.rename(USB_BAK, path)) return false;  // 原文件已挪走，新文件还未就位
    } else if (SD.exists(USB_TMP) || !SD.remove(USB_BAK)) return false;
  }
  if (SD.exists(USB_TXN) && !SD.remove(USB_TXN)) return false;
  return !SD.exists(USB_TMP) || SD.remove(USB_TMP);
}

bool usbCommit(const String& path) {
  if (SD.exists(path)) {
    File prev = SD.open(path);
    if (!prev || prev.isDirectory()) return false;
    prev.close();
    String record = usbJournal(path);
    File journal = SD.open(USB_TXN, FILE_WRITE);
    if (!journal || journal.print(record) != record.length()) return false;
    journal.close();
    if (usbReadJournal() != record) return false;
    if (!SD.rename(path, USB_BAK)) return false;
  }
  if (!SD.rename(USB_TMP, path)) return false;
  return usbRecoverPending();
}

void usbUi() {
  auto& d = M5.Display;
  d.fillScreen(TFT_BLACK);
  d.setTextDatum(middle_center);
  d.setFont(&fonts::FreeSansBold12pt7b);
  d.setTextColor(TFT_ORANGE, TFT_BLACK);
  d.drawString("USB LINK", d.width() / 2, 24);
  d.setFont(&fonts::FreeSans9pt7b);
  d.setTextColor(TFT_WHITE, TFT_BLACK);
  d.drawString("Transfer - keep USB connected", d.width() / 2, 52);
  d.setFont(&fonts::FreeSansBold12pt7b);
  d.setTextColor(TFT_GREEN, TFT_BLACK);
  d.drawString("OK:" + String(usbOk) + "  FAIL:" + String(usbFail), d.width() / 2, d.height() / 2 + 6);
  d.setFont(&fonts::FreeSans9pt7b);
  d.setTextColor(0xAAAAAA, TFT_BLACK);
  d.drawString(String(usbBytes / 1024) + " KB", d.width() / 2, d.height() / 2 + 32);
  d.drawString(String(usbLast), d.width() / 2, d.height() - 18);
}

void usbEnter() {                        // 冻结游戏进入传输模式(只做一次)
  if (usbXfer) return;
  usbXfer = true;
  clipsFree();                           // 停声+释放PSRAM缓存(SD专职传输)
  video.dropIntros();
  animQueueClear();
  screenFlashStart = 0;
  state = ST_IDLE;
  activeCard = -1;
  usbUi();
  Serial.println("[USB] 传输模式");
}

void usbEnsureDirs(const String& path) {
  int idx = 0;
  while ((idx = path.indexOf('/', idx + 1)) > 0) {
    String d = path.substring(0, idx);
    if (!SD.exists(d)) SD.mkdir(d);
  }
}

// 双方逐块握手，接收、写入、回读校验完成后才能替换原件。
bool usbReceive(const String& line, bool checked) {
  int start = checked ? 14 : 5;
  int sp = line.lastIndexOf(' ');
  if (sp <= start || (checked && line[13] != ' ')) return false;
  String path = line.substring(start, sp);
  if (!usbPathOk(path) || !usbRecoverPending()) return false;
  String count = line.substring(sp + 1);
  long nbytes = count.toInt();
  if (nbytes < 0 || count != String(nbytes) || (!nbytes && path.equalsIgnoreCase("/belt.cfg"))) return false;
  size_t size = (size_t)nbytes;
  uint32_t expected = 0;
  if (checked) {
    for (int i = 5; i < 13; i++) if (!isxdigit((unsigned char)line[i])) return false;
    expected = strtoul(line.substring(5, 13).c_str(), nullptr, 16);
  }
  snprintf(usbLast, sizeof(usbLast), "%s", path.substring(path.lastIndexOf('/') + 1).c_str());
  usbUi();
  usbEnsureDirs(path);
  File f = SD.open(USB_TMP, FILE_WRITE);
  if (!f) return false;
  Serial.println("RDY");
  uint8_t buf[128];
  uint32_t crc = 0;
  for (size_t got = 0; got < size;) {
    size_t want = size - got;
    if (want > sizeof(buf)) want = sizeof(buf);
    uint32_t last = millis();
    for (size_t have = 0; have < want;) {
      int c = Serial.read();
      if (c >= 0) { buf[have++] = (uint8_t)c; last = millis(); }
      else if (millis() - last >= 10000) return false;
      else delay(1);
    }
    if (f.write(buf, want) != want) return false;
    crc = esp_rom_crc32_le(crc, buf, want);
    got += want;
    Serial.println("CK");
    if ((got & 0x3FFF) == 0) {
      snprintf(usbLast, sizeof(usbLast), "%luK", (unsigned long)(got / 1024));
      usbUi();
    }
  }
  f.close();
  size_t saved;
  uint32_t readCrc;
  if ((checked && crc != expected) || !usbReadCrc(USB_TMP, saved, readCrc) ||
      saved != size || readCrc != crc || !usbCommit(path)) return false;
  usbBytes += size;
  return true;
}

void usbPump() {
  // 中途关掉工坊/拔线不再一直卡在传输界面。等待重启前仍可重新连接并补传。
  if (usbXfer && millis() - usbActivity > 30000) ESP.restart();
  static String line;
  static bool overflow = false;
  while (Serial.available()) {
    int ch = Serial.read();
    if (ch < 0) return;
    if (ch == '\r') continue;
    if (ch != '\n') {
      if (line.length() >= 224) overflow = true;
      else line += (char)ch;
      continue;
    }
    String cmd = line;
    line = "";
    if (overflow) { overflow = false; continue; }
    cmd.trim();
    if (cmd != "PING" && cmd != "PING3" && cmd != "RST" &&
        !cmd.startsWith("MKDIR ") && !cmd.startsWith("SIZE ") &&
        !cmd.startsWith("CRC ") && !cmd.startsWith("PUT2 ") && !cmd.startsWith("PUT3 ")) continue;
    usbEnter();
    if (cmd == "PING" || cmd == "PING3") {
      Serial.println(cmd == "PING3" ? "BELT3" : "OK");
    } else if (cmd == "RST") {
      Serial.println("OK");
      delay(150);
      ESP.restart();
    } else if (cmd.startsWith("MKDIR ")) {
      String d = cmd.substring(6);
      Serial.println(usbPathOk(d) && (SD.exists(d) || SD.mkdir(d)) ? "OK" : "ERR");
    } else if (cmd.startsWith("SIZE ") || cmd.startsWith("CRC ")) {
      bool checked = cmd.startsWith("CRC ");
      String path = cmd.substring(checked ? 4 : 5);
      if (!usbPathOk(path)) Serial.println("ERR path");
      else if (!SD.exists(path)) Serial.println("-1");
      else if (checked) {
        size_t size;
        uint32_t crc;
        if (usbReadCrc(path, size, crc)) Serial.printf("%u %08lx\n", (unsigned)size, (unsigned long)crc);
        else Serial.println("ERR read");
      } else {
        File f = SD.open(path);
        if (f) Serial.println((unsigned long)f.size());
        else Serial.println("ERR read");
      }
    } else {
      if (usbReceive(cmd, cmd.startsWith("PUT3 "))) {
        usbOk++;
        Serial.println("DONE");
      } else {
        usbFail++;
        Serial.println(usbRecoverPending() ? "ERR transfer" : "ERR recovery");
      }
      usbUi();
    }
    usbActivity = millis();
    return;
  }
}

/* ---------- 主流程 ---------- */

BeltBootState prepareBelt() {
  if (!SD.begin(GPIO_NUM_4, SPI, 20000000)) {     // 20MHz: 音频读取提速5倍(默认4MHz太慢)
    return BeltBootState::MissingCard;
  }
  if (!usbRecoverPending()) Serial.println("[USB] 上次传输未恢复，请检查 TF 卡根目录 beltusb.bak 和 beltusb.txn");
  if (!loadConfig()) return BeltBootState::MissingConfig;
  Serial.printf("[配置] 角色数=%d 音量=%d 灯珠=%ld\n", cardCount, cfgVolume, (long)cfgLedCount);
  loadUidMap();
  Serial.printf("[配置] UID绑定=%d\n", uidBindCount);

  const int8_t bound = uidBindCount == 1 ? findCardByUid(uidBinds[0].uid) : -1;
  int8_t warm = -1;
  {  // 干员行为配置: 读入各角色 op.json(可选), 顺手应用其中的主题色
    loadOpBlobs();
    bool anyColor = false;
    for (uint8_t c = 0; c < cardCount; c++) {
      if (!opJson[c]) continue;
      parseOpJson(c);
      if (g_ov.loopMusic && (warm < 0 || bound == c)) warm = c;
      if (g_ov.homeMusic && (homeCard < 0 || bound == c)) homeCard = c;
      if (g_ov.colorSet) { cards[c].color = g_ov.color; anyColor = true; }
      // 自定义变身/攻击等不在默认八段中，也要在放声前完成帧数统计。
      for (const auto& act : g_ov.act) {
        for (uint8_t j = 0; j < act.anim.n; ++j) {
          char path[56];
          snprintf(path, sizeof(path), "%s/anim/%s", cards[c].dir, act.anim.dir[j]);
          countFrames(path);
        }
      }
    }
    g_ovIdx = -2;                       // 开机缓存作废, 首次触发时按角色重解析
    if (anyColor) Serial.println("[配置] op.json 主题色已应用");
  }

  {  // 预热动画帧数缓存: 开机一次数完, 触发动画时零SD.exists等待
    const char* AN[8] = {"start", "idle", "interact", "attack",
                         "die", "skill3_begin", "skill3_loop", "skill3_end"};
    for (uint8_t c = 0; c < cardCount; c++)
      for (uint8_t k = 0; k < 8; k++) {
        char d[48];
        snprintf(d, sizeof(d), "%s/anim/%s", cards[c].dir, AN[k]);
        countFrames(d);
      }
    Serial.printf("[配置] 帧数缓存 %d 个动画目录\n", dirCountN);
  }

  verifyTouch = M5.getBoard() == m5::board_t::board_M5StackCoreS3 ||
                M5.getBoard() == m5::board_t::board_M5StackCoreS3SE;
  if (verifyTouch) {
    auto signal = readPanelContact();
    if (signal == BeltGesture::Invalid) signal = readPanelContact();
    verifyTouch = signal != BeltGesture::Invalid;
  }
  Serial.printf("[触控] 硬件复核=%d\n", verifyTouch);
  M5.Speaker.setVolume(cfgVolume);
  music.begin();
  video.begin();
  preloadErrorSound();
  if (homeCard >= 0) {
    snprintf(homeLoop.path, sizeof(homeLoop.path), "%s/home.wav", cards[homeCard].dir);
    if (!SD.exists(homeLoop.path))
      snprintf(homeLoop.path, sizeof(homeLoop.path), "%s/idle.wav", cards[homeCard].dir);
    warm = homeCard;
  }
  animBg = M5.Display.color565(32, 26, 18);          // 动画底色(与PC端gif_to_frames的BG一致)
#if LED_ENABLE
  if (cfgLedOn) {
    strip.setPin(cfgLedPin);
    strip.updateLength(cfgLedCount);
    strip.begin();
    strip.setBrightness(cfgLedBright);
    if (cfgCameraIdle) strip.clear();
    else strip.fill(dimColor(0x2A4D6E, 15));
    strip.show();
  } else Serial.println("[配置] LED=0, 灯带已关闭");
#endif

  auto sda = M5.getPin(m5::pin_name_t::port_a_sda);
  auto scl = M5.getPin(m5::pin_name_t::port_a_scl);
  Wire.end();
  Wire.begin(sda, scl, 400 * 1000U);
  if (!Units.add(unit, Wire) || !Units.begin()) {
    Serial.println("[错误] Unit NFC 初始化失败: 查Grove线是否接Port A");
  }

  // 让初始读卡和预载利用开机画面。对超大曲库、慢卡和 USB 命令设置明确的退出条件。
  if (warm >= 0) {
    const uint32_t started = millis();
    clipsLoadAsync(warm, true);
    while ((loading || loadQHead < loadQLen) && clipCount < 20 &&
           millis() - started < 3500 && !Serial.available()) {
      clipLoadStep();
      delay(1);
    }
    if (homeLoop.data) updateLoopMusic();
    const char* first[] = {"start", "attack", "henshin", "skill3_begin", "die", "interact",
                           "idle", "ready", "awake", "skill3_loop", "skill3_end"};
    for (auto slot : first) {
      if (millis() - started >= 3900 || Serial.available()) break;
      char dir[56];
      snprintf(dir, sizeof(dir), "%s/anim/%s", cards[warm].dir, slot);
      if (countFrames(dir)) video.cacheIntro(dir);
    }
    for (int i = 0; i < video.count && millis() - started < 4100 && !Serial.available(); ++i)
      video.primeSecond(i);
    Serial.printf("[缓存] %s 音频=%u 首帧=%d 耗时=%lums PSRAM剩余=%u\n",
                  cards[warm].name, clipCount, video.count, millis() - started, (unsigned)ESP.getFreePsram());
  }
  return BeltBootState::Ready;
}

void startBelt(BeltBootState boot) {
  if (boot == BeltBootState::MissingCard) {
    M5.Display.fillScreen(TFT_RED);
    M5.Display.setTextDatum(middle_center);
    M5.Display.setTextColor(TFT_WHITE);
    M5.Display.setFont(&fonts::FreeSansBold12pt7b);
    M5.Display.drawString("NO TF CARD", M5.Display.width() / 2, M5.Display.height() / 2);
    while (true) {
      Serial.println("[等待] TF卡未插入 (需FAT32, 根目录放 belt.cfg)");
      delay(1000);
    }
  }
  if (boot == BeltBootState::MissingConfig) {
    M5.Display.fillScreen(TFT_RED);
    M5.Display.setTextDatum(middle_center);
    M5.Display.setTextColor(TFT_WHITE);
    M5.Display.setFont(&fonts::FreeSansBold12pt7b);
    M5.Display.drawString("NO /belt.cfg", M5.Display.width() / 2, M5.Display.height() / 2);
    Serial.println("[等待] 请用腰带工坊 USB 补传 belt.cfg，或取出 TF 卡修复");
    while (true) { usbPump(); delay(2); }
  }
  M5.update();
  if (M5.BtnA.isPressed()) { stopForBufferReuse(); writerLoop(); }

  lastActiveMs = millis();
  randomSeed(micros());
  uiIdle();
  updateLoopMusic();
  Serial.println("[腰带] 就绪 v3.9.3: 连续配乐, 松手判定必杀/解除, 音频/绑定/USB保护, "
                 "刷卡选定→点屏确认→再刷变身→点屏必杀");
}

void loop() {
  static uint32_t lastPoll = 0;
  M5.update();
  Units.update();
  usbPump();                            // USB素材直传: 收到协议命令即进入传输模式
  if (usbXfer) { delay(2); return; }    // 传输期间游戏全部冻结, 只泵串口
  pollScreenAction();                   // 输入先于读图，松手后在本轮直接发声
  updateDenied();
  animUpdate();
  idlePulseUpdate();
  const uint32_t sincePoll = millis() - lastPoll;
  if (sincePoll >= 32 && (!animOn || (int32_t)(animDue - millis()) >= 9 || sincePoll >= 95)) {
    lastPoll = millis();
    pollNfc();
  }
  clipLoadStep();
  updateLoopMusic();
  screenFlashUpdate();
#if LED_ENABLE
  ledUpdate();
#endif

  static int8_t curBright = -1;
  // 动画播放中(含idle循环)=正在运行, 不息屏; 仅无卡IDLE超时才调暗(刷卡即亮)
  int8_t want = (animOn || millis() - lastActiveMs < SCREEN_DIM_MS) ? BRIGHT_ACTIVE : BRIGHT_DIM;
  if (want != curBright) { M5.Display.setBrightness(want); curBright = want; }

  delay(animOn ? 1 : 4);
}
