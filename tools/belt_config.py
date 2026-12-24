"""配置器、素材工坊和 USB 客户端共用的 TF 卡角色表与文件写入。"""
import os
import tempfile
from contextlib import contextmanager


MAX_ROLES = 16
SETTINGS = {"VOLUME", "LED", "LED_PIN", "LED_COUNT", "LED_BRIGHT", "COOLDOWN", "CAMERA_IDLE"}


def parse_belt_cfg(sdroot):
    """返回 (大写代号, 相对目录, 颜色) 列表，保留配置顺序。"""
    path = os.path.join(sdroot, "belt.cfg")
    if not os.path.isfile(path):
        return []
    roles = []
    with open(path, encoding="utf-8-sig") as f:
        for raw in f:
            key, _, val = raw.partition("#")[0].partition("=")
            key = key.strip().upper()
            folder, comma, tail = val.strip().partition(",")
            folder = folder.strip()
            if not key or key in SETTINGS or not comma or not folder.startswith("/"):
                continue
            color = tail.partition(",")[0].strip()
            if color.lower().startswith("0x"):
                color = color[2:]
            roles.append((key, folder[1:], color))
    return roles


def role_directory(sdroot, role):
    """只允许读写固件真正使用的、位于当前 TF 根目录内的角色文件夹。"""
    matches = [(i, d) for i, (name, d, _) in enumerate(parse_belt_cfg(sdroot))
               if name == role.upper()]
    if len(matches) != 1:
        raise ValueError(f"请检查 belt.cfg 中的 {role}，该角色不存在或代号重复")
    i, dirname = matches[0]
    if i >= MAX_ROLES:
        raise ValueError(f"固件最多读取前 {MAX_ROLES} 个角色")
    if len(role.encode("utf-8")) > 23 or len(dirname.encode("utf-8")) > 22:
        raise ValueError("角色名最多 23 字节，目录含开头的 / 最多 23 字节")
    if (":" in dirname or "\\" in dirname
            or any(p.strip() in {"", ".", ".."} for p in dirname.split("/"))):
        raise ValueError(f"角色目录无效，检查 belt.cfg 中的 {role}")
    folder = os.path.join(sdroot, dirname)
    root, dest = map(os.path.realpath, (sdroot, folder))
    if dest == root or os.path.commonpath([root, dest]) != root:
        raise ValueError("角色目录必须位于 TF 卡根目录内")
    return folder


@contextmanager
def staged_file(path):
    """在目标目录完整写入并关闭后再替换，写盘失败时保留原件。"""
    fd, temp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), suffix=".tmp")
    os.close(fd)
    try:
        yield temp
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.remove(temp)
