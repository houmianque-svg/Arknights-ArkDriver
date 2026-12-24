# -*- coding: utf-8 -*-
"""明日方舟腰带 · 干员行为图形配置器 (op.json 编辑器)
不想手写 JSON 的人用这个: 选干员 → 点选触发和动作 → 保存, 自动生成 op.json。
运行: python op_configurator.py [TF卡目录]，USB 推送另需 pyserial
可选: --selftest 目录   无头自测(不开窗口, 生成→读回→比对)
"""
import json
import os
import queue
import re
import threading
import sys
import tempfile
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, colorchooser
from belt_config import parse_belt_cfg, role_directory, staged_file

# ---------------- 固件约定(与 belt_driver_m5_unitnfc v3.8.3 保持一致) ----------------
MAX_SOUND_FILES = 6
MAX_ANIM_SEGMENTS = 6
MAX_JSON_BYTES = 8192

STATES = ["idle", "standby", "confirmed", "transformed"]
STATE_CN = {"idle": "待机(无干员)", "standby": "已选定", "confirmed": "已确认", "transformed": "变身中"}
EVENTS = [("scan", "刷卡"), ("tap", "点屏"), ("longpress", "按满2秒后松手"),
          ("btnA", "A键(左)"), ("btnB", "B键(中)"), ("btnC", "C键(右)")]
BUILTIN_SOUNDS = ["standby", "confirm", "transform", "release",
                  "voice", "finisher", "attackA", "attackB", "attackC"]
SOUND_CN = {"standby": "待机音", "confirm": "确认(随机)", "transform": "变身", "release": "解除",
            "voice": "语音(随机)", "finisher": "必杀(随机)", "attackA": "A键攻击", "attackB": "B键攻击",
            "attackC": "C键攻击"}
LEDS = ["idle", "transform", "finisher", "release", "denied"]
LED_CN = {"idle": "待机呼吸", "transform": "变身推进", "finisher": "必杀爆闪",
          "release": "解除渐灭", "denied": "拒绝红闪"}
TRIGGERS = [f"{s}.{e}" for s in STATES for e, _ in EVENTS]

# 固件内置默认动作(状态.事件 -> (sound, anim, led, flash, next)), 供提示/自测/起点模板
FIRMWARE_DEFAULTS = {
    "standby.scan":          ("standby",   ["start:1", "idle:*"], None, None, "standby"),
    "standby.tap":           ("confirm",   ["attack:1", "idle:*"], None, None, "confirmed"),
    "confirmed.scan":        ("transform", ["start:1", "idle:*"], "transform", None, "transformed"),
    "confirmed.tap":         (None,        ["idle:*"], None, None, "standby"),
    "transformed.scan":      ("voice",     ["interact:1", "idle:*"], None, None, None),
    "transformed.tap":       ("finisher",  ["skill3_begin:1", "skill3_loop:3", "skill3_end:1", "idle:*"],
                              "finisher", True, None),
    "transformed.longpress": ("release",   ["die:1"], "release", None, "idle"),
    "transformed.btnA":      ("attackA",   None, None, None, None),
    "transformed.btnB":      ("attackB",   None, None, None, None),
    "transformed.btnC":      ("attackC",   None, None, None, None),
}

DEF, MUTE = "<默认>", "<静音>"
FLASH_OPTS = [(DEF, "__unset__"), ("开启(动画缺失时兜底)", True),
              ("必定爆闪(跳过动画)", "always"), ("关闭", False)]


def disp(value, cn):
    """下拉显示值: 'finisher  (必杀(随机))'; 选择后按 '  (' 截断还原"""
    return f"{value}  ({cn[value]})" if value in cn else value


def undisp(raw):
    return raw.split("  (")[0].strip() if "  (" in raw else raw.strip()


# ---------------- 模型层(不建窗口即可用) ----------------

def json_tidy(text):
    """模拟固件 jsonTidy: 去 // 与 # 行注释、尾逗号"""
    out, i, n = [], 0, len(text)
    in_str = False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1]); i += 2; continue
            if c == '"':
                in_str = False
            i += 1; continue
        if c == '"':
            in_str = True; out.append(c); i += 1; continue
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] != "\n":
                i += 1
            continue
        if c == "#":
            while i < n and text[i] != "\n":
                i += 1
            continue
        out.append(c); i += 1
    text = "".join(out)
    out, i, n = [], 0, len(text)
    in_str = False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1]); i += 2; continue
            if c == '"':
                in_str = False
            i += 1; continue
        if c == '"':
            in_str = True
        if c == ",":
            q = i + 1
            while q < n and text[q] in " \t\r\n":
                q += 1
            if q < n and text[q] in "}]":
                i += 1; continue
        out.append(c); i += 1
    return "".join(out)


def scan_role_folder(folder):
    """扫描干员文件夹 -> {'wavs': [不带扩展名], 'anims': [anim子目录]}"""
    wavs, anims = [], []
    if os.path.isdir(folder):
        for name in sorted(os.listdir(folder)):
            if name.lower().endswith(".wav"):
                wavs.append(name[:-4])
        adir = os.path.join(folder, "anim")
        if os.path.isdir(adir):
            anims = sorted(d for d in os.listdir(adir)
                           if os.path.isdir(os.path.join(adir, d)))
    return {"wavs": wavs, "anims": anims}


def new_model():
    return {"color": None, "pools": {}, "actions": {}, "extra": {}}


def load_opjson(path):
    """读现有 op.json -> (model, None); 失败 -> (None, 错误)"""
    try:
        with open(path, encoding="utf-8-sig") as fh:
            doc = json.loads(json_tidy(fh.read()))
    except FileNotFoundError:
        return new_model(), None
    except (OSError, ValueError) as e:
        return None, str(e)
    if not isinstance(doc, dict):
        return None, "根节点应为 JSON 对象"
    m = new_model()
    if isinstance(doc.get("color"), str):
        m["color"] = doc["color"].lstrip("#").upper()
    snd = doc.get("sounds")
    if "sounds" in doc and not isinstance(snd, dict):
        return None, "sounds 应为 JSON 对象"
    if isinstance(snd, dict):
        for k, v in snd.items():
            items = [v] if isinstance(v, str) else v
            if not isinstance(items, list) or not all(isinstance(x, str) for x in items):
                return None, f"音效池 {k} 应为文件名或文件名列表"
            m["pools"][k] = items
    act = doc.get("actions")
    if "actions" in doc and not isinstance(act, dict):
        return None, "actions 应为 JSON 对象"
    if isinstance(act, dict):
        for k, v in act.items():
            if not isinstance(v, dict):
                return None, f"{k} 应为 JSON 对象"
            anim = v.get("anim")
            if anim is not None and not (isinstance(anim, list) and all(isinstance(x, str) for x in anim)):
                return None, f"{k} 的 anim 应为动画段列表或 null"
            if any(v.get(f) is not None and not isinstance(v[f], str) for f in ("sound", "led", "next")):
                return None, f"{k} 的 sound、led、next 应为文本或 null"
            m["actions"][k] = dict(v)
    for k, v in doc.items():
        if k not in ("color", "sounds", "actions"):
            m["extra"][k] = v
    return m, None


def build_json(m):
    """model -> op.json 文本(带说明头注释, 固件加载时自动剥离)"""
    doc = {}
    if m.get("extra"):
        doc.update(m["extra"])
    if m.get("color"):
        doc["color"] = m["color"]
    if m.get("pools"):
        doc["sounds"] = {k: (v[0] if len(v) == 1 else v) for k, v in m["pools"].items() if v}
    if m.get("actions"):
        doc["actions"] = m["actions"]
    head = ("// 干员行为配置 —— 由 op 配置器生成, 手改也没问题(支持//注释)\n"
            "// 删除本文件 = 完全恢复默认行为\n")
    return head + json.dumps(doc, ensure_ascii=False, indent=2) + "\n"


def firmware_errors(m):
    """固件不会完整读取的配置，不允许写回。按 UTF-8 字节计数。"""
    errors = []
    for field in ("camera", "loopBgm", "homeBgm"):
        if field in m.get("extra", {}) and not isinstance(m["extra"][field], bool):
            errors.append(f"{field} 需要 true 或 false")
    if m["color"] and not re.fullmatch(r"[0-9a-fA-F]{6}", m["color"]):
        errors.append("主题色需要 6 位十六进制数字")
    for name, files in m["pools"].items():
        if len(files) > MAX_SOUND_FILES:
            errors.append(f"自定义池 {name} 最多 {MAX_SOUND_FILES} 条音效")
        for f in files:
            if len(f.encode("utf-8")) > 19:
                errors.append(f"池 {name} 的 {f} 超过 19 字节（不含 .wav）")
    for trig, a in m["actions"].items():
        snd = a.get("sound")
        if snd and snd not in m["pools"] and len(snd.encode("utf-8")) > 19:
            errors.append(f"{trig} 的音效路径超过 19 字节（不含 .wav）")
        segments = a.get("anim") or []
        if len(segments) > MAX_ANIM_SEGMENTS:
            errors.append(f"{trig} 最多 {MAX_ANIM_SEGMENTS} 段动画")
        for seg in segments:
            d, colon, loops = seg.partition(":")
            if not d or len(d.encode("utf-8")) > 23:
                errors.append(f"{trig} 的动画目录名应为 1 至 23 字节")
            if colon and loops not in ("*", "x") and not (
                    re.fullmatch(r"[0-9]{1,3}", loops) and 1 <= int(loops) <= 254):
                errors.append(f"{trig} 的动画循环次数应为 1 至 254 或 *")
    size = len(build_json(m).encode("utf-8"))
    if size > MAX_JSON_BYTES:
        errors.append(f"op.json 共 {size} 字节，固件上限为 {MAX_JSON_BYTES} 字节")
    return errors


def validate(m, scan):
    """检查固件限制、素材缺失和引用关系。"""
    return firmware_errors(m) + reference_warnings(m, scan)


def reference_warnings(m, scan):
    warns = []
    if m.get("extra", {}).get("loopBgm"):
        for track in ("idle", "ready", "awake"):
            if track not in scan["wavs"]:
                warns.append(f"缺少循环音乐 {track}.wav，请在「阶段配乐」中补齐")
    for trig, a in m["actions"].items():
        st = trig.split(".")[0]
        if st == "idle":
            warns.append(f"{trig}: idle 状态没有干员上下文, 固件不会触发它(仅作备忘)")
        snd = a.get("sound")
        if isinstance(snd, str):
            if snd in BUILTIN_SOUNDS:
                pass
            elif snd in m["pools"]:
                if not m["pools"][snd]:
                    warns.append(f"{trig}: 音效池 '{snd}' 是空的")
            elif snd.startswith("/"):
                pass
            elif snd not in scan["wavs"]:
                warns.append(f"{trig}: 文件 '{snd}.wav' 不在该干员文件夹里")
        anim = a.get("anim")
        if isinstance(anim, list):
            for seg in anim:
                d = seg.split(":")[0]
                if d not in scan["anims"]:
                    warns.append(f"{trig}: 动画目录 anim/{d} 不存在")
    for name, files in m["pools"].items():
        if name in BUILTIN_SOUNDS:
            warns.append(f"音效池 '{name}' 与内置名重名, 引用时优先用池(效果一致但易混淆)")
        for f in files:
            if not f.startswith("/") and f not in scan["wavs"]:
                warns.append(f"池 '{name}': 文件 '{f}.wav' 不在该干员文件夹里")
    return warns


def default_mirror_model(scan):
    """构造与固件默认等价的 model(自测基准 / 用户起点模板)"""
    m = new_model()
    for prefix in ("confirm", "voice", "finisher"):
        got = sorted(w for w in scan["wavs"]
                     if w == prefix or (w.startswith(prefix) and w[len(prefix):].isdigit()))
        if 0 < len(got) <= MAX_SOUND_FILES:
            m["pools"][prefix] = got
    for k, v in FIRMWARE_DEFAULTS.items():
        a = {}
        if v[0]:
            a["sound"] = v[0]
        if v[1] is not None:
            a["anim"] = v[1]
        if v[2]:
            a["led"] = v[2]
        if v[3]:
            a["flash"] = v[3]
        if v[4]:
            a["next"] = v[4]
        m["actions"][k] = a
    return m

def default_sd_dir():
    """启动时默认打开的目录: 打包成exe后 __file__ 指向临时解压目录,
    改为优先找 exe 旁边的 sd-card / belt.cfg(把exe丢进TF卡根目录可直接用)"""
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
        for cand in (base, os.path.join(base, "sd-card"),
                     os.path.normpath(os.path.join(base, "..", "sd-card"))):
            if os.path.isfile(os.path.join(cand, "belt.cfg")):
                return cand
        return base
    return os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                         "..", "sd-card"))

# ---------------- 图形界面 ----------------


class App:
    def __init__(self, root, sdroot):
        self.root = root
        root.title("明日方舟腰带 · 干员行为配置器  |  青岛雀食二次元主题餐厅 × 苏牧之丶 · 联合研发")
        root.geometry("1000x700")
        self.roles, self.role = [], None
        self._pushing = False
        self._loaded_json = None
        self.model, self.scan, self.trig = new_model(), {"wavs": [], "anims": []}, None
        self._build()
        self.dir_var.trace_add("write", lambda *_: self._reset_role())
        if sdroot:
            self.dir_var.set(sdroot)
        self.refresh()
        root.protocol("WM_DELETE_WINDOW", self.close)

    def close(self):
        if self._pushing:
            self.status.set("正在传输，请等待结束再关闭")
            return
        self.root.destroy()

    # ---- 布局 ----
    def _build(self):
        top = ttk.Frame(self.root, padding=6)
        top.pack(fill="x")
        ttk.Label(top, text="TF卡/文件夹:").pack(side="left")
        self.dir_var = tk.StringVar(value=default_sd_dir())
        folder = ttk.Entry(top, textvariable=self.dir_var, width=42)
        folder.pack(side="left", padx=4)
        folder.bind("<Return>", lambda _: self.refresh())
        ttk.Button(top, text="浏览", command=self.browse).pack(side="left")
        ttk.Button(top, text="刷新", command=self.refresh).pack(side="left", padx=4)
        ttk.Label(top, text="干员:").pack(side="left", padx=(12, 0))
        self.role_var = tk.StringVar()
        self.role_box = ttk.Combobox(top, textvariable=self.role_var, width=18, state="readonly")
        self.role_box.pack(side="left")
        self.role_box.bind("<<ComboboxSelected>>", lambda e: self.load_role())
        self.role_info = tk.StringVar(value="(先选择TF卡目录)")
        ttk.Label(top, textvariable=self.role_info, foreground="#666").pack(side="left", padx=8)

        self._build_editor(self.root)

        bottom = ttk.Frame(self.root, padding=6)
        bottom.pack(fill="x")
        ttk.Button(bottom, text="预览JSON", command=self.preview).pack(side="left")
        ttk.Button(bottom, text="保存 op.json 到干员文件夹", command=self.save).pack(side="left", padx=6)
        ttk.Button(bottom, text="删除 op.json(恢复默认)", command=self.delete_file).pack(side="left")
        ttk.Button(bottom, text="推送已保存配置", command=self.push).pack(side="left", padx=6)
        ttk.Label(bottom, text="串口(空白自动)").pack(side="left")
        self.com_var = tk.StringVar()
        ttk.Entry(bottom, textvariable=self.com_var, width=7).pack(side="left", padx=(2, 10))
        self.status = tk.StringVar(value="就绪 — 改完记得点保存, TF卡插回腰带重新上电生效")
        ttk.Label(self.root, textvariable=self.status, foreground="#0a7").pack(anchor="w", padx=6)

        self.preview_text = tk.Text(self.root, height=9, font=("Consolas", 9), state="disabled")
        self.preview_text.pack(fill="x", padx=6, pady=(0, 6))

    def _build_editor(self, parent):
        main = ttk.Frame(parent)
        main.pack(fill="both", expand=True)
        left = ttk.Labelframe(main, text="触发 (状态·事件)   ●=已自定义", padding=4)
        left.pack(side="left", fill="y", padx=(6, 3), pady=3)
        self.tree = ttk.Treeview(left, show="tree")
        sb = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.config(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="y")
        sb.pack(side="left", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self.on_pick)

        right = self.editor_tabs = ttk.Notebook(main)
        right.pack(side="left", fill="both", expand=True, padx=(3, 6), pady=3)
        self.tab_act, self.tab_pool, self.tab_look = (ttk.Frame(right, padding=8) for _ in range(3))
        right.add(self.tab_act, text=" 动作 ")
        right.add(self.tab_pool, text=" 音效池 ")
        right.add(self.tab_look, text=" 外观与配乐 ")
        self._build_action_tab()
        self._build_pool_tab()
        self._build_look_tab()

    def _build_action_tab(self):
        f = self.tab_act
        self.act_title = tk.StringVar(value="(先在左侧选一个触发)")
        ttk.Label(f, textvariable=self.act_title, font=("", 11, "bold")).pack(anchor="w")
        self.act_hint = tk.StringVar(value="")
        ttk.Label(f, textvariable=self.act_hint, foreground="#888",
                  wraplength=520, justify="left").pack(anchor="w", pady=(0, 6))

        row = ttk.Frame(f); row.pack(fill="x", pady=2)
        ttk.Label(row, text="音效:", width=10).pack(side="left")
        self.sound_var = tk.StringVar()
        self.sound_box = ttk.Combobox(row, textvariable=self.sound_var, width=30)
        self.sound_box.pack(side="left")

        row = ttk.Frame(f); row.pack(fill="x", pady=2)
        ttk.Label(row, text="动画:", width=10).pack(side="left")
        self.anim_var = tk.StringVar(value=DEF)
        for txt, val in ((DEF, DEF), ("自定义段序列", "seg"), ("停动画(回静态画面)", "stop")):
            ttk.Radiobutton(row, text=txt, value=val, variable=self.anim_var,
                            command=self.apply_action_field).pack(side="left", padx=(0, 10))

        self.seg_frame = ttk.Frame(f)
        self.seg_list = tk.Listbox(self.seg_frame, height=4, width=25)
        self.seg_list.pack(side="left")
        scroll = ttk.Scrollbar(self.seg_frame, command=self.seg_list.yview)
        scroll.pack(side="left", fill="y")
        self.seg_list.configure(yscrollcommand=scroll.set)
        srow = ttk.Frame(self.seg_frame)
        srow.pack(side="left", padx=6)
        self.seg_dir_var = tk.StringVar()
        self.seg_dir_box = ttk.Combobox(srow, textvariable=self.seg_dir_var, width=16)
        self.seg_dir_box.grid(row=0, column=0, padx=3)
        self.seg_loop_var = tk.StringVar(value="1")
        ttk.Combobox(srow, textvariable=self.seg_loop_var, width=5, values=["1", "2", "3", "5", "*"],
                     state="readonly").grid(row=0, column=1)
        ttk.Button(srow, text="加段", width=7, command=self.add_seg).grid(row=1, column=0, sticky="e", padx=3, pady=3)
        ttk.Button(srow, text="删段", width=7, command=self.del_seg).grid(row=1, column=1)

        row = ttk.Frame(f); row.pack(fill="x", pady=2)
        self.light_row = row
        ttk.Label(row, text="灯带光效:", width=10).pack(side="left")
        self.led_var = tk.StringVar()
        self.led_box = ttk.Combobox(row, textvariable=self.led_var, width=22, state="readonly")
        self.led_box.pack(side="left")
        self.led_box.bind("<<ComboboxSelected>>", lambda e: self.apply_action_field())

        row = ttk.Frame(f); row.pack(fill="x", pady=2)
        ttk.Label(row, text="屏幕爆闪:", width=10).pack(side="left")
        self.flash_var = tk.StringVar()
        fb = ttk.Combobox(row, textvariable=self.flash_var, width=22, state="readonly",
                          values=[t for t, _ in FLASH_OPTS])
        fb.pack(side="left")
        fb.bind("<<ComboboxSelected>>", lambda e: self.apply_action_field())

        row = ttk.Frame(f); row.pack(fill="x", pady=2)
        ttk.Label(row, text="之后切到:", width=10).pack(side="left")
        self.next_var = tk.StringVar()
        self.next_box = ttk.Combobox(row, textvariable=self.next_var, width=22, state="readonly")
        self.next_box.pack(side="left")
        self.next_box.bind("<<ComboboxSelected>>", lambda e: self.apply_action_field())

        ttk.Button(f, text="恢复这个触发的默认行为", command=self.clear_trig).pack(anchor="w", pady=3)
        self.sound_box.bind("<<ComboboxSelected>>", lambda e: self.apply_action_field())
        self.sound_box.bind("<FocusOut>", lambda e: self.apply_action_field())

    def _build_pool_tab(self):
        f = self.tab_pool
        ttk.Label(f, text="音效池 = 给一组wav起个名字, 动作里按名引用(随机播放)。"
                          "不建池则按惯例自动计数(voice1~N / finisher1~N / confirm1~N)。",
                  foreground="#666", wraplength=540, justify="left").pack(anchor="w", pady=(0, 6))
        row = ttk.Frame(f); row.pack(fill="both", expand=True)
        col = ttk.Frame(row); col.pack(side="left", fill="y")
        ttk.Label(col, text="池列表").pack()
        self.pool_list = tk.Listbox(col, width=24, height=9, exportselection=False)
        self.pool_list.pack()
        self.pool_list.bind("<<ListboxSelect>>", self.on_pick_pool)
        prow = ttk.Frame(col); prow.pack(pady=3)
        self.pool_name_var = tk.StringVar()
        ttk.Entry(prow, textvariable=self.pool_name_var, width=12).pack(side="left")
        ttk.Button(prow, text="新建", width=5, command=self.add_pool).pack(side="left", padx=2)
        ttk.Button(prow, text="删除", width=5, command=self.del_pool).pack(side="left")

        col2 = ttk.Frame(row); col2.pack(side="left", fill="both", expand=True, padx=10)
        ttk.Label(col2, text="池里的文件(不带.wav):").pack()
        self.pool_files = tk.Listbox(col2, height=7, exportselection=False)
        self.pool_files.pack(fill="x")
        frow = ttk.Frame(col2); frow.pack(pady=3)
        self.pool_file_var = tk.StringVar()
        self.pool_file_combo = ttk.Combobox(frow, textvariable=self.pool_file_var, width=20)
        self.pool_file_combo.pack(side="left")
        ttk.Button(frow, text="添加", width=5, command=self.add_pool_file).pack(side="left", padx=2)
        ttk.Button(frow, text="移除", width=5, command=self.del_pool_file).pack(side="left")

    def _build_look_tab(self):
        f = self.tab_look
        row = ttk.Frame(f); row.pack(anchor="w", pady=4)
        ttk.Label(row, text="主题色覆盖:").pack(side="left")
        self.color_var = tk.StringVar()
        ttk.Entry(row, textvariable=self.color_var, width=10).pack(side="left", padx=6)
        ttk.Button(row, text="取色器", command=self.pick_color).pack(side="left")
        self.swatch = tk.Canvas(f, width=80, height=24, bg="#000000")
        self.swatch.pack(anchor="w", pady=4)
        self.color_var.trace_add("write", lambda *_: self._color_changed())
        ttk.Label(f, text="留空 = 用 belt.cfg 里的颜色;  格式 RRGGBB 或 #RRGGBB", foreground="#666").pack(anchor="w")

        box = ttk.LabelFrame(f, text="循环配乐 · 固件 v3.9.2", padding=10)
        box.pack(fill="x", pady=14)
        self.loop_music = tk.BooleanVar()
        self.home_music = tk.BooleanVar()
        ttk.Checkbutton(box, text="刷卡、确认、变身后持续播放配乐", variable=self.loop_music,
                        command=self._apply_music).pack(anchor="w")
        self.home_check = ttk.Checkbutton(box, text="开机及解除后，低音量播放此角色的空闲音乐",
                                         variable=self.home_music, command=self._apply_music)
        self.home_check.pack(anchor="w", pady=4)
        ttk.Label(box, wraplength=440, foreground="#666", justify="left",
                  text="三段等待依次使用 idle.wav、ready.wav、awake.wav。空闲时优先播放 home.wav，未配置时使用 idle.wav。建议只给一位角色开启空闲音乐。").pack(anchor="w")

    def _apply_music(self):
        enabled = self.loop_music.get()
        self.home_check.configure(state="normal" if enabled else "disabled")
        self.model["extra"].update(loopBgm=enabled, homeBgm=enabled and self.home_music.get())

    # ---- 目录/干员 ----
    def browse(self):
        d = filedialog.askdirectory(initialdir=self.dir_var.get() or ".")
        if d:
            self.dir_var.set(d)
            self.refresh()

    def _reset_role(self):
        self.role = self.trig = self._loaded_json = None
        self.roles = []
        self.role_var.set("")
        self.role_box["values"] = []
        self.role_info.set("选择目录后按回车或刷新")
        self.tree.delete(*self.tree.get_children())
        self.model, self.scan = new_model(), {"wavs": [], "anims": []}
        self._reset_tabs()

    def refresh(self):
        self._reset_role()
        root = self.dir_var.get()
        try:
            self.roles = parse_belt_cfg(root) if os.path.isdir(root) else []
        except (OSError, ValueError) as e:
            self.status.set(f"读取角色表失败，{e}")
            return
        self.role_box["values"] = [f"{n}  (/{d})" for n, d, _ in self.roles]
        if not self.roles:
            self.role_info.set("没找到 belt.cfg 或角色表为空")
            self.role_var.set("")
            return
        self.role_box.current(0)
        self.load_role()

    def load_role(self):
        if not self.roles:
            return
        idx = max(0, self.role_box.current())
        name, dirname, color = self.roles[idx]
        self.role = self._loaded_json = None
        try:
            folder = role_directory(self.dir_var.get(), name)
            if not os.path.isdir(folder):
                raise ValueError(f"找不到角色目录 /{dirname}")
            scan = scan_role_folder(folder)
            model, err = load_opjson(os.path.join(folder, "op.json"))
            if err:
                raise ValueError(f"op.json 格式错误，{err}")
        except (OSError, ValueError) as e:
            self.tree.delete(*self.tree.get_children())
            self.model, self.scan = new_model(), {"wavs": [], "anims": []}
            self._reset_tabs()
            self.role_info.set("未载入")
            self.status.set(f"无法编辑 {name}，{e}")
            return
        self.role = {"name": name, "dirname": dirname, "folder": folder}
        self.scan, self.model = scan, model
        self._loaded_json = build_json(model)
        has = os.path.isfile(os.path.join(folder, "op.json"))
        self.status.set("已载入 " + (f"现有 op.json({len(self.model['actions'])}个自定义触发)"
                                      if has else "默认行为(无 op.json)"))
        self.role_info.set(f"/{dirname}  颜色#{color}  wav×{len(self.scan['wavs'])}  "
                           f"动画×{len(self.scan['anims'])}")
        self.rebuild_tree()
        self._reset_tabs()

    def _reset_tabs(self):
        self.refresh_pool_tab()
        extra = self.model.get("extra", {})
        self.loop_music.set(extra.get("loopBgm") is True)
        self.home_music.set(extra.get("homeBgm", extra.get("camera")) is True)
        self.home_check.configure(state="normal" if self.loop_music.get() else "disabled")
        self.color_var.set(self.model["color"] or "")
        self.trig = None
        self.act_title.set("(先在左侧选一个触发)")
        self.act_hint.set("")
        self._sync_action_tab()
        self.preview_text.config(state="normal")
        self.preview_text.delete("1.0", "end")
        self.preview_text.config(state="disabled")

    def rebuild_tree(self, keep=None):
        self.tree.delete(*self.tree.get_children())
        ov = self.model["actions"]
        for st in STATES:
            parent = self.tree.insert("", "end", text=STATE_CN[st], open=st != "idle")
            for ev, cn in EVENTS:
                t = f"{st}.{ev}"
                mark = "● " if t in ov else "   "
                self.tree.insert(parent, "end", iid=t, text=f"{mark}{cn}")
        if keep and self.tree.exists(keep):
            self.tree.selection_set(keep)
            self.tree.see(keep)

    # ---- 动作编辑 ----
    def on_pick(self, _e=None):
        sel = self.tree.selection()
        if not sel or sel[0] not in TRIGGERS:
            return
        self.trig = sel[0]
        st, ev = self.trig.split(".")
        self.act_title.set(f"{STATE_CN[st]} · {dict(EVENTS)[ev]}    ({self.trig})")
        d = FIRMWARE_DEFAULTS.get(self.trig)
        if d:
            snd, anim, led, flash, nxt = d
            h = (f"固件默认: 音效={snd or '无'}   动画={'无' if anim is None else '+'.join(anim)}   "
                 f"灯效={led or '无'}   爆闪={'是' if flash else '无'}   切到={nxt or '不变'}")
            self.act_hint.set(h)
        else:
            self.act_hint.set("这个触发固件默认没有动作 —— 在这里配置后即生效(自定义玩法)")
        self._sync_action_tab()

    def _sync_action_tab(self):
        self._syncing = True
        try:
            self._sync_action_tab_inner()
        finally:
            self._syncing = False

    def _sync_action_tab_inner(self):
        t = self.trig
        a = self.model["actions"].get(t) if t else None
        # 音效下拉: 默认/静音/内置/池/文件
        self.sound_box["values"] = (
            [DEF, MUTE] + [disp(s, SOUND_CN) for s in BUILTIN_SOUNDS]
            + [f"池:{p}" for p in self.model["pools"]] + self.scan["wavs"])
        if not a or "sound" not in a:
            self.sound_var.set(DEF)
        elif a["sound"] is None:
            self.sound_var.set(MUTE)
        else:
            self.sound_var.set(disp(a["sound"], SOUND_CN) if a["sound"] in SOUND_CN else a["sound"])
        # 动画
        has_anim_field = bool(a) and "anim" in a
        anim = a.get("anim") if a else None
        self.anim_var.set("stop" if (has_anim_field and anim is None)
                          else ("seg" if anim else DEF))
        self.seg_list.delete(0, "end")
        for seg in (anim or []):
            self.seg_list.insert("end", seg)
        self.seg_dir_box["values"] = self.scan["anims"]
        # 灯效/爆闪/next
        self.led_box["values"] = [DEF] + [disp(l, LED_CN) for l in LEDS]
        led = a.get("led") if a else None
        self.led_var.set(disp(led, LED_CN) if led in LED_CN else DEF)
        fl = a.get("flash") if a else None
        self.flash_var.set(next((tt for tt, v in FLASH_OPTS if v == fl), DEF))
        nxt = a.get("next") if a else None
        self.next_box["values"] = [DEF] + [disp(s, STATE_CN) for s in STATES]
        self.next_var.set(disp(nxt, STATE_CN) if nxt in STATE_CN else DEF)
        self._seg_visible()

    def _seg_visible(self):
        if self.anim_var.get() == "seg":
            self.seg_frame.pack(fill="x", padx=(70, 0), before=self.light_row)
        else:
            self.seg_frame.pack_forget()

    def add_seg(self):
        d = self.seg_dir_var.get().strip()
        if not d:
            self.status.set("先填/选动画目录名")
            return
        if self.seg_list.size() >= MAX_ANIM_SEGMENTS:
            self.status.set(f"每个动作最多 {MAX_ANIM_SEGMENTS} 段动画")
            return
        if ":" in d or len(d.encode("utf-8")) > 23:
            self.status.set("目录名不能包含冒号，最多 23 字节")
            return
        self.seg_list.insert("end", f"{d}:{self.seg_loop_var.get()}")
        self.apply_action_field()

    def del_seg(self):
        for i in self.seg_list.curselection()[::-1]:
            self.seg_list.delete(i)
        self.apply_action_field()

    def apply_action_field(self, *_):
        """动作Tab控件值 -> model (逐字段: 值为<默认>即删除该字段)"""
        t = self.trig
        if not t or getattr(self, "_syncing", False):
            return
        a = self.model["actions"].setdefault(t, {})
        raw = self.sound_var.get().strip()
        if not raw or raw == DEF:
            a.pop("sound", None)
        elif raw == MUTE:
            a["sound"] = None
        else:
            s = undisp(raw)
            if s.startswith("池:"):
                s = s[2:]
            a["sound"] = s
        mode = self.anim_var.get()
        if mode == DEF:
            a.pop("anim", None)
        elif mode == "stop":
            a["anim"] = None
        else:
            segs = list(self.seg_list.get(0, "end"))
            if segs:
                a["anim"] = segs
            else:
                a.pop("anim", None)
        led = undisp(self.led_var.get())
        if led in LEDS:
            a["led"] = led
        else:
            a.pop("led", None)
        fl = next((v for tt, v in FLASH_OPTS if tt == self.flash_var.get()), "__unset__")
        if fl == "__unset__":
            a.pop("flash", None)
        else:
            a["flash"] = fl
        nxt = undisp(self.next_var.get())
        if nxt in STATES:
            a["next"] = nxt
        else:
            a.pop("next", None)
        if not a:
            self.model["actions"].pop(t, None)
        self._seg_visible()
        # 仅改标记，重建并重新选中树会重置刚打开的空动画编辑器。
        mark = "● " if a else "   "
        self.tree.item(t, text=mark + dict(EVENTS)[t.split(".")[1]])
        self.status.set(f"{t} 已更新 (未保存)")

    def clear_trig(self):
        if self.trig:
            self.model["actions"].pop(self.trig, None)
            self.rebuild_tree(keep=self.trig)
            self._sync_action_tab()
            self.status.set(f"{self.trig} 恢复默认 (未保存)")

    # ---- 音效池 ----
    def refresh_pool_tab(self):
        self.pool_list.delete(0, "end")
        for name, files in self.model["pools"].items():
            self.pool_list.insert("end", f"{name}  ×{len(files)}")
        self.pool_file_combo["values"] = self.scan["wavs"]
        self.sound_box["values"] = (
            [DEF, MUTE] + [disp(s, SOUND_CN) for s in BUILTIN_SOUNDS]
            + [f"池:{p}" for p in self.model["pools"]] + self.scan["wavs"])
        self._show_pool_files()

    def on_pick_pool(self, _e=None):
        self._show_pool_files()

    def _pool_name(self):
        sel = self.pool_list.curselection()
        names = list(self.model["pools"])
        return names[sel[0]] if sel and sel[0] < len(names) else None

    def _select_pool(self, name):
        for i, t in enumerate(self.pool_list.get(0, "end")):
            if t.split("  ")[0] == name:
                self.pool_list.selection_clear(0, "end")
                self.pool_list.selection_set(i)
                self.pool_list.see(i)
                break
        self._show_pool_files()

    def _show_pool_files(self):
        self.pool_files.delete(0, "end")
        name = self._pool_name()
        if name:
            for f in self.model["pools"][name]:
                self.pool_files.insert("end", f)

    def add_pool(self):
        name = self.pool_name_var.get().strip()
        if not name:
            self.status.set("池名不能为空")
            return
        if name in self.model["pools"]:
            self.status.set(f"池 '{name}' 已存在")
            return
        self.model["pools"][name] = []
        self.pool_name_var.set("")
        self.refresh_pool_tab()
        self._select_pool(name)
        self.status.set(f"池 '{name}' 已建 (未保存)")

    def del_pool(self):
        name = self._pool_name()
        if name:
            del self.model["pools"][name]
            self.refresh_pool_tab()
            self.status.set(f"池 '{name}' 已删 (未保存)")

    def add_pool_file(self):
        name = self._pool_name()
        f = self.pool_file_var.get().strip()
        if not name:
            self.status.set("先在左侧选中一个池")
            return
        if f and f not in self.model["pools"][name]:
            if len(self.model["pools"][name]) >= MAX_SOUND_FILES:
                self.status.set(f"每个自定义音效池最多 {MAX_SOUND_FILES} 条")
                return
            if len(f.encode("utf-8")) > 19:
                self.status.set("文件名最多 19 字节，不含 .wav")
                return
            self.model["pools"][name].append(f)
        self.pool_file_var.set("")
        self.refresh_pool_tab()
        self._select_pool(name)
        self.status.set(f"池 '{name}' +{f} (未保存)")

    def del_pool_file(self):
        name = self._pool_name()
        if not name:
            return
        for i in self.pool_files.curselection()[::-1]:
            del self.model["pools"][name][i]
        self.refresh_pool_tab()
        self._select_pool(name)
        self.status.set(f"池 '{name}' 移除文件 (未保存)")

    # ---- 外观 ----
    def pick_color(self):
        _, hexv = colorchooser.askcolor("#" + (self.color_var.get() or "F0C24B"))
        if hexv:
            self.color_var.set(hexv.lstrip("#").upper())

    def _color_changed(self):
        v = self.color_var.get().strip().lstrip("#")
        self.model["color"] = v.upper() if v else None
        try:
            self.swatch.config(bg="#" + (v or "000000"))
        except tk.TclError:
            pass

    # ---- 保存/预览/推送 ----
    def _save_path(self):
        if self._pushing:
            self.status.set("请等待 USB 推送完成")
            return None
        if not self.role:
            self.status.set("先选择有效的干员目录")
            return None
        try:
            folder = role_directory(self.dir_var.get(), self.role["name"])
            if folder == self.role["folder"] and os.path.isdir(folder):
                return os.path.join(folder, "op.json")
        except (OSError, ValueError):
            pass
        self.status.set("角色目录已变更，请检查 TF 卡并刷新")
        return None

    def preview(self):
        self.preview_text.config(state="normal")
        self.preview_text.delete("1.0", "end")
        self.preview_text.insert("1.0", build_json(self.model))
        self.preview_text.config(state="disabled")
        self.status.set("已生成预览 (未保存)")

    def save(self):
        path = self._save_path()
        if not path:
            return
        self.apply_action_field()
        errors = firmware_errors(self.model)
        if errors:
            messagebox.showerror("配置超过固件限制", "\n".join(errors[:8]))
            return
        warns = reference_warnings(self.model, self.scan)
        if warns and not messagebox.askyesno(
                "保存前提醒", "\n".join(warns[:8]) + ("\n…" if len(warns) > 8 else "")
                + "\n\n仍要保存吗?"):
            return
        text = build_json(self.model)
        try:
            with staged_file(path) as temp:
                with open(temp, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(text)
        except OSError as e:
            messagebox.showerror("保存失败", str(e))
            return
        self._loaded_json = text
        self.preview()
        self.status.set(f"已保存 {path} — TF卡插回腰带重新上电生效")
        messagebox.showinfo("保存成功", f"{path}\n\nTF卡插回腰带重新上电即生效。")

    def delete_file(self):
        path = self._save_path()
        if path and os.path.isfile(path):
            if messagebox.askyesno("确认", f"删除\n{path}\n?\n(该干员恢复固件默认行为)"):
                os.remove(path)
                self.load_role()
                self.status.set("已删除, 恢复默认")

    def push(self):
        path = self._save_path()
        if not path:
            return
        self.apply_action_field()
        if not os.path.isfile(path) or self._loaded_json != build_json(self.model):
            messagebox.showinfo("需要保存", "请先保存 op.json，再推送到腰带。")
            return
        errors = firmware_errors(self.model)
        if errors:
            messagebox.showerror("配置超过固件限制", "\n".join(errors[:8]))
            return
        root, name = self.dir_var.get(), self.role["name"]
        port = self.com_var.get().strip() or None
        self._pushing = True
        self.status.set(f"正在通过 USB 推送 {name} 的 op.json，请勿拔线")
        result = queue.Queue()

        def work():
            try:
                from belt_usb import push_config_to_belt
                push_config_to_belt(root, name, port=port)
            except Exception as e:
                result.put(str(e) or repr(e))
            else:
                result.put(None)

        def poll():
            try:
                error = result.get_nowait()
            except queue.Empty:
                self.root.after(120, poll)
                return
            self._pushing = False
            if error:
                self.status.set(f"{name} 推送失败")
                messagebox.showerror("推送失败", error)
            else:
                self.status.set(f"{name} 的 op.json 已推送")

        threading.Thread(target=work, daemon=True).start()
        poll()


# ---------------- 入口 ----------------

def selftest(sdroot):
    """无头自测: 默认镜像 → 写临时文件 → 读回比对; 校验器烟测"""
    if sys.stdout is None:                       # --windowed exe 无控制台
        sys.stdout = open(os.devnull, "w")
    ok = True
    roles = parse_belt_cfg(sdroot)
    print("角色表:", [r[0] for r in roles])
    if not roles:
        print("!! 无角色, 中止")
        return 1
    name, dirname, _ = next((r for r in roles if r[0] == "SWIRE"), roles[0])
    folder = os.path.join(sdroot, dirname)
    scan = scan_role_folder(folder)
    print(f"[{name}] wav×{len(scan['wavs'])}  动画目录: {scan['anims']}")
    m = default_mirror_model(scan)
    with tempfile.TemporaryDirectory() as folder:
        tmp = os.path.join(folder, "op.json")
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(build_json(m))
        m2, err = load_opjson(tmp)
    if m2 is None:
        print("!! 读回失败:", err)
        return 1
    if m["actions"] == m2["actions"] and m["pools"] == m2["pools"]:
        print("往返一致 OK (", len(m2["actions"]), "个触发,", len(m2["pools"]), "个池 )")
    else:
        print("!! 模型往返不一致")
        ok = False
    here = (os.path.dirname(sys.executable) if getattr(sys, "frozen", False)
            else os.path.dirname(os.path.abspath(__file__)))
    ship = os.path.normpath(os.path.join(here, "..", "sd-card", dirname, "op.json"))
    if os.path.isfile(ship):
        ms, serr = load_opjson(ship)
        if ms is None:
            print("!! 随库示例解析失败:", serr)
            ok = False
        elif ms["actions"] == m["actions"]:
            print("与随库示例语义一致 OK")
        else:
            print("(示例与默认镜像存在字段级差异, 属正常——示例省略了取默认值的字段)")
    bad = new_model()
    bad["actions"]["standby.tap"] = {"sound": "不存在的音"}
    bad["actions"]["standby.scan"] = {"anim": ["不存在的目录:1"]}
    bad["actions"]["idle.tap"] = {"sound": "standby"}
    w = validate(bad, scan)
    if len(w) >= 3:
        print("校验器告警 OK:")
        for x in w[:3]:
            print("   -", x)
    else:
        print("!! 校验器没报出预期警告:", w)
        ok = False
    print("SELFTEST", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--selftest":
        sys.exit(selftest(sys.argv[2]))
    root = tk.Tk()
    sdroot = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else None
    App(root, sdroot)
    root.mainloop()


if __name__ == "__main__":
    main()
