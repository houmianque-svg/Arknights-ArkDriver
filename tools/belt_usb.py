"""通行证腰带 USB 客户端，供素材工坊、干员配置器、命令行工具使用。"""
import os
import zlib
from pathlib import Path

import serial
import serial.tools.list_ports

from belt_config import role_directory


class BeltLinkError(RuntimeError):
    pass


def find_belt_port():
    ports = [p.device for p in serial.tools.list_ports.comports()
             if getattr(p, "vid", None) == 0x303A]
    if len(ports) > 1:
        raise BeltLinkError("检测到多个 Espressif 串口，请只连接目标腰带或明确指定串口")
    if not ports:
        raise BeltLinkError("找不到腰带串口，请检查 USB 数据线")
    return ports[0]


def _remote(sdroot, path):
    return "/" + Path(path).relative_to(sdroot).as_posix()


class BeltLink:
    """v3.8.3 以文件长度和 CRC32 判断更新，旧固件仅支持全量 PUT2。"""

    def __init__(self, log=None, port=None):
        self.log = log or (lambda s: None)
        self.ser = serial.Serial(port or find_belt_port(), 2000000, timeout=3, write_timeout=15)
        try:
            for attempt in range(3):
                try:
                    # 老固件 startsWith("PING") 返回 OK，仅 BELT3 表示支持校验。
                    reply = self.cmd("\nPING3")
                    if reply in ("BELT3", "OK"):
                        self.checked = reply == "BELT3"
                        break
                except BeltLinkError:
                    if attempt == 2:
                        raise
            else:
                raise BeltLinkError("无法确认腰带协议")
            self.ser.timeout = 30
            if not self.checked:
                self.log("旧固件仅支持全量覆盖，断线可能损坏原文件。建议升级到 v3.8.3 后再更新。")
        except Exception:
            self.ser.close()
            raise

    def _readline(self):
        for _ in range(60):
            raw = self.ser.readline()
            if not raw:
                raise BeltLinkError("设备超时，请检查连接；若上次传输中断，请等待约 30 秒后重试")
            line = raw.decode("utf-8", "replace").strip()
            if line and not line.startswith(("[", "READY ")):
                if line.startswith("ERR"):
                    raise BeltLinkError(f"设备报告 {line}，请检查 TF 卡空间和文件状态")
                return line
        raise BeltLinkError("只收到日志，没有协议应答")

    def cmd(self, command, expect=None):
        self.ser.reset_input_buffer()
        self.ser.write((command + "\n").encode("utf-8"))
        self.ser.flush()
        reply = self._readline()
        if expect is not None and reply != expect:
            raise BeltLinkError(f"{command.split()[0]} 应答异常 {reply!r}")
        return reply

    def remote_size(self, path):
        return int(self.cmd("SIZE " + path))

    def _same(self, remote, size, crc):
        reply = self.cmd("CRC " + remote)
        if reply == "-1":
            return False
        fields = reply.split()
        if len(fields) != 2:
            raise BeltLinkError(f"{remote} CRC 应答异常 {reply!r}")
        return (int(fields[0]), int(fields[1], 16)) == (size, crc)

    def put_file(self, local, remote, force=False):
        """用同一份数据计算校验码并分块传输。返回 False 表示远端内容相同。"""
        if len(remote.encode("utf-8")) > 192 or any(c in remote for c in "\r\n"):
            raise BeltLinkError(f"文件路径过长或含换行符 {remote}")
        data = Path(local).read_bytes()
        crc = zlib.crc32(data)
        if self.checked and not force and self._same(remote, len(data), crc):
            return False
        self.log(f"上传 {remote} ({len(data) // 1024} KB)")
        command = f"PUT3 {crc:08x}" if self.checked else "PUT2"
        self.cmd(f"{command} {remote} {len(data)}", expect="RDY")
        for offset in range(0, len(data), 128):
            chunk = data[offset:offset + 128]
            self.ser.write(chunk)
            self.ser.flush()
            if self._readline() != "CK":
                raise BeltLinkError(f"{remote} 第 {offset} 字节处传输出错")
        if self._readline() != "DONE":
            raise BeltLinkError(f"{remote} 传输未确认完成")
        # PUT3 的 DONE 仅在设备已回读并校验文件、完成改名后返回。
        if not self.checked and self.remote_size(remote) != len(data):
            raise BeltLinkError(f"{remote} 回读尺寸不符")
        return True

    def reboot(self):
        self.cmd("RST", expect="OK")


def push_file_list(sdroot, role):
    """仅推送角色工作文件，最后更新全局角色表。"""
    folder = role_directory(sdroot, role)
    if not os.path.isdir(folder):
        raise BeltLinkError(f"角色目录不存在 {folder}")
    files = []
    for base, dirs, names in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d.lower() != "_src" and not d.startswith("."))
        for name in sorted(names):
            if not name.startswith(".") and Path(name).suffix.lower() in (".wav", ".jpg", ".txt", ".json"):
                path = os.path.join(base, name)
                files.append((path, _remote(sdroot, path)))
    files.append((os.path.join(sdroot, "belt.cfg"), "/belt.cfg"))
    return files


def _warn_extra(link, base, files):
    # 固件数到首个缺号为止。探测第一个多余编号，保留来源不明的卡上素材。
    paths = {rel.lower() for _, rel in files}
    candidates = {base + "/op.json"}
    def first_missing(pattern, limit):
        for i in range(1, limit + 1):
            name = pattern.format(i)
            if name.lower() not in paths:
                candidates.add(name)
                break

    for pool in ("voice", "confirm", "finisher"):
        first_missing(base + "/" + pool + "{}.wav", 99)
    anim = base + "/anim/"
    slots = {"start", "idle", "interact", "attack", "die", "skill3_begin", "skill3_loop", "skill3_end"}
    slots.update(rel[len(anim):].split("/")[0] for _, rel in files if rel.startswith(anim))
    for slot in slots:
        first_missing(anim + slot + "/f{:03d}.jpg", 999)
    extra = [p for p in sorted(candidates) if p.lower() not in paths and link.remote_size(p) >= 0]
    if extra:
        link.log("提醒：卡上仍有本地缺少的旧文件，可能继续生效。为保护原件已保留，请用读卡器核对并移走多余文件。")
        for p in extra:
            link.log("  " + p)


def _push(files, log, reboot, port, base=None, progress=None):
    link = BeltLink(log=log, port=port)
    sent = 0
    try:
        for count, (path, remote) in enumerate(files, 1):
            sent += int(link.put_file(path, remote))
            if progress:
                progress(count, len(files))
        if base:
            _warn_extra(link, base, files)
        if reboot:
            link.reboot()
        return sent, len(files) - sent, 0
    finally:
        # 失败时设备可能仍在接收二进制数据，禁止把 RST 混入文件。
        link.ser.close()


def push_role_to_belt(sdroot, role, log=None, reboot=True, port=None):
    files = push_file_list(sdroot, role)
    base = _remote(sdroot, role_directory(sdroot, role))
    return _push(files, log, reboot, port, base)


def push_config_to_belt(sdroot, role, log=None, reboot=True, port=None):
    path = os.path.join(role_directory(sdroot, role), "op.json")
    if not os.path.isfile(path):
        raise BeltLinkError("请先保存当前干员的 op.json")
    return _push([(path, _remote(sdroot, path))], log, reboot, port)


def studio_files(sdroot, role, mode="audio", global_config=False):
    """工坊的三种同步范围。音频先于动作配置，角色表必须手动勾选。"""
    if mode not in ("all", "audio", "config"):
        raise ValueError("未知的同步范围")
    base = _remote(sdroot, role_directory(sdroot, role))
    result, config = [], []
    for path, remote in push_file_list(sdroot, role):
        if remote == "/belt.cfg":
            continue
        if not Path(path).resolve().is_relative_to(Path(sdroot).resolve()):
            raise ValueError(f"文件位于所选目录以外 {remote}")
        if remote == base + "/op.json":
            config.append((path, remote))
        elif mode == "all" or (mode == "audio" and (
                remote.lower().endswith(".wav") or remote.startswith(base + "/anim/bgmwait/"))):
            result.append((path, remote))
    result.extend(config)
    if not result:
        raise BeltLinkError("没有可同步的文件，请先保存当前角色")
    if global_config:
        result.append((os.path.join(sdroot, "belt.cfg"), "/belt.cfg"))
    return result


def push_studio(sdroot, role, mode="audio", global_config=False,
                log=None, port=None, progress=None):
    files = studio_files(sdroot, role, mode, global_config)
    base = _remote(sdroot, role_directory(sdroot, role)) if mode == "all" else None
    return _push(files, log, True, port, base, progress)
