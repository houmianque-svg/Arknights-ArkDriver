# -*- coding: utf-8 -*-
"""腰带傻瓜测试包打包器
一键产出可分发zip: 解压后双击 一键烧录.bat 烧固件, 把 sd-card 内容拷进TF卡即可玩。
步骤: arduino-cli编译 → esptool合并bin → (缓存)冻结esptool.exe → 组装目录 → zip
用法: python tools/make_tester_package.py [版本号, 默认v3.9.3]
依赖: arduino-cli, pip包 esptool/pyinstaller(仅首次冻结esptool时需要)
"""
import os
import shutil
import subprocess
import sys
import hashlib
import tempfile
import re
from pathlib import Path

from make_studio_package import VERSION as STUDIO_VERSION, attach, freeze_studio
from check_credits import check_credits

VER = sys.argv[1] if len(sys.argv) > 1 else "v3.9.3"
if not re.fullmatch(r"v[0-9]+(?:\.[0-9]+){2}", VER):
    sys.exit("版本号格式应为 v3.9.3")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "tools", "_cache")
WORK = tempfile.TemporaryDirectory(prefix="belt_release_")
BUILD = os.path.join(WORK.name, "build")
STAGE = os.path.join(WORK.name, "stage")
OUT = os.path.join(ROOT, "release", f"腰带测试包_{VER}_工坊{STUDIO_VERSION}")
FQBN = "esp32:esp32:m5stack_cores3"

BAT = """@echo off
title Belt Firmware Flasher {ver}
rem Launcher for flash.ps1 (UTF-8 text lives there; this file stays ASCII)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0flash.ps1"
echo.
pause
"""

PS1 = r"""# 明日方舟腰带 固件一键烧录 (M5Stack CoreS3 / CoreS3 SE)
# 改进自测试者反馈: stub缺失自动回退ROM直写 / 列出候选口，必须由用户选择 / 固件自检 / hash校验
$ErrorActionPreference = "Continue"
$here = $PSScriptRoot
$esp  = Join-Path $here "esptool.exe"
$fw   = Join-Path $here "belt_FWVER.bin"

function Banner {
  Clear-Host
  Write-Host "==============================================" -ForegroundColor Cyan
  Write-Host "  明日方舟腰带 . 固件一键烧录 FWVER" -ForegroundColor Cyan
  Write-Host "  青岛雀食二次元主题餐厅 × 苏牧之丶 · 联合研发" -ForegroundColor Yellow
  Write-Host "  适用: M5Stack CoreS3 / CoreS3 SE" -ForegroundColor Gray
  Write-Host "==============================================" -ForegroundColor Cyan
  if (-not (Test-Path $fw)) {
    Write-Host "错误: 找不到固件文件 belt_FWVER.bin (请勿单独移动exe)" -ForegroundColor Red
    exit 1
  }
}

function Test-Firmware {                        # 固件自检: 头0xE9 + 0x8000分区表AA50
  try {
    $b = [System.IO.File]::ReadAllBytes($fw)
    return ((Get-FileHash -Algorithm SHA256 -LiteralPath $fw).Hash -eq "FWSHA256") -and ($b.Length -ge 0x8010) -and ($b[0] -eq 0xE9) -and
           ($b[0x8000] -eq 0xAA) -and ($b[0x8001] -eq 0x50)
  } catch { return $false }
}

function Find-BeltPorts {
  Get-CimInstance Win32_PnPEntity -ErrorAction SilentlyContinue |
    Where-Object { $_.DeviceID -like "*VID_303A*" -and $_.Name -match "\(COM\d+\)" } |
    ForEach-Object { Write-Host "候选设备 $($_.Name) $($_.DeviceID)" }
}

function Try-Flash($extra) {                    # 返回 ok / nostub / fail
  Write-Host ""
  Write-Host ">> 正在烧录固件 (15~35秒, 期间请勿拔线/碰设备) ..." -ForegroundColor Yellow
  # Tee: 实时显示+留档判断 (管道接Out-Host防函数返回值混入输出行)
  & $esp --chip esp32s3 @extra --baud 921600 write-flash 0x0 $fw 2>&1 |
    Tee-Object -Variable out | Out-Host
  if ($LASTEXITCODE -eq 0 -and ($out -match "Hash of data verified")) { return "ok" }
  if ((($out | Out-String) -match "stub data is missing")) { return "nostub" }
  return "fail"
}

function Flash-Port($port) {                    # 对指定口烧录, 自动处理stub缺失回退
  $r = Try-Flash @("-p", $port)
  if ($r -eq "nostub") {
    Write-Host ">> 该工具缺少stub数据, 改用ROM直写模式(约35秒, 效果相同)..." -ForegroundColor Yellow
    $r = Try-Flash @("-p", $port, "--no-stub")
  }
  return ($r -eq "ok")
}

Banner
if (-not (Test-Firmware)) {
  Write-Host "错误: 固件文件校验不过(可能没解压完整), 请重新解压整个包再试" -ForegroundColor Red
  exit 1
}

while ($true) {
  Find-BeltPorts
  $ports = [System.IO.Ports.SerialPort]::GetPortNames()
  Write-Host "当前串口 $($ports -join ', ')"
  Write-Host "请拔插腰带核对新增串口。烧录会覆盖所选设备上的程序，其他开发板请先断开。" -ForegroundColor Yellow
  $n = Read-Host "输入腰带的 COM 号（如 COM4 或 4），回车刷新，q 退出"
  if ($n -eq 'q' -or $null -eq $n) { exit 1 }
  if ($n.Trim() -notmatch '^(?:COM)?([1-9][0-9]*)$') { continue }
  $port = "COM$($Matches[1])"
  if ($port -notin $ports) { Write-Warning "未找到 $port"; continue }
  if ((Read-Host "确认烧录到 $port 请输入 Y，回车返回") -ne "Y") { continue }
  if (Flash-Port $port) { break }
  Write-Warning "烧录或校验失败，请核对设备和串口后重试。"
}

Write-Host ""
Write-Host "================================================" -ForegroundColor Green
Write-Host " 烧录成功(数据校验通过)! 腰带已自动重启" -ForegroundColor Green
Write-Host " (插入配置好的 TF 卡后，屏幕应显示 RHODES ISLAND)" -ForegroundColor Green
Write-Host "================================================" -ForegroundColor Green

# ---------- TF卡素材拷贝 ----------
Write-Host ""
Write-Host "第二步: 把示例素材放进TF卡"
Write-Host "把TF卡用读卡器插到电脑上(卡需FAT32格式, 新卡一般出厂即是)"
$p = Read-Host "输入读卡器盘符字母(如 F), 直接回车=跳过(稍后自己拷)"
if ($p -and $p -ne "q") {
  try {
    if ($p.Trim() -notmatch '^([A-Za-z]):?$') { throw "请输入单个盘符。" }
    $root = "$($Matches[1].ToUpper()):\"
    $drive = [System.IO.DriveInfo]::new($root)
    if (!$drive.IsReady -or $drive.DriveFormat -ne 'FAT32') { throw "请核对 TF 卡，要求 FAT32。" }
    $src = Join-Path $here "sd-card"
    $items = Get-ChildItem -LiteralPath $src -ErrorAction Stop
    foreach ($item in $items) {
      if (Test-Path -LiteralPath (Join-Path $root $item.Name) -ErrorAction Stop) {
        throw "$root 已有 $($item.Name)。为保留原数据，本次不复制任何示例。"
      }
    }
    if ((Read-Host "确认把示例复制到 $root ($($drive.VolumeLabel)) 请输入 Y") -eq 'Y') {
      # 最后写配置，避免半套素材被当成一次完整安装。
      foreach ($item in ($items | Sort-Object { $_.Name -eq 'belt.cfg' })) {
        Copy-Item -LiteralPath $item.FullName -Destination $root -Recurse -ErrorAction Stop
      }
      Write-Host "拷贝完成！安全弹出 TF 卡，插回腰带开机。" -ForegroundColor Green
    }
  } catch {
    Write-Warning "示例未完成，请检查 TF 卡。$($_.Exception.Message)"
    exit 2
  }
}

Write-Host ""
Write-Host "=============================================="
Write-Host " 玩法速查:" -ForegroundColor Cyan
Write-Host "  刷通行证=选定角色   点屏=确认   再刷一次=变身!"
Write-Host "  变身后: 短按松手=必杀   按满2秒再松手=解除变身"
Write-Host "  加自己角色/改行为: 见 使用说明.txt"
Write-Host "=============================================="
"""

README = f"""==============================================
 方舟驱动器 · ARK DRIVER  测试包 {VER}
 青岛雀食二次元主题餐厅 × 苏牧之丶 · 联合研发
==============================================

【这是什么】
一套"解压就能玩"的测试包: 双击一个文件烧好固件, 把示例素材拷进TF卡,
本包使用三个电子音角色，不含游戏动画。可以体验刷卡→确认→变身→必杀→解除。想换自己的声音/动画也行。

【包内容】
  一键烧录.bat        ← 第一步: 双击它(内部调用 flash.ps1)
  flash.ps1           烧录脚本(显示候选设备，手动核对串口)
  esptool.exe         烧录工具(独立版, 无需装Python)
  belt_{VER}.bin     固件(适配 CoreS3 和 CoreS3 SE)
  sd-card/            第二步: 整个文件夹的内容拷到TF卡根目录
  _internal/          工坊运行库。请完整解压后使用，不能单独移动工坊 EXE。
  腰带工坊.exe        导入声音与动画、配置十段配乐和触发动作、USB 同步
  腰带工坊使用教程    按 F1 打开图文教程，可按章节观看视频

【你需要准备】
  1. 腰带: M5Stack CoreS3 或 CoreS3 SE, 且 Unit NFC 已接在 Port A(Grove口)
  2. 一根 USB-C 线(连接电脑)
  3. TF卡(microSD, FAT32格式——新卡出厂一般就是) + 读卡器
  4. Windows 10/11 电脑

【三步开玩】
  1. 断开其他开发板，插拔腰带确认新增 COM 号 → 双击"一键烧录.bat" → 选串口确认
     · 烧录约30~60秒, 完成后腰带自动重启。先显示联合研发署名至少2秒，再进入待机或提示缺卡
  2. 新卡用读卡器复制 sd-card 文件夹内容到卡根目录。升级保留原卡，跳过拷贝。
     (脚本的提示框里直接输盘符也能一键拷)
  3. TF卡插回腰带, 开机 → 拿已绑定的通行证在读卡区刷一下开玩!
     · 还没绑卡的贴纸: 开机后按住屏幕2秒进写卡模式, 贴卡自动绑定

【玩法速查】
  刷通行证(待机时)     选定角色(播待机音)
  点屏幕               确认
  确认后再刷通行证     变身!(变色+灯带推进)
  变身后点屏幕主体     必杀(无动画时爆闪+必杀音)
  变身后点屏幕底部     最下方19像素左/中/右分别为 A/B/C 攻击
  变身后刷有效卡       切到本次所刷角色并播放随机语音
  变身后按满2秒再松手  解除变身，按住期间不触发
  刷未绑定的卡         红屏 ACCESS DENIED(正常彩蛋)
  待机时长按屏2秒      写卡/绑定模式(点屏切角色, 贴卡写入)

【佩戴实拍】
  带 camera=true 的角色使用 320×240 全屏动画，底边三个触摸区仍可用。
  belt.cfg 中加入 CAMERA_IDLE=1 可以在无角色时全黑待机。详见 {VER}.md。
  此固件测试包只附示例音效，拉普兰德实拍动画包需单独安装。
  腰带工坊的「阶段配乐」可设置空闲、三段等待和六段动作音乐。

【加自己的干员】(详见 sd-card/素材准备.txt)
  推荐: 双击"腰带工坊.exe" → 选TF卡目录 → "新建角色" →
    音频页: 选你的 mp3/wav 点槽位直接写入(自动转格式命名)
    动画页: 添加PRTS导出的GIF → 重新处理(自动抠背景+统一构图)
    素材检查页: 看还缺什么
  手动: 建文件夹放wav(命名规范见素材准备.txt), belt.cfg 加一行
    角色名=/文件夹名,0xRRGGBB, TF卡插回重启生效

【改干员行为(可选)】
  双击 腰带工坊.exe → 选干员 → 行为配置 → 左侧点触发 → 右侧下拉配置
  (哪个操作播哪条音效/放哪段动画/什么灯效) → 保存到TF卡对应文件夹
  改音乐请同步「音频和配置」。新增角色核对完整角色表后，再勾选覆盖全局 belt.cfg。
  也可以手写 op.json(支持//注释)，每个自定义池和动画序列各最多 6 项。

【常见问题】
  · 找不到串口: 拔插一次USB再试; 还不行→按住机身侧面Reset键约3秒
    (屏幕熄灭)松开, 让设备进入下载模式后再烧
  · 屏幕显示 NO TF CARD / NO /belt.cfg: TF卡没插好或不是FAT32,
    或belt.cfg不在卡根目录，检查配置，先备份再恢复。
  · 想调音量: 改TF卡里 belt.cfg 的 VOLUME(0~255)
  · 灯带: SE版没有; 标准版接了灯带把 belt.cfg 的 LED=0 改成 LED=1

【声明】
  允许二次开发、分享和销售。请保留联合研发署名，不冒充原创。详见 LICENSE 和 AUTHORS.md。
  在腰带工坊按 F2 可查看许可和复制署名。公开测试包使用合成音效，请自备有权使用的角色音像素材。
"""

SDREADME = """==============================================
 TF卡素材放置说明 (本文件夹内容 → 拷到TF卡根目录)
 青岛雀食二次元主题餐厅 × 苏牧之丶 · 联合研发
==============================================

【现状】
  belt.cfg + 三个测试角色(amiya/kaltsit/exusiai, 电子音占位) + error.wav
  拷进TF卡开机即可体验完整玩法; 占位音效替换成你自己的同名文件就能换声音。

【加一个自己的角色】
  1. 在TF卡根目录建文件夹, 例: /mysire
  2. 按下面命名放wav(WAV 16bit PCM 单声道, 44100Hz或22050Hz):
       standby.wav      刷卡选定时的待机音
       home.wav         开机和解除后的空闲音乐（可选）
       idle.wav / ready.wav / awake.wav  选定、确认、变身后三段循环音乐
       confirm1.wav ... 确认音(放几条随机播几条)
       transform.wav    变身
       attackA.wav attackB.wav attackC.wav   变身后三个触摸键的攻击音
       finisher1.wav ... 必杀(随机池)
       voice1.wav ...   变身后刷卡的随机语音池
       release.wav      解除变身
     (只放常用的也行, 缺的触发自动跳过)
  3. belt.cfg 角色表加一行:  MYROLE=/mysire,0xFF6699
     (角色名建议英文, =后面是文件夹和主题色)
  4. 保存, TF卡插回腰带重启

【绑定通行证贴纸】
  开机后按住屏幕2秒进写卡模式 → 点屏切换角色 → 空白NFC贴纸贴读卡区
  → 绿屏 WRITE OK 即写好; 手机NFC Tools写一条"文本记录"内容=角色名也可。
  (无法写入的贴纸会自动改用UID绑定, 仅本机 TF 卡有效，保留 uidmap.cfg)

【用腰带工坊做素材(比手动省事)】
  双击包根目录的 腰带工坊.exe → 选TF卡目录(或电脑上任意副本):
    新建角色(自动建文件夹+写belt.cfg)
    音频页: mp3/wav 选槽位写入, 自动转规格+命名+随机池编号
    动画页: 选择多帧 GIF, 自动抠背景/统一构图/生成帧序列
    素材检查页: 提示缺什么
  ★ USB刷入: 腰带用数据线连电脑 → 点"USB 同步" → 自动增量上传+
    重启生效。首次使用请先准备 TF 卡。传输前备份原卡配置。

【进阶1: 自定义每个操作的行为】
  角色文件夹里可放 op.json(可选): 定义 哪个状态+哪个操作 → 播什么音/
  放什么动画/什么灯效/切到什么状态。不想写JSON就用包里的
  腰带工坊.exe，在「行为配置」中编辑，点「保存更改」后生效。

【进阶2: 角色动画】(可选, 需要会一点电脑操作)
  角色文件夹下建 anim/目录名/ 放JPG帧序列(f001.jpg, f002.jpg...,
  建议320x240内小图, 同目录放box.txt内容为"x y w h"表示角色区在屏幕的
  偏移), 目录名按触发用: start/idle/interact/attack/die/
  skill3_begin/skill3_loop/skill3_end。缺哪个目录就跳过该段动画。
  有Python的话可用项目里的 tools/gif_to_frames.py 一键从GIF生成。
"""


def run(cmd, **kw):
    print(">>", " ".join(cmd), flush=True)
    r = subprocess.run(cmd, **kw)
    if r.returncode != 0:
        sys.exit(f"步骤失败: {' '.join(cmd)}")


def write(path, text, encoding="utf-8-sig", newline="\r\n"):
    with open(path, "w", encoding=encoding, newline="") as f:
        f.write(text.replace("\n", newline))


def freeze_esptool():
    """独立esptool.exe: 有缓存用缓存, 没有则PyInstaller现场冻结"""
    os.makedirs(CACHE, exist_ok=True)
    exe = os.path.join(CACHE, "esptool.exe")
    if os.path.isfile(exe):
        return exe
    print(">> 首次运行: 冻结独立版 esptool.exe (之后有缓存)")
    tmp = os.path.join(WORK.name, "esptool_freeze")
    os.makedirs(tmp)
    with open(os.path.join(tmp, "esptool_entry.py"), "w") as f:
        f.write("import sys\nfrom esptool.__init__ import _main\n"
                "if __name__ == '__main__':\n    sys.exit(_main())\n")
    run([sys.executable, "-m", "PyInstaller", "--onefile", "--console",
         "--name", "esptool", "--distpath", CACHE, "--workpath",
         os.path.join(tmp, "w"), "--specpath", tmp,
         os.path.join(tmp, "esptool_entry.py")])
    return exe


def main():
    check_credits()
    # 1) 编译固件
    run(["arduino-cli", "compile", "--jobs", "6", "--warnings", "all", "--fqbn", FQBN, "--build-path", BUILD,
         os.path.join(ROOT, "firmware", "belt_driver_m5_unitnfc")])
    boot = os.path.join(BUILD, "belt_driver_m5_unitnfc.ino.bootloader.bin")
    part = os.path.join(BUILD, "belt_driver_m5_unitnfc.ino.partitions.bin")
    ba0 = os.path.join(BUILD, "boot_app0.bin")
    app = os.path.join(BUILD, "belt_driver_m5_unitnfc.ino.bin")

    # 2) 合并成单一bin(0x0, esptool会重算镜像头)
    os.makedirs(STAGE)
    merged = os.path.join(STAGE, f"belt_{VER}.bin")
    run([sys.executable, "-m", "esptool", "--chip", "esp32s3", "merge-bin",
         "-o", merged, "--flash-mode", "dio", "--flash-freq", "80m",
         "--flash-size", "16MB", "0x0", boot, "0x8000", part,
         "0xe000", ba0, "0x10000", app])

    check_credits(binary=app)
    check_credits(binary=merged)
    # 3) 从当前源码构建工坊，自测通过再放入全新目录。
    if os.path.exists(OUT) or os.path.exists(OUT + ".zip"):
        sys.exit(f"已有同版本交付包，请先另存：{OUT}")
    studio = freeze_studio(Path(WORK.name)/"studio", Path(ROOT)/"sd-card")
    os.makedirs(OUT)
    attach(Path(OUT), studio)
    shutil.copy2(merged, OUT)
    shutil.copy2(Path(ROOT, "docs", "联合研发封面.png"), OUT)
    shutil.copy2(freeze_esptool(), OUT)
    digest = hashlib.sha256(Path(merged).read_bytes()).hexdigest()
    write(os.path.join(OUT, "一键烧录.bat"), BAT.format(ver=VER), "ascii")
    write(os.path.join(OUT, "flash.ps1"), PS1.replace("FWVER", VER).replace("FWSHA256", digest))
    write(os.path.join(OUT, "使用说明.txt"), README)

    # 4) sd-card 测试素材(不含游戏素材)
    sd = os.path.join(OUT, "sd-card")
    os.makedirs(sd)
    notes = Path(ROOT, "docs", VER + ".md")
    if notes.exists():
        shutil.copy2(notes, OUT)
    from make_placeholder_wavs import generate_examples
    generate_examples(sd)
    write(os.path.join(sd, "belt.cfg"), open(os.path.join(os.path.dirname(
        os.path.abspath(__file__)), "tester_belt.cfg"), encoding="utf-8").read(), "utf-8")
    write(os.path.join(sd, "素材准备.txt"), SDREADME)

    # 5) 打zip
    zbase = OUT
    shutil.make_archive(zbase, "zip", OUT)
    print(f"\n== 完成: {OUT}")
    print(f"== zip:   {zbase}.zip")


if __name__ == "__main__":
    main()
