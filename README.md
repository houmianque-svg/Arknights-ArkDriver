# 方舟驱动器 · ARK DRIVER

**明日方舟 NFC 通行证变身系统**

> 出示通行证，化身你的干员。

方舟驱动器兼容万代假面骑士 DX 腰带的带体。已有带体可复用，购买前请核对两端接口。

**[制作视频同款配件清单（含弯头线图）](docs/parts.md)** · [自制主板与重写固件指南](docs/custom-board.md)

**青岛雀食二次元主题餐厅 × 苏牧之丶 · 联合研发**

允许修改、分享和销售。请保留联合研发署名，不冒充原创。可在工坊按 F2 查看许可和复制署名。

![方舟驱动器，青岛雀食二次元主题餐厅与苏牧之丶联合研发](docs/联合研发封面.png)

把 NFC 贴纸贴在通行证背面。第一次刷卡选定角色，点屏认证，再刷一次变身。短按屏幕主体，松手时发动必杀。按满 2 秒后松手解除。

这个项目面向想自己做一条变身腰带的玩家。每张通行证可以对应一套声音、动画和触发动作。换角色或更新素材时，改 TF 卡上的文件就行。

[玩家指南](docs/开源玩家指南.md) · [v3.9.3 升级说明](docs/v3.9.3.md) · [项目许可](LICENSE) · [联合研发署名](AUTHORS.md)

## 下载 · 腰带工坊 1.0.2 和固件 v3.9.3

**工坊实操教程**　[下载视频 · 4 分 48 秒](https://github.com/houmianque-svg/Arknights-ArkDriver/releases/download/v3.9.3-r3/Belt-Studio-1.0.2-Tutorial.mp4) · [图文版 PDF](https://github.com/houmianque-svg/Arknights-ArkDriver/releases/download/v3.9.3-r3/Belt-Studio-1.0.2-Tutorial.pdf) · [中文字幕](https://github.com/houmianque-svg/Arknights-ArkDriver/releases/download/v3.9.3-r3/Belt-Studio-1.0.2-Tutorial.srt)

跟练请使用包内 `sd-card` 的副本，选择 AMIYA。按 F1 打开交互教程，可跳转到视频各章。影片演示到 USB 同步选项，练习副本无需传到实机。

| 时间 | 操作 | 时间 | 操作 |
| --- | --- | --- | --- |
| 00:00 | 下载、完整解压、写入练习原声 | 02:13 | 保存、补齐缺失配乐、选择同步范围 |
| 00:55 | 从第 8 秒切入变身配乐，试听混音 | 03:25 | 替换语音、导入动图、手动指定槽位 |
| 01:45 | 设置等待循环 | 04:13 | 检查必杀和解除、恢复原配乐 |

| 用途 | 下载 |
| --- | --- |
| 已有腰带，只换工坊或遇到启动报错 | [腰带工坊 1.0.2 文件夹版，含示例和教程](https://github.com/houmianque-svg/Arknights-ArkDriver/releases/download/v3.9.3-r3/Belt-Studio-1.0.2-Windows-folder.zip) |
| 第一次做腰带，需要烧录固件 | [完整烧录包，含工坊 1.0.2](https://github.com/houmianque-svg/Arknights-ArkDriver/releases/download/v3.9.3-r3/ArkDriver-3.9.3-Studio-1.0.2-Windows.zip) |
| 二次开发 | [配套源码](https://github.com/houmianque-svg/Arknights-ArkDriver/releases/download/v3.9.3-r3/ArkDriver-3.9.3-Studio-1.0.2-source.zip) · [下载校验值](https://github.com/houmianque-svg/Arknights-ArkDriver/releases/download/v3.9.3-r3/Studio-1.0.2-SHA256SUMS.txt) |

**解压后再启动。** 右键 ZIP，选择「全部解压」，解到一个新文件夹。打开解压后的文件夹，双击 `腰带工坊.exe`。请保留旁边的 `_internal` 运行库，移动时一起移动整个文件夹。

**旧版提示 `Failed to extract _tcl_data` 或 `decompression resulted in return code -1`？** 换用上面的 1.0.2 文件夹版。打开工坊后选择原来含 `belt.cfg` 的素材目录。保留自己的 `sd-card`，不要用示例覆盖。只换工坊无需重新烧录或绑卡。

第一次制作请下载一键烧录包。只改素材、配乐和行为时，用工坊即可。升级前请备份设备数据和 TF 卡。整包烧录会写入包含 NVS 的区域，已有绑卡记录请保留原卡并跳过示例复制。

## 从一张空白卡开始

1. 将 M5Stack Unit NFC 接到 CoreS3 或 CoreS3 SE 的 Port A。灯带可选，示例默认关闭。
2. 将 `sd-card` 内的文件和文件夹放到 FAT32 卡根目录。升级旧设备请先备份，保留原来的 `belt.cfg`、`uidmap.cfg` 和角色目录。
3. 烧录固件。启动时会看到双方的联合研发画面，随后进入待机。
4. 待机长按屏幕 2 秒，松手后点屏切换角色。靠近一张自用空白贴纸，看到 WRITE OK 或 BOUND (UID) 后移开，长按 2 秒退出。每次刷卡后先移开，再刷下一次。

示例有三套合成音效，便于检查整条操作流程。源码包没有游戏原声、角色动画或真实绑卡记录。打开腰带工坊即可编辑配乐、导入声音和动画，配置触发规则。按 F1 或打开[图文教程](docs/腰带工坊使用教程.html)，也可观看[视频教程](docs/腰带工坊使用教程.mp4)。

## 编译固件

开发板标识为 `esp32:esp32:m5stack_cores3`。本版编译使用 esp32 3.3.12、M5Unified 0.2.25、M5GFX 0.2.32、M5Utility 0.3.1、M5UnitUnified 0.6.0、M5Unit-NFC 0.1.2、M5HAL 0.1.4、Adafruit NeoPixel 1.15.5 和 ArduinoJson 7.4.3。

安装好开发板和库后，可在 Arduino IDE 中打开 `firmware/belt_driver_m5_unitnfc/belt_driver_m5_unitnfc.ino`，核对端口后上传。也可以用命令行编译。

```powershell
arduino-cli compile --fqbn esp32:esp32:m5stack_cores3 firmware/belt_driver_m5_unitnfc
```

全屏加速使用板卡软件包中提供的 esp_new_jpeg。板卡软件包不提供它时，固件会使用常规 JPEG 绘制。

`belt_startup.cpp` 在进入业务界面前展示署名至少 2 秒。主图和备用字形分别内置在 `boot_credit.h` 和 `credit_strip.h` 中，编译固件无需安装中文字体或复制图片到 TF 卡。

## 电脑工具与测试

本版用 Windows 和带 Tk 的 Python 3.12 验证。在项目根目录执行以下命令。

```powershell
python -m pip install -r requirements.txt
python -B tools/check_credits.py
python -B -m unittest discover -s tools -p "test_*.py"
python -B tools/belt_studio.py --selftest sd-card
python -B tools/belt_studio.py sd-card
```

要验证开机署名、手势和混音状态，可以用 C++17 编译器执行独立测试。

```powershell
c++ -std=c++17 -Itools/tests tools/tests/test_belt_runtime.cpp -o runtime_test.exe
.\runtime_test.exe
c++ -std=c++17 -Itools/tests/boot tools/tests/test_belt_startup.cpp -o startup_test.exe
.\startup_test.exe
```

工具可以直接选择 TF 卡，也可以使用电脑上的素材副本。USB 默认传输当前角色的声音和行为配置。新增角色时需要确认全局角色表，工具不传输本机的绑卡记录。

## 制作自己的发布包

- `python -B tools/make_studio_package.py` 单独生成 Windows 工坊、教程和三套合成示例。
- `python -B tools/make_tester_package.py` 编译固件并生成 Windows 烧录包，输出到 `release`。请先保存同版本的旧包。
- `python -B tools/make_source_package.py` 从源码清单和程序生成的示例音效制作源码包，不读取实机卡片或备份。
- 发布前可用 `python -B tools/check_credits.py 固件镜像.bin` 核对图形和文字。烧录包构建时自动核对应用和合并镜像。

## 联合研发

带屏腰带须保留清晰可读的开机署名。可以在之后注明自己的改进、外壳设计或销售品牌。第三方素材须另行确认授权。

> 青岛雀食二次元主题餐厅 × 苏牧之丶 · 联合研发

![设备开机画面](docs/联合研发.jpg)
