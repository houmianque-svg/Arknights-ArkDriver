"""青岛雀食二次元主题餐厅 × 苏牧之丶 · 联合研发

Build a clean workshop source archive. Generate demo sounds in an empty
directory, never from the developer's TF card, backups or downloads.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED
import hashlib
import re

from check_credits import check_credits
from make_placeholder_wavs import generate_examples
from make_studio_package import GUIDES, VERSION as STUDIO_VERSION, publish_file

ROOT = Path(__file__).resolve().parents[1]
FIRMWARE = "firmware/belt_driver_m5_unitnfc"
SKETCH = FIRMWARE + "/belt_driver_m5_unitnfc.ino"
CREDITS = "青岛雀食二次元主题餐厅 × 苏牧之丶 · 联合研发"
FILES = (
    "AUTHORS.md", "LICENSE", "requirements.txt", "docs/v3.9.2.md",
    "tools/check_credits.py", "tools/test_credits.py",
    "tools/tests/boot/Arduino.h", "tools/tests/boot/M5Unified.h", "tools/tests/test_belt_startup.cpp",
    FIRMWARE + "/belt_startup.cpp", FIRMWARE + "/belt_startup.h", FIRMWARE + "/credit_strip.h",
    *("docs/" + name for name in GUIDES),
    "tools/belt_studio.py", "tools/studio_music.py", "tools/stage_bgm.py",
    "tools/make_studio_package.py", "tools/test_stage_bgm.py", "tools/test_belt_studio.py",
    "docs/parts.md", "docs/custom-board.md", "docs/usb-ac-flat.png",
    "docs/开源玩家指南.md", "docs/示例行为.json",
    "docs/联合研发.jpg", "docs/联合研发封面.png",
    SKETCH, FIRMWARE + "/boot_credit.h", FIRMWARE + "/belt_gesture.h",
    FIRMWARE + "/belt_video.h", FIRMWARE + "/belt_music.h",
    "tools/asset_studio.py", "tools/op_configurator.py", "tools/belt_config.py",
    "tools/belt_usb.py", "tools/gif_to_frames.py", "tools/credit_cover.py",
    "tools/build_credit_card.py", "tools/belt_hud.py", "tools/tester_belt.cfg",
    "tools/make_placeholder_wavs.py", "tools/make_tester_package.py",
    "tools/make_source_package.py", "tools/test_belt_usb.py", "tools/test_pc_tools.py",
    "tools/tests/test_belt_runtime.cpp", "tools/tests/esp_timer.h",
)


def main():
    check_credits()
    version = re.search(r"固件 (v\d+\.\d+\.\d+)", (ROOT / SKETCH).read_text("utf8")).group(1)
    out = ROOT / "release"
    out.mkdir(exist_ok=True)
    dest = out / f"通行证腰带_{version}_工坊{STUDIO_VERSION}_开源源码.zip"
    front = ROOT / "docs/源码包首页.md"
    if not front.is_file():
        front = ROOT / "README.md"
    sources = {file: (ROOT / file).read_bytes() for file in (*FILES, f"docs/{version}.md")}
    sources["README.md"] = front.read_bytes()
    for name in ("README.md", "AUTHORS.md", SKETCH, "tools/belt_studio.py", "tools/asset_studio.py",
                 "tools/op_configurator.py", "tools/make_tester_package.py", f"docs/{version}.md"):
        if CREDITS.encode() not in sources[name]:
            raise ValueError(f"{name} 缺少联合研发署名")
    sources[".gitignore"] = b"__pycache__/\n.venv/\ntools/_cache/\nrelease/\n*.exe\n*.bin\n*.log\n**/uidmap.*\n**/beltusb.*\n**/_src/\n"
    with TemporaryDirectory(prefix="belt_src_", dir=out) as tmp:
        demo = Path(tmp) / "sd-card"
        generate_examples(str(demo))
        for wav in demo.rglob("*.wav"):
            sources[wav.relative_to(tmp).as_posix()] = wav.read_bytes()
        sources["sd-card/belt.cfg"] = sources["tools/tester_belt.cfg"]
        manifest = "".join(f"{hashlib.sha256(sources[k]).hexdigest()}  {k}\n" for k in sorted(sources))
        sources["SHA256SUMS.txt"] = manifest.encode("utf8")
        stage = Path(tmp) / dest.name
        with ZipFile(stage, "w", ZIP_DEFLATED, compresslevel=8) as archive:
            for name, data in sorted(sources.items()):
                archive.writestr(name, data)
        with ZipFile(stage) as archive:
            if archive.testzip() or set(archive.namelist()) != set(sources):
                raise OSError("源码压缩包未通过校验")
        dest = publish_file(stage, dest)
    print(dest, len(sources), "files")


if __name__ == "__main__":
    main()
