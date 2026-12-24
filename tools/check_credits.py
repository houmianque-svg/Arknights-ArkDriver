"""官方发布检查。核对源码、内置资源和待烧录的应用镜像，不连接设备。"""
import argparse
import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CREDIT = "青岛雀食二次元主题餐厅 × 苏牧之丶 · 联合研发"
FIRMWARE = Path("firmware/belt_driver_m5_unitnfc")
LOGO_HASH = "d1cc056aed4ca31857d929bd9ab9beae6e6773f3ff9027783671cee5d23244ac"
STRIP_HASH = "04fe0bc60fadbb878b2e049cb1e2b287dfb160f757de358bbba3c8eb3c4c63bd"


def check_attribution(root=ROOT):
    for name in ("AUTHORS.md", "LICENSE", "tools/belt_studio.py", "tools/tester_belt.cfg",
                 "tools/make_tester_package.py", FIRMWARE / "belt_driver_m5_unitnfc.ino",
                 FIRMWARE / "belt_startup.cpp"):
        if CREDIT not in (root / name).read_text("utf-8-sig"):
            raise ValueError(f"{name} 缺少原项目完整联合研发署名")


def read_art(folder, name, expected):
    raw = (folder / name).read_text("utf-8-sig")
    data = bytes.fromhex("".join(re.findall(r"0x([0-9a-fA-F]{2})\b", raw)))
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"{name} 联合研发图形与原版不符")
    return data


def check_credits(root=ROOT, binary=None):
    check_attribution(root)
    fw = root / FIRMWARE
    jpg = read_art(fw, "boot_credit.h", LOGO_HASH)
    strip = read_art(fw, "credit_strip.h", STRIP_HASH)
    if (root / "docs/联合研发.jpg").read_bytes() != jpg:
        raise ValueError("文档与固件中的开机署名图不一致")
    if binary is not None:
        data = Path(binary).read_bytes()
        for label, item in (("开机署名图", jpg), ("备用署名字形", strip), ("研发者名称", CREDIT.encode())):
            if item not in data:
                raise ValueError(f"{binary} 缺少{label}，停止发布")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", help="可选，应用或合并后的 .bin")
    args = parser.parse_args()
    check_credits(binary=args.binary)
    print("PASS", CREDIT)
