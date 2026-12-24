# -*- coding: utf-8 -*-
"""素材工坊 —— 傻瓜式干员素材制作辅助 (音频转换 + GIF动画管线 + 角色脚手架)
不写代码不用Audacity: 选文件点按钮, 输出直接就是TF卡要的格式。
  音频: wav/mp3/flac/ogg -> 自动转 16bit单声道22050Hz 规范命名写入角色文件夹
  动画: PRTS导出的GIF -> 按文件名自动映射槽位 -> 抠背景+统一构图 -> 帧序列+box.txt
运行: python asset_studio.py [TF卡或sd-card目录]     (--selftest 目录 = 无头自测)
打包: PyInstaller --onefile --windowed --hidden-import _cffi_backend --name asset_studio asset_studio.py
"""
import json
import os
import queue
import re
import shutil
import sys
import tempfile
import threading
import wave
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, colorchooser

import numpy as np
import miniaudio
from PIL import Image, ImageTk

import gif_to_frames as g2f
from belt_config import MAX_ROLES, SETTINGS, parse_belt_cfg, role_directory, staged_file

SR = 22050                                   # 腰带音频规格: 16bit 单声道 22050Hz
AUDIO_EXTS = [".wav", ".mp3", ".flac", ".ogg"]
FIXED_SLOTS = ["standby", "transform", "release", "attackA", "attackB", "attackC"]
LOOP_SLOTS = ["home", "idle", "ready", "awake"]
POOLS = ["confirm", "finisher", "voice"]
ANIM_SLOTS = ["start", "idle", "interact", "attack", "ready", "henshin", "awake", "die",
              "skill3_begin", "skill3_loop", "skill3_end"]
AUDIO_HINT = {"standby": "刷卡选定", "transform": "变身", "release": "解除",
              "home": "空闲循环（可选）", "idle": "刷卡后循环", "ready": "确认后循环", "awake": "变身后循环",
              "attackA": "A键攻击", "attackB": "B键攻击", "attackC": "C键攻击",
              "confirm": "确认(随机池)", "finisher": "必杀(随机池)", "voice": "变身后刷卡(随机池)"}
ANIM_HINT = {"start": "登场", "idle": "待机循环", "interact": "刷交谈", "attack": "确认",
             "ready": "等待变身", "henshin": "变身启动", "awake": "变身待机",
             "die": "解除倒下", "skill3_begin": "必杀起手", "skill3_loop": "必杀循环",
             "skill3_end": "必杀收尾"}

# ---------------- 模型层(不建窗口即可用, selftest直接调) ----------------

def audio_files(role_dir):
    """角色文件夹里的全部音频 {文件名(不带.ext): 完整路径}"""
    out = {}
    if os.path.isdir(role_dir):
        for n in sorted(os.listdir(role_dir)):
            if n.lower().endswith(".wav"):
                out[n[:-4]] = os.path.join(role_dir, n)
    return out


def pool_members(afiles, pool):
    """池内连续编号成员列表 [(N, 名, 路径)]"""
    members = []
    for n, p in sorted(afiles.items()):
        m = re.fullmatch(re.escape(pool) + r"(\d+)", n)
        if m:
            members.append((int(m.group(1)), n, p))
    return sorted(members)


def next_pool_index(afiles, pool):
    """下一个连续编号(与固件countFiles口径一致: 从1数到第一个缺号)"""
    have = {n for _, n, _ in pool_members(afiles, pool)}
    i = 1
    while f"{pool}{i}" in have:
        i += 1
    return i


def convert_audio(src_path, dst_path):
    """任意格式 -> 16bit单声道22050Hz wav(峰值归一), 返回时长秒"""
    try:
        # 让 Python 打开 Unicode 路径，避免冻结版 C 库按系统代码页解析中文文件名。
        with open(src_path, "rb") as src:
            d = miniaudio.decode(src.read(), output_format=miniaudio.SampleFormat.SIGNED16,
                                 nchannels=1, sample_rate=SR)
    except Exception as e:
        raise RuntimeError(f"解码失败: {os.path.basename(src_path)} ({e})\n"
                           "支持 wav/mp3/flac/ogg; m4a/aac 请先转成其中一种")
    samples = np.array(d.samples, dtype=np.int32)
    peak = int(np.abs(samples).max()) if len(samples) else 0
    if peak > 0:                                       # 峰值归一到约-2.7dB, 静音不动
        samples = np.clip(samples.astype(np.float64) * (24000.0 / peak),
                          -32767, 32767).astype(np.int16)
    else:
        samples = samples.astype(np.int16)
    with staged_file(dst_path) as temp:
        with wave.open(temp, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
            w.writeframes(samples.tobytes())
    return len(samples) / SR


def add_to_pool(role_dir, pool, src_paths):
    """批量加入随机池, 自动排下一个连续编号; 返回 [(目标名, 时长秒)]"""
    if len(pool_members(audio_files(role_dir), pool)) + len(src_paths) > 99:
        raise ValueError("内置音效池最多 99 条")
    out = []
    for src in src_paths:
        idx = next_pool_index(audio_files(role_dir), pool)
        dst = os.path.join(role_dir, f"{pool}{idx}.wav")
        secs = convert_audio(src, dst)
        out.append((f"{pool}{idx}", secs))
    return out


def remove_and_renumber(role_dir, pool, kill_names):
    """从池中移除并把剩余成员重新连续编号(保持固件countFiles口径)"""
    afiles = audio_files(role_dir)
    members = [(n, p) for _, n, p in pool_members(afiles, pool) if n not in kill_names]
    for n in kill_names:
        if os.path.isfile(os.path.join(role_dir, n + ".wav")):
            os.remove(os.path.join(role_dir, n + ".wav"))
    for i, (_, p) in enumerate(members, 1):            # 先搬临时名防覆盖
        tmp = os.path.join(role_dir, f"__rn{i}.tmp")
        shutil.move(p, tmp)
    for i, (_, tmpname) in enumerate(members, 1):
        dst = os.path.join(role_dir, f"{pool}{i}.wav")
        shutil.move(os.path.join(role_dir, f"__rn{i}.tmp"), dst)


def new_role(sdroot, name, color_hex):
    """建角色文件夹 + belt.cfg 追加角色行; 返回(文件夹, 是否新增行)"""
    if not re.fullmatch(r"[A-Za-z0-9_]{1,16}", name):
        raise ValueError("角色名限1~16位字母/数字/下划线(屏幕字体不支持中文)")
    name = name.upper()
    if name in SETTINGS or re.fullmatch(r"CON|NUL|AUX|PRN|(?:LPT|COM)[1-9]", name):
        raise ValueError("该代号是配置项或系统保留名，请换一个")
    if not re.fullmatch(r"[0-9A-Fa-f]{6}", color_hex):
        raise ValueError("颜色应为 6 位十六进制数字")
    cfg = os.path.join(sdroot, "belt.cfg")
    if not os.path.isfile(cfg):
        raise ValueError("没找到 belt.cfg(先选TF卡或sd-card目录)")
    roles = parse_belt_cfg(sdroot)
    added = not any(n == name for n, _, _ in roles)
    if added:
        if len(roles) >= MAX_ROLES:
            raise ValueError(f"固件最多支持 {MAX_ROLES} 个角色")
        if any(d.lower() == name.lower() for _, d, _ in roles):
            raise ValueError("同名目录已分配给其他角色，请换一个代号")
        role_dir = os.path.join(sdroot, name.lower())
    else:
        role_dir = role_directory(sdroot, name)
    os.makedirs(os.path.join(role_dir, "_src"), exist_ok=True)
    if added:
        with open(cfg, "rb") as fh:
            content = fh.read()
        with staged_file(cfg) as temp:
            with open(temp, "wb") as fh:
                fh.write(content)
                if content and not content.endswith(b"\n"):
                    fh.write(b"\n")
                fh.write(f"{name}=/{name.lower()},0x{color_hex}\n".encode("ascii"))
    return role_dir, added


def load_map_overrides(role_dir):
    """_src/map.txt: 每行 文件名=槽位 (非PRTS命名时手动指定, 自动映射失败必填)"""
    mp = {}
    p = os.path.join(role_dir, "_src", "map.txt")
    if os.path.isfile(p):
        for line in open(p, encoding="utf-8", errors="replace"):
            line = line.strip()
            if "=" in line:
                k, v = line.split("=", 1)
                if v.strip() in ANIM_SLOTS:
                    mp[k.strip()] = v.strip()
    return mp


def save_map_overrides(role_dir, mp):
    with open(os.path.join(role_dir, "_src", "map.txt"), "w", encoding="utf-8", newline="\n") as f:
        for k, v in sorted(mp.items()):
            f.write(f"{k}={v}\n")


def role_gifs(role_dir):
    d = os.path.join(role_dir, "_src")
    if not os.path.isdir(d):
        return []
    return sorted(f for f in os.listdir(d)
                  if os.path.splitext(f)[1].lower() in (".gif", ".webp", ".apng"))


def process_gifs_for_role(role_dir, extra_map=None, log=None):
    """按 _src 里的全部动图重渲该角色动画(两遍式统一构图); 返回摘要列表。
    逐文件诊断: 源帧数/时长 -> 输出帧数, 单帧源图(静图导出)给出明确警告"""
    log = log or (lambda s: None)
    mp = dict(load_map_overrides(role_dir))
    mp.update(extra_map or {})
    jobs, skipped = [], []
    for gf in role_gifs(role_dir):
        slot = mp.get(gf) or g2f.map_name(gf)
        if slot not in ANIM_SLOTS:
            skipped.append(gf)
            log(f"跳过 {gf}: 识别不出动画名(需含Start/Idle/Attack/Die/Interact/Skill_3, "
                "或在列表里手动指定)")
            continue
        path = os.path.join(role_dir, "_src", gf)
        try:
            from PIL import ImageSequence
            src_n = sum(1 for _ in ImageSequence.Iterator(Image.open(path)))
        except Exception:
            src_n = -1
        log(f"处理 {gf} -> {slot} (源{src_n}帧, 抠背景+重采样)...")
        frames, _ = g2f.extract(path)
        if not frames:
            log(f"跳过 {gf}: 解析不出帧")
            continue
        if src_n <= 2:
            log(f"警告 {gf}: 源文件只有{src_n}帧(是静图不是动图!) 转出来的动画不会动。"
                "请用 PRTS干员页→模型→Spine播放器 的多帧GIF导出方式重新导出")
        elif len(frames) <= 2:
            log(f"警告 {gf}: 帧时长元数据异常, 已按30fps下限处理(输出{len(frames)}帧)")
        rendered = [g2f.remove_bg(img) for img in frames]
        jobs.append((slot, rendered))
    if not jobs:
        raise RuntimeError("没有可处理的GIF(检查文件名或手动指定槽位)")
    log("统一构图(全动画共用同一缩放, 保证角色大小一致)...")
    return g2f.process_role(jobs, os.path.join(role_dir, "anim"))


def anim_dirs(role_dir):
    """{槽位: 帧数}"""
    out = {}
    ad = os.path.join(role_dir, "anim")
    if os.path.isdir(ad):
        for d in sorted(os.listdir(ad)):
            dp = os.path.join(ad, d)
            if os.path.isdir(dp):
                out[d] = len([f for f in os.listdir(dp) if f.lower().endswith(".jpg")])
    return out


def role_report(role_dir):
    """完整性体检 -> 文本行"""
    lines = []
    af = audio_files(role_dir)
    for s in FIXED_SLOTS:
        lines.append(("OK " if s in af else "缺 ") + f"{s}.wav  ({AUDIO_HINT[s]})")
    if any(s in af for s in LOOP_SLOTS):
        for s in LOOP_SLOTS:
            lines.append(("OK " if s in af else "选 " if s == "home" else "缺 ") + f"{s}.wav  ({AUDIO_HINT[s]})")
        lines.append("可在腰带工坊的「阶段配乐」中设置循环音乐。")
    for p in POOLS:
        mem = pool_members(af, p)
        lines.append(("OK " if mem else "缺 ") + f"{p}池×{len(mem)}  ({AUDIO_HINT[p]})")
    ad = anim_dirs(role_dir)
    for s in ANIM_SLOTS:
        lines.append(("OK " if ad.get(s) else "无 ") + f"anim/{s}×{ad.get(s, 0)}帧  ({ANIM_HINT[s]})")
    tips = []
    if "standby" not in af:
        tips.append("没有 standby.wav: 刷卡选定将无声")
    if not pool_members(af, "finisher"):
        tips.append("没有必杀音: 点屏必杀将无声")
    if "transform" not in af:
        tips.append("没有 transform.wav: 变身将无声")
    for t in tips:
        lines.append("提示: " + t)
    return "\n".join(lines)

# ---------------- USB直传与配置器共用同一协议 ----------------
from belt_usb import push_file_list, push_role_to_belt

# ---------------- 图形界面 ----------------


class App:
    def __init__(self, root, sdroot):
        self.root = root
        root.title("明日方舟腰带 · 素材工坊  |  青岛雀食二次元主题餐厅 × 苏牧之丶 · 联合研发")
        root.geometry("1020x720")
        self.sdroot = sdroot
        self.role = None                    # 当前角色名
        self._busy = False
        self._preview_ref = None
        self._build()
        self.dir_var.trace_add("write", lambda *_: self._clear_role())
        root.protocol("WM_DELETE_WINDOW", self.close)
        if sdroot and os.path.isdir(sdroot):
            self.refresh_roles()

    def close(self):
        if self._busy:
            self.status.set("请等当前处理或 USB 传输完成后再关闭")
            return
        self.root.destroy()

    # ---- 布局 ----
    def _build(self):
        top = ttk.Frame(self.root, padding=6)
        top.pack(fill="x")
        ttk.Label(top, text="TF卡/sd-card目录:").pack(side="left")
        self.dir_var = tk.StringVar(value=self.sdroot or "")
        folder = ttk.Entry(top, textvariable=self.dir_var, width=36)
        folder.pack(side="left", padx=4)
        folder.bind("<Return>", lambda _: self.refresh_roles())
        ttk.Button(top, text="浏览", command=self.browse).pack(side="left")
        ttk.Label(top, text="角色:").pack(side="left", padx=(10, 0))
        self.role_var = tk.StringVar()
        self.role_box = ttk.Combobox(top, textvariable=self.role_var, width=14, state="readonly")
        self.role_box.pack(side="left")
        self.role_box.bind("<<ComboboxSelected>>", lambda e: self.load_role())
        ttk.Button(top, text="新建角色", command=self.make_role).pack(side="left", padx=4)
        ttk.Button(top, text="打开角色文件夹", command=self.open_role_dir).pack(side="left")
        ttk.Button(top, text="USB刷入腰带", command=self.usb_push).pack(side="left", padx=4)
        self.role_info = tk.StringVar(value="(先选TF卡/sd-card目录)")
        ttk.Label(top, textvariable=self.role_info, foreground="#666").pack(side="left", padx=8)

        nb = ttk.Notebook(self.root)
        nb.pack(fill="both", expand=True, padx=6, pady=3)
        self.tab_aud = ttk.Frame(nb, padding=8)
        self.tab_anim = ttk.Frame(nb, padding=8)
        self.tab_chk = ttk.Frame(nb, padding=8)
        nb.add(self.tab_aud, text=" 音频 ")
        nb.add(self.tab_anim, text=" 动画 ")
        nb.add(self.tab_chk, text=" 体检 ")
        self._build_audio()
        self._build_anim()
        self._build_check()

        self.status = tk.StringVar(value="把TF卡插读卡器选盘符目录, 或直接用电脑里的sd-card副本")
        ttk.Label(self.root, textvariable=self.status, foreground="#0a7",
                  padding=(8, 2)).pack(fill="x")

    def _build_audio(self):
        f = self.tab_aud
        left = ttk.Labelframe(f, text="该角色现有音频", padding=4)
        left.pack(side="left", fill="y", padx=(0, 8))
        box = ttk.Frame(left)
        box.pack(fill="both", expand=True)
        self.aud_list = tk.Listbox(box, width=31, height=8)
        scroll = ttk.Scrollbar(box, command=self.aud_list.yview)
        scroll.pack(side="right", fill="y")
        self.aud_list.configure(yscrollcommand=scroll.set)
        self.aud_list.pack(fill="both", expand=True)
        ar = ttk.Frame(left); ar.pack(fill="x", pady=3)
        ttk.Button(ar, text="试听", width=6, command=self.aud_play).pack(side="left")
        ttk.Button(ar, text="删除", width=6, command=self.aud_del).pack(side="left", padx=3)
        ttk.Button(ar, text="替换选中", command=self.aud_replace).pack(side="left")

        right = ttk.Frame(f)
        right.pack(side="left", fill="both", expand=True)
        box1 = ttk.Labelframe(right, text="固定槽位(替换)", padding=6)
        box1.pack(fill="x")
        self.fix_var = tk.StringVar(value=FIXED_SLOTS[0])
        cb = ttk.Combobox(box1, textvariable=self.fix_var, width=23, state="readonly",
                          values=[f"{s}  ({AUDIO_HINT[s]})" for s in FIXED_SLOTS + LOOP_SLOTS])
        cb.pack(side="left"); self.fix_combo = cb
        ttk.Button(box1, text="选择音频文件写入", command=self.aud_write_fixed).pack(side="left", padx=6)
        box2 = ttk.Labelframe(right, text="随机池(自动连续编号)", padding=6)
        box2.pack(fill="x", pady=6)
        self.pool_var = tk.StringVar(value=POOLS[0])
        ttk.Combobox(box2, textvariable=self.pool_var, width=23, state="readonly",
                     values=[f"{p}  ({AUDIO_HINT[p]})" for p in POOLS]).pack(side="left")
        ttk.Button(box2, text="添加文件到池(可多选)", command=self.aud_pool_add).pack(side="left", padx=6)
        ttk.Button(box2, text="移除选中并重排编号", command=self.aud_pool_remove).pack(side="left")
        ttk.Label(right, foreground="#666", justify="left", wraplength=520, text=(
            "支持 wav/mp3/flac/ogg(m4a不支持)。任意采样率/声道自动转成腰带规格:\n"
            "16bit 单声道 22050Hz, 自动峰值归一。文件名不用管, 选槽位即可。\n"
            "confirm/finisher/voice 是随机池, 添加几条就随机几条, 编号自动连续。")).pack(anchor="w", pady=8)

    def _build_anim(self):
        f = self.tab_anim
        ttk.Label(f, foreground="#666", justify="left", wraplength=900, text=(
            "支持 GIF、WebP 和 APNG。可自动识别 Start、Idle、Interact、Attack、Die、Skill_3 等动画，或手动指定槽位。")).pack(anchor="w")
        row = ttk.Frame(f); row.pack(fill="x", pady=4)
        ttk.Button(row, text="添加GIF到角色(可多选)", command=self.anim_add).pack(side="left")
        ttk.Button(row, text="重新处理全部动画", command=self.anim_process).pack(side="left", padx=6)
        ttk.Button(row, text="从角色移除选中GIF", command=self.anim_remove).pack(side="left")
        self.anim_busy = tk.StringVar(value="")
        ttk.Label(f, textvariable=self.anim_busy, foreground="#c60").pack(anchor="w")
        mid = ttk.Frame(f); mid.pack(fill="both", expand=True)
        lf = ttk.Labelframe(mid, text="角色源GIF(_src, 决定槽位)", padding=4)
        lf.pack(side="left", fill="y", padx=(0, 8))
        self.gif_list = tk.Listbox(lf, width=42, height=5)
        self.gif_list.pack(fill="both", expand=True)
        orow = ttk.Frame(lf); orow.pack(fill="x", pady=3)
        self.slot_var = tk.StringVar(value="(自动识别)")
        ttk.Combobox(orow, textvariable=self.slot_var, width=16, state="readonly",
                     values=["(自动识别)"] + ANIM_SLOTS).pack(side="left")
        ttk.Button(orow, text="指定选中GIF槽位", command=self.anim_set_slot).pack(side="left", padx=4)
        lf2 = ttk.Labelframe(mid, text="已生成的动画  ·  选择一组预览首帧", padding=4)
        lf2.pack(side="left", fill="both", expand=True)
        self.anim_list = tk.Listbox(lf2, width=26, height=5)
        self.anim_list.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(lf2, command=self.anim_list.yview)
        scroll.pack(side="left", fill="y")
        self.anim_list.configure(yscrollcommand=scroll.set)
        self.anim_list.bind("<<ListboxSelect>>", lambda e: self.anim_preview())
        self.preview = tk.Label(lf2, bg="#202338", width=24, height=7)
        self.preview.pack(side="left", padx=8, pady=4)
        self.anim_log = tk.Text(f, height=4, font=("Consolas", 9), state="disabled")
        self.anim_log.pack(side="bottom", fill="x", before=mid, pady=4)

    def _build_check(self):
        holder = ttk.Frame(self.tab_chk)
        holder.pack(fill="both", expand=True)
        self.chk_text = tk.Text(holder, font=("Consolas", 10), state="disabled")
        scroll = ttk.Scrollbar(holder, command=self.chk_text.yview)
        scroll.pack(side="right", fill="y")
        self.chk_text.configure(yscrollcommand=scroll.set)
        self.chk_text.pack(fill="both", expand=True)
        ttk.Button(self.tab_chk, text="刷新体检", command=self.refresh_check).pack(pady=4)

    # ---- 目录/角色 ----
    def _clear_role(self):
        self.role = None
        self.role_var.set("")
        self.role_box["values"] = []
        self.role_info.set("选择目录后按回车刷新")
        for box in (self.aud_list, self.anim_list, self.gif_list):
            box.delete(0, "end")
        self.preview.config(image="")
        self.refresh_check()

    def browse(self):
        d = filedialog.askdirectory(initialdir=self.dir_var.get() or ".")
        if d:
            self.dir_var.set(d)
            self.refresh_roles()

    def refresh_roles(self):
        root = self.dir_var.get()
        try:
            roles = parse_belt_cfg(root) if os.path.isdir(root) else []
        except (OSError, ValueError) as e:
            self._clear_role()
            self.status.set(f"读取角色表失败，{e}")
            return
        self.role_box["values"] = [n for n, _, _ in roles]
        if not roles:
            self._clear_role()
            self.role_info.set("没找到 belt.cfg 或角色表为空")
            return
        if self.role_var.get() not in [n for n, _, _ in roles]:
            self.role_box.current(0)
        self.load_role()

    def load_role(self):
        name = self.role_var.get()
        if not name:
            return
        try:
            rdir = role_directory(self.dir_var.get(), name)
        except (OSError, ValueError) as e:
            self.role = None
            self.status.set(str(e))
            self.role_info.set("未载入角色")
            return
        self.role = name
        self._loaded_dir = rdir
        n_aud = len(audio_files(rdir))
        n_gif = len(role_gifs(rdir))
        n_anim = len(anim_dirs(rdir))
        self.role_info.set(f"/{os.path.relpath(rdir, self.dir_var.get())}  音频×{n_aud}  源GIF×{n_gif}  动画×{n_anim}")
        self.refresh_audio_list()
        self.refresh_gif_list()
        self.refresh_anim_list()
        self.refresh_check()

    def _role_dir(self, silent=False):
        if not self.role:
            if not silent:
                messagebox.showinfo("先选角色", "先在顶部选角色, 或点'新建角色'")
            return None
        return self._loaded_dir

    def _write_dir(self):
        if self._busy:
            self.status.set("请等当前处理或 USB 传输完成后再编辑素材")
            return None
        return self._role_dir()

    def make_role(self):
        if self._busy:
            return
        root = self.dir_var.get()
        if not root or not os.path.isdir(root):
            messagebox.showinfo("先选目录", "先选择TF卡(读卡器盘符)或sd-card目录")
            return
        d = NewRoleDialog(self.root)
        self.root.wait_window(d.top)
        if not d.result:
            return
        name, color = d.result
        try:
            rdir, added = new_role(root, name, color)
        except (OSError, ValueError) as e:
            messagebox.showerror("建不了", str(e))
            return
        if added:
            self.status.set(f"已建角色 {name} 并写入 belt.cfg")
        self.role_var.set(name)
        self.refresh_roles()

    def open_role_dir(self):
        d = self._role_dir()
        if d and os.path.isdir(d):
            os.startfile(d)

    # ---- USB刷入腰带 ----
    def usb_push(self):
        if not self.role:
            messagebox.showinfo("先选角色", "先选择要推送的角色")
            return
        if self._busy:
            return
        sdroot, role = self.dir_var.get(), self.role
        win = tk.Toplevel(self.root)
        win.title(f"USB刷入 - {role}")
        win.geometry("600x320")
        txt = tk.Text(win, font=("Consolas", 9), state="disabled")
        txt.pack(fill="both", expand=True, padx=6, pady=6)
        lbl = tk.StringVar(value=f"推送 {role} 和全局 belt.cfg 到腰带，v3.8.3 起校验内容后跳过相同文件")
        ttk.Label(win, textvariable=lbl).pack(pady=(0, 6))

        def wlog(s):
            txt.config(state="normal")
            txt.insert("end", s + "\n")
            txt.see("end")
            txt.config(state="disabled")

        wlog("查找腰带(Espressif USB串口)... 腰带用数据线连电脑即可, 无需读卡器")
        win.protocol("WM_DELETE_WINDOW", lambda: messagebox.showinfo("传输中", "请等传输结束再关闭窗口", parent=win))
        win.grab_set()
        self._busy = True
        q = queue.Queue()

        def work():
            try:
                r = push_role_to_belt(sdroot, role, log=lambda s: q.put(s))
                q.put(("done", r))
            except Exception as e:
                q.put(("err", str(e)))

        threading.Thread(target=work, daemon=True).start()

        def poll():
            try:
                item = q.get_nowait()
            except queue.Empty:
                self.root.after(120, poll)
                return
            if isinstance(item, tuple):
                self._busy = False
                win.grab_release()
                win.protocol("WM_DELETE_WINDOW", win.destroy)
                kind, val = item
                if kind == "done":
                    wlog("已请求重启腰带，若有旧文件请按上面的提醒核对")
                    lbl.set(f"完成: 上传{val[0]} 跳过{val[1]} 失败{val[2]}")
                else:
                    wlog(f"失败: {val}")
                    lbl.set("传输失败，请查看日志。v3.8.3 空闲 30 秒后自动重启")
                return
            wlog(item)
            self.root.after(1, poll)

        poll()

    # ---- 音频 ----
    def refresh_audio_list(self):
        self.aud_list.delete(0, "end")
        d = self._role_dir() or ""
        for n, p in audio_files(d).items():
            self.aud_list.insert("end", f"{n}.wav  ({os.path.getsize(p)//1024}KB)")

    def _pick_audio_files(self):
        return filedialog.askopenfilenames(filetypes=[
            ("音频文件", "*.wav *.mp3 *.flac *.ogg"), ("全部文件", "*.*")])

    def aud_write_fixed(self):
        d = self._write_dir()
        if not d:
            return
        slot = self.fix_var.get().split("  ")[0]
        files = self._pick_audio_files()
        if not files:
            return
        try:
            secs = convert_audio(files[0], os.path.join(d, slot + ".wav"))
        except Exception as e:
            messagebox.showerror("转换失败", str(e))
            return
        self.after_audio_write(f"{slot}.wav 写入完成 ({secs:.1f}秒)")

    def aud_replace(self):
        d = self._write_dir()
        if not d:
            return
        sel = self.aud_list.curselection()
        if len(sel) != 1:
            messagebox.showinfo("替换音频", "请在列表中选择一条要替换的语音或音效")
            return
        name = self.aud_list.get(sel[0]).split(".wav")[0]
        if name in LOOP_SLOTS and hasattr(self, "music"):
            messagebox.showinfo("循环配乐", "请在「阶段配乐」中更换这段音乐，以便保留原配乐")
            return
        path = filedialog.askopenfilename(title="替换 " + name + ".wav",
                                          filetypes=[("音频文件", "*.wav *.mp3 *.flac *.ogg")])
        if not path or not messagebox.askyesno("替换音频", f"将用所选文件替换 {name}.wav，保留原编号。确认写入？"):
            return
        try:
            seconds = convert_audio(path, os.path.join(d, name + ".wav"))
        except Exception as exc:
            messagebox.showerror("替换失败", str(exc))
            return
        self.after_audio_write(f"已替换 {name}.wav  ·  {seconds:.2f} 秒")

    def aud_pool_add(self):
        d = self._write_dir()
        if not d:
            return
        pool = self.pool_var.get().split("  ")[0]
        files = self._pick_audio_files()
        if not files:
            return
        try:
            res = add_to_pool(d, pool, files)
        except Exception as e:
            messagebox.showerror("转换失败", str(e))
            return
        self.after_audio_write(" ".join(f"{n}.wav({s:.1f}s)" for n, s in res) + " 入池")

    def aud_pool_remove(self):
        d = self._write_dir()
        if not d:
            return
        pool = self.pool_var.get().split("  ")[0]
        sel = self.aud_list.curselection()
        if not sel:
            messagebox.showinfo("先选中", "在左侧列表里先选中要移除的池文件")
            return
        names = [self.aud_list.get(i).split(".wav")[0] for i in sel]
        names = [n for n in names if re.fullmatch(re.escape(pool) + r"\d+", n)]
        if not names:
            messagebox.showinfo("选错了", "选中的不是这个池的文件")
            return
        remove_and_renumber(d, pool, names)
        self.after_audio_write(f"已移除 {' '.join(names)}, 池重新编号")

    def aud_del(self):
        d = self._write_dir()
        if not d:
            return
        sel = self.aud_list.curselection()
        if not d or not sel:
            messagebox.showinfo("先选中", "先在左侧列表选中要删除的音频")
            return
        names = [self.aud_list.get(i).split(".wav")[0] for i in sel]
        if not messagebox.askyesno("确认", "删除 " + ", ".join(names) + " ?"):
            return
        for n in names:
            p = os.path.join(d, n + ".wav")
            if os.path.isfile(p):
                os.remove(p)
        self.after_audio_write("已删除")

    def aud_play(self):
        import winsound
        d = self._role_dir()
        sel = self.aud_list.curselection()
        if not d or not sel:
            return
        n = self.aud_list.get(sel[0]).split(".wav")[0]
        p = os.path.join(d, n + ".wav")
        if os.path.isfile(p):
            winsound.PlaySound(p, winsound.SND_FILENAME | winsound.SND_ASYNC)

    def after_audio_write(self, msg):
        self.refresh_audio_list()
        self.load_role()
        self.status.set(msg)

    # ---- 动画 ----
    def refresh_gif_list(self):
        self.gif_list.delete(0, "end")
        d = self._role_dir() or ""
        mp = load_map_overrides(d)
        for gf in role_gifs(d):
            slot = mp.get(gf) or g2f.map_name(gf) or "(未识别-需手动指定)"
            self.gif_list.insert("end", f"{gf}  →  {slot}")

    def refresh_anim_list(self):
        self.anim_list.delete(0, "end")
        for slot, n in anim_dirs(self._role_dir() or "").items():
            self.anim_list.insert("end", f"anim/{slot}  ×{n}帧")

    def anim_add(self):
        d = self._write_dir()
        if not d:
            return
        srcdir = os.path.join(d, "_src")
        os.makedirs(srcdir, exist_ok=True)          # 老角色文件夹可能还没有_src
        files = filedialog.askopenfilenames(filetypes=[
            ("动图文件", "*.gif *.webp *.apng"), ("全部文件", "*.*")])
        for f in files:
            shutil.copy2(f, os.path.join(srcdir, os.path.basename(f)))
        self.refresh_gif_list()
        self.status.set(f"已复制 {len(files)} 个GIF到 {self.role}/_src")

    def anim_remove(self):
        d = self._write_dir()
        sel = self.gif_list.curselection()
        if not d or not sel:
            return
        gf = self.gif_list.get(sel[0]).split("  →")[0]
        p = os.path.join(d, "_src", gf)
        if os.path.isfile(p) and messagebox.askyesno("确认", f"从角色移除 {gf} ?"):
            os.remove(p)
            mp = load_map_overrides(d)
            mp.pop(gf, None)
            save_map_overrides(d, mp)
            self.refresh_gif_list()

    def anim_set_slot(self):
        d = self._write_dir()
        if not d:
            return
        sel = self.gif_list.curselection()
        if not d or not sel:
            messagebox.showinfo("先选中", "先在源GIF列表里选中一条")
            return
        gf = self.gif_list.get(sel[0]).split("  →")[0]
        slot = self.slot_var.get()
        mp = load_map_overrides(d)
        if slot == "(自动识别)":
            mp.pop(gf, None)
        else:
            mp[gf] = slot
        save_map_overrides(d, mp)
        self.refresh_gif_list()

    def anim_process(self):
        d = self._write_dir()
        if not d:
            return
        if not role_gifs(d):
            messagebox.showinfo("没有源GIF", "先'添加GIF到角色'")
            return
        self._busy = True
        self.anim_busy.set("处理中... (抠背景+重采样+统一构图, 视GIF数量约10~30秒, 请勿关窗)")
        q = queue.Queue()

        def work():
            try:
                res = process_gifs_for_role(
                    d, log=lambda s: q.put(("log", s)))
                q.put(("ok", res))
            except Exception as e:
                q.put(("err", str(e)))

        threading.Thread(target=work, daemon=True).start()

        def poll():
            try:
                kind, val = q.get_nowait()
            except queue.Empty:
                self.root.after(150, poll)
                return
            if kind == "log":
                self.anim_log.config(state="normal")
                self.anim_log.insert("end", val + "\n")
                self.anim_log.see("end")
                self.anim_log.config(state="disabled")
                self.root.after(150, poll)
                return
            self._busy = False
            self.anim_busy.set("")
            if self.role and self._role_dir() == d:
                self.load_role()
            if kind == "ok":
                self.anim_log.config(state="normal")
                for info in val:
                    self.anim_log.insert("end",
                        f"{info['slot']}: {info['frames']}帧/{info['secs']}s "
                        f"{info['w']}x{info['h']}@({info['x']},{info['y']}) {info['kb']}KB\n")
                self.anim_log.see("end")
                self.anim_log.config(state="disabled")
                self.status.set("动画已生成到角色 anim/ 目录")
            else:
                messagebox.showerror("处理失败", val)

        poll()

    def anim_preview(self):
        d = self._role_dir()
        sel = self.anim_list.curselection()
        if not d or not sel:
            return
        slot = self.anim_list.get(sel[0]).split("  ")[0].split("/")[1]
        p = os.path.join(d, "anim", slot, "f001.jpg")
        if not os.path.isfile(p):
            return
        img = Image.open(p)
        img.thumbnail((232, 174))
        self._preview_ref = ImageTk.PhotoImage(img)
        self.preview.config(image=self._preview_ref, width=0, height=0)

    # ---- 体检 ----
    def refresh_check(self):
        self.chk_text.config(state="normal")
        self.chk_text.delete("1.0", "end")
        if self.role:
            self.chk_text.insert("1.0", role_report(self._role_dir(silent=True) or ""))
        self.chk_text.config(state="disabled")

# ---------------- 新建角色对话框 ----------------


class NewRoleDialog:
    def __init__(self, parent):
        self.result = None
        self.top = tk.Toplevel(parent)
        self.top.title("新建角色")
        self.top.geometry("330x170")
        self.top.transient(parent)
        ttk.Label(self.top, text="角色名(字母/数字/下划线, 例 SWIRE):").pack(pady=(14, 2))
        self.name_var = tk.StringVar()
        ttk.Entry(self.top, textvariable=self.name_var, width=20).pack()
        ttk.Label(self.top, text="主题色:").pack(pady=(8, 2))
        crow = ttk.Frame(self.top); crow.pack()
        self.color_var = tk.StringVar(value="F0C24B")
        ttk.Entry(crow, textvariable=self.color_var, width=10).pack(side="left")
        ttk.Button(crow, text="取色器", width=6, command=self.pick).pack(side="left", padx=4)
        ttk.Button(self.top, text="创建", command=self.ok).pack(pady=10)

    def pick(self):
        _, hexv = colorchooser.askcolor("#" + (self.color_var.get() or "F0C24B"))
        if hexv:
            self.color_var.set(hexv.lstrip("#").upper())

    def ok(self):
        c = self.color_var.get().strip().lstrip("#")
        if not re.fullmatch(r"[0-9A-Fa-f]{6}", c or ""):
            messagebox.showwarning("颜色不对", "主题色要6位十六进制, 如 F0C24B", parent=self.top)
            return
        self.result = (self.name_var.get().strip().upper(), c.upper())
        self.top.destroy()

# ---------------- 入口 ----------------


def default_sd_dir():
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
        for cand in (base, os.path.join(base, "sd-card"),
                     os.path.normpath(os.path.join(base, "..", "sd-card"))):
            if os.path.isfile(os.path.join(cand, "belt.cfg")):
                return cand
        return base
    return os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                         "..", "sd-card"))


def selftest(sdroot):
    """无头自测: 建角色/音频转换/池编号/GIF管线/体检"""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    ok = True
    tmp = tempfile.mkdtemp(prefix="studio_selftest_")
    with open(os.path.join(tmp, "belt.cfg"), "w", encoding="utf-8") as f:
        f.write("AMIYA=/amiya,0x4FC3F7\n")
    rdir, added = new_role(tmp, "TEST", "FF6699")
    if not (added and os.path.isdir(rdir) and os.path.isdir(os.path.join(rdir, "_src"))):
        print("!! 新建角色失败"); ok = False
    # belt.cfg 应有新行
    if "TEST=/test,0xFF6699" not in open(os.path.join(tmp, "belt.cfg"), encoding="utf-8").read():
        print("!! belt.cfg 未追加角色行"); ok = False
    # 1) 音频转换(22050单声道16bit)
    src = os.path.join(sdroot, "amiya", "standby.wav")
    if not os.path.isfile(src):
        src = os.path.join(sdroot, "swire", "standby.wav")
    secs = convert_audio(src, os.path.join(rdir, "standby.wav"))
    with wave.open(os.path.join(rdir, "standby.wav")) as w:
        ch, sw_, sr, nf = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
    print(f"音频转换: {ch}ch {sw_ * 8}bit {sr}Hz {nf / sr:.1f}s (源{secs:.1f}s)")
    if (ch, sw_, sr) != (1, 2, SR) or nf == 0:
        print("!! 音频规格不对"); ok = False
    # 2) 池: 添加+移除重排
    add_to_pool(rdir, "finisher", [src, src, src])
    mem = [n for _, n, _ in pool_members(audio_files(rdir), "finisher")]
    if mem != ["finisher1", "finisher2", "finisher3"]:
        print("!! 池编号错:", mem); ok = False
    remove_and_renumber(rdir, "finisher", ["finisher2"])
    mem = [n for _, n, _ in pool_members(audio_files(rdir), "finisher")]
    if mem != ["finisher1", "finisher2"]:
        print("!! 移除重排错:", mem); ok = False
    print("池编号/重排 OK")
    # 3) GIF管线: PRTS式命名/手动映射/坏时长(20ms帧)/单帧静图 四种用例
    bg = (242, 242, 242)
    def make_gif(path, frames=5, size=(240, 240), duration=100):
        imgs = []
        for i in range(frames):
            im = Image.new("RGB", size, bg)
            for px in range(20, 200, 4):
                for py in range(20, 200, 4):
                    im.putpixel((px + i * 5, py), (200, 30, 30))
                    im.putpixel((px, py + i * 3), (30, 60, 200))
            imgs.append(im)
        imgs[0].save(path, save_all=True, append_images=imgs[1:],
                     duration=duration, loop=0)
    make_gif(os.path.join(rdir, "_src", "测试-Attack-x1.gif"))
    make_gif(os.path.join(rdir, "_src", "mymove.gif"), frames=3)
    make_gif(os.path.join(rdir, "_src", "测试-Die-x1.gif"), frames=8, duration=20)   # 坏时长
    make_gif(os.path.join(rdir, "_src", "测试-Start-x1.gif"), frames=1)              # 静图
    logs = []
    summ = process_gifs_for_role(rdir, extra_map={"mymove.gif": "idle"},
                                 log=lambda s: (logs.append(s), print("  ", s)))
    slots = {s["slot"] for s in summ}
    if slots != {"attack", "idle", "die", "start"}:
        print("!! GIF槽位映射错:", slots); ok = False
    die_fr = next((s["frames"] for s in summ if s["slot"] == "die"), 0)
    if die_fr < 3:      # 20ms×8帧 修复后应≥4帧
        print(f"!! 坏时长修复无效: die只有{die_fr}帧"); ok = False
    else:
        print(f"坏时长GIF修复 OK: die {die_fr}帧(修复前会是2帧)")
    if not any("只有1帧" in l for l in logs):
        print("!! 单帧静图警告未触发"); ok = False
    else:
        print("单帧静图警告 OK")
    ap = os.path.join(rdir, "anim", "attack", "f001.jpg")
    if not os.path.isfile(ap) or os.path.getsize(ap) < 500:
        print("!! 帧序列没产出"); ok = False
    bx = open(os.path.join(rdir, "anim", "attack", "box.txt")).read().split()
    if len(bx) != 4:
        print("!! box.txt格式错:", bx); ok = False
    detail = ", ".join(f"{s['slot']}:{s['frames']}帧 {s['w']}x{s['h']}" for s in summ)
    print("GIF管线 OK:", detail)
    # 4) 体检
    rep = role_report(rdir)
    if "缺 transform.wav" not in rep or "anim/attack" not in rep:
        print("!! 体检报告异常"); ok = False
    print("体检报告 OK")

    # 5) USB推送清单(不连设备): 排除_src源图, 含anim/op.json/belt.cfg
    files = push_file_list(tmp, "TEST")
    rels = [r for _, r in files]
    bad = [r for r in rels if "_src" in r]
    need = ["/test/standby.wav", "/test/anim/attack/f001.jpg", "/belt.cfg"]
    if bad or not all(x in rels for x in need):
        print("!! USB推送清单错:", rels); ok = False
    else:
        print(f"USB推送清单 OK ({len(rels)}个文件, 已排除_src)")
    print("SELFTEST", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--selftest":
        sys.exit(selftest(sys.argv[2]))
    root = tk.Tk()
    sdroot = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else None
    App(root, sdroot or default_sd_dir())
    root.mainloop()


if __name__ == "__main__":
    main()
