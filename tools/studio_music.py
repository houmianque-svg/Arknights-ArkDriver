"""腰带工坊的音乐工作台和本地预听。"""
from __future__ import annotations

import os
import tempfile
import time
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import numpy as np

import stage_bgm as bgm
from belt_config import staged_file

BG = "#f2f4f8"
INK = "#202537"
MUTED = "#637087"
LINE = "#dfe3ec"
ACCENT = "#5945b5"
WAVE = "#202338"


def button(parent, text, command, primary=False, **kw):
    return ttk.Button(parent, text=text, command=command,
                      style="Primary.TButton" if primary else "TButton", **kw)


def white(parent, text="", *, fg=INK, font=None, **kw):
    return tk.Label(parent, text=text, bg="white", fg=fg, anchor="w",
                    font=font or ("Microsoft YaHei UI", -14), **kw)


def short(text, n):
    return text if len(text) <= n else text[:n-1] + "…"


class MusicPage:
    def __init__(self, host, frame):
        self.host = host
        self.root = host.root
        self.frame = frame
        self.session = None
        self.key = "home"
        self.setting = False
        self.error = ""
        self.pending = self.timer = None
        self.audio = None
        self.play_path = None
        self.position = 0.
        self.index = 0
        self._build()

    def _build(self):
        frame = self.frame
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=9, uniform="column")
        frame.columnconfigure(1, weight=12, uniform="column")
        left = tk.Frame(frame, bg="white", padx=17, pady=11)
        left.grid(column=0, row=0, sticky="nsew", padx=(0, 6))
        right = tk.Frame(frame, bg="white", padx=20, pady=11)
        right.grid(column=1, row=0, sticky="nsew", padx=(6, 0))
        head = tk.Frame(left, bg="white")
        head.pack(fill="x", pady=(0, 9))
        white(head, "演出顺序", font=("Microsoft YaHei UI", -18, "bold")).pack(side="left")
        white(head, "双击试听", fg=MUTED).pack(side="right")
        bottom = tk.Frame(left, bg="white")
        bottom.pack(side="bottom", fill="x", pady=(9, 0))
        rules = self.host.rules
        ttk.Checkbutton(bottom, text="等待时循环播放", variable=rules.loop_music,
                        command=rules._apply_music, style="White.TCheckbutton").pack(anchor="w")
        self.home = ttk.Checkbutton(bottom, text="开机和解除后播放本角色的空闲音乐",
                                    variable=rules.home_music, command=rules._apply_music,
                                    style="White.TCheckbutton")
        self.home.pack(anchor="w", pady=(3, 0))
        self.budget = white(bottom, "", fg=MUTED, font=("Microsoft YaHei UI", -13))
        self.budget.pack(fill="x", pady=(7, 0))
        treeframe = tk.Frame(left, bg="white")
        treeframe.pack(fill="both", expand=True)
        self.table = ttk.Treeview(treeframe, columns=("stage", "type", "time", "edit"),
                                  show="headings", selectmode="browse", height=10,
                                  style="Music.Treeview")
        for name, title, width, align in (("stage", "阶段", 141, "w"), ("type", "模式", 54, "center"),
                                           ("time", "时长", 68, "center"), ("edit", "配乐", 97, "w")):
            self.table.heading(name, text=title, anchor=align)
            self.table.column(name, width=width, minwidth=width-10, anchor=align,
                              stretch=name in ("stage", "edit"))
        self.scroll = ttk.Scrollbar(treeframe, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=self._scroll)
        treeframe.columnconfigure(0, weight=1)
        treeframe.rowconfigure(0, weight=1)
        self.table.grid(row=0, column=0, sticky="nsew")
        treeframe.bind("<Configure>", self.resize_table)
        self.table.tag_configure("odd", background="#f8f9fc")
        self.table.tag_configure("off", foreground="#8490a5")
        self.table.tag_configure("dirty", foreground=ACCENT, font=("Microsoft YaHei UI", -14, "bold"))
        self.table.bind("<<TreeviewSelect>>", self._pick)
        self.table.bind("<Double-1>", lambda e: self.play())
        self.table.bind("<Return>", lambda e: self.play())
        self.head = tk.Frame(right, bg="white")
        self.head.pack(fill="x")
        self.title = white(self.head, "阶段配乐", font=("Microsoft YaHei UI", -23, "bold"))
        self.title.pack(side="left")
        self.active = tk.BooleanVar(value=True)
        self.enabled = ttk.Checkbutton(self.head, text="启用本段配乐", variable=self.active,
                                       style="White.TCheckbutton", command=self.change)
        self.enabled.pack(side="right")
        self.hint = white(right, "请打开含 belt.cfg 的素材目录", fg=MUTED)
        self.hint.pack(anchor="w", pady=(1, 7))
        bar = tk.Frame(right, bg="white")
        bar.pack(fill="x")
        self.source = white(bar, "未选择", fg=ACCENT, font=("Microsoft YaHei UI", -14, "bold"))
        self.source.pack(side="left", fill="x", expand=True)
        button(bar, "恢复原配乐", self.reset).pack(side="right")
        button(bar, "选择音乐…", self.choose, True).pack(side="right", padx=(5, 7))
        self.wave = tk.Canvas(right, bg=WAVE, height=25, width=160, highlightthickness=0,
                              cursor="hand2")
        self.wave.pack(fill="both", expand=True, pady=(8, 6))
        self.wave.bind("<Configure>", lambda e: self.draw())
        self.wave.bind("<Button-1>", self.seek)
        line = tk.Frame(right, bg="white")
        line.pack(fill="x", pady=(1, 5))
        button(line, "试听本段", self.play, True).pack(side="left")
        self.solo = button(line, "只听配乐", lambda: self.play(solo=True))
        self.solo.pack(side="left", padx=6)
        button(line, "停止", self.stop).pack(side="left")
        self.clock = white(line, "0.00 / 0.00 s", fg=MUTED, font=("Consolas", -14))
        self.clock.pack(side="right")
        ttk.Separator(right).pack(fill="x", pady=(4, 7))
        gain = tk.Frame(right, bg="white")
        gain.pack(fill="x", pady=(0, 7))
        white(gain, "配乐音量").pack(side="left")
        self.level = tk.DoubleVar()
        self.gain = tk.StringVar()
        self.slider = ttk.Scale(gain, variable=self.level, from_=0, to=150, command=self.slide,
                                style="Music.Horizontal.TScale")
        self.slider.pack(side="left", fill="x", expand=True, padx=13)
        self.gain_box = ttk.Spinbox(gain, from_=0, to=150, increment=1, width=5, textvariable=self.gain)
        self.gain_box.pack(side="left")
        white(gain, " %", fg=MUTED).pack(side="left")
        times = tk.Frame(right, bg="white")
        times.pack(fill="x", pady=(0, 8))
        self.start = tk.StringVar()
        self.length = tk.StringVar()
        white(times, "音乐起点").pack(side="left")
        self.start_box = ttk.Spinbox(times, from_=0, to=99999, increment=.1, width=8,
                                     textvariable=self.start)
        self.start_box.pack(side="left", padx=(11, 4))
        white(times, "秒", fg=MUTED).pack(side="left")
        self.duration = tk.Frame(times, bg="white")
        self.duration.pack(side="right")
        white(self.duration, "循环时长").pack(side="left")
        self.length_box = ttk.Spinbox(self.duration, from_=0, to=30, increment=.1, width=7,
                                      textvariable=self.length)
        self.length_box.pack(side="left", padx=(8, 4))
        white(self.duration, "秒", fg=MUTED).pack(side="left")
        self.file_line = tk.Frame(right, bg="white")
        self.file_line.pack(fill="x", pady=(0, 4))
        self.slot = white(self.file_line, "", fg=MUTED, font=("Consolas", -14))
        self.slot.pack(side="left")
        self.variants = ttk.Combobox(self.file_line, width=18, state="readonly")
        self.variants.bind("<<ComboboxSelected>>", self.variant)
        self.desc = white(right, "", fg=MUTED, justify="left", height=2, wraplength=470,
                          font=("Microsoft YaHei UI", -13))
        self.desc.pack(fill="x")
        right.bind("<Configure>", lambda e: self.desc.config(wraplength=max(350, e.width-47)))
        line = tk.Frame(right, bg="white")
        line.pack(fill="x", pady=(5, 0))
        button(line, "全流程试听", lambda: self.play(full=True)).pack(side="left")
        button(line, "导出试听 WAV", self.export).pack(side="left", padx=7)
        self.draft = white(line, "", fg=ACCENT)
        self.draft.pack(side="right")
        for var in (self.start, self.length, self.gain):
            var.trace_add("write", self.change)

    def resize_table(self, event):
        # 保证常见的 1366×768 屏幕也能看到十行。
        height = min(50, max(22, (event.height-37)//10))
        if getattr(self, "_rowheight", 0) != height:
            self._rowheight = height
            ttk.Style(self.root).configure("Music.Treeview", rowheight=height)

    def _scroll(self, first, last):
        if float(first) <= 0 and float(last) >= 1:
            self.scroll.grid_remove()
        elif not self.scroll.winfo_ismapped():
            self.scroll.grid(row=0, column=1, sticky="ns")
        self.scroll.set(first, last)

    def attach(self, session):
        self.stop()
        self.session = session
        self.error = ""
        self.audio = None
        self.index = 0
        if not session:
            self.table.delete(*self.table.get_children())
            self.title.config(text="阶段配乐")
            self.source.config(text="未选择")
            self.hint.config(text="请打开含 belt.cfg 的素材目录")
            self.slot.config(text="")
            self.variants.pack_forget()
            self.desc.config(text="")
            self.budget.config(text="")
            self.draw()
            return
        self.refresh()
        self.table.selection_set(self.key)
        self.table.see(self.key)
        self.load()

    def refresh(self):
        if not self.session:
            return
        ss = self.session
        extra = ss.model["extra"]
        loops = extra.get("loopBgm", False)
        self.home.configure(state="normal" if loops else "disabled")
        for i, s in enumerate(bgm.STAGES, 1):
            key = s.key
            edit = ss.edits[key]
            try:
                name, duration, split = ss.describe(key)
                if s.loop and edit.length:
                    duration = edit.length
                if edit.source and not duration:
                    duration = s.seconds
                state = ("已换曲" if edit.source else "原配乐" if split else
                         "可添加" if name else "行为静音")
                if not edit.enabled or not edit.gain:
                    state = "关闭"
                elif edit.gain != 100 or edit.start or edit.length:
                    state = "已换曲" if edit.source else "已调整"
                if s.loop and (not loops or (key == "home" and not extra.get("homeBgm", extra.get("camera")))):
                    state = "未开启"
            except (ValueError, OSError):
                duration, state = 0., "需检查"
            dirty = ss.changed(key)
            tags = (["odd"] if i % 2 == 0 else []) + (
                ["dirty"] if dirty else ["off"] if state in ("关闭", "未开启", "行为静音") else [])
            values = (f" {i:02d}   {s.name}", "循环" if s.loop else "动作",
                      f"{duration:.2f}s" if duration else "—", ("• " if dirty else "  ") + state)
            if self.table.exists(key):
                self.table.item(key, values=values, tags=tags)
            else:
                self.table.insert("", "end", iid=key, values=values, tags=tags)
        size = sum(v[0] for v in ss.sizes.values())/1048576
        self.budget.configure(text=f"已保存音频  {len(ss.sizes)} 个  ·  {size:.2f} MiB" +
                              ("   建议缩短循环，减轻缓存压力" if size > 5 else ""),
                              fg="#985c25" if size > 5 else MUTED)
        self.draft.config(text="尚未保存" if ss.dirty() else "")

    def _pick(self, _event):
        sel = self.table.selection()
        if not self.session or not sel or sel[0] == self.key:
            return
        if self.error:
            self.table.selection_set(self.key)
            self.host.status.set(self.error)
            return
        self.stop()
        self.key, self.index = sel[0], 0
        self.load()

    def variant(self, _event):
        self.stop()
        self.index = max(0, self.variants.current())
        self.load()

    def load(self):
        if not self.session:
            return
        if self.pending:
            self.root.after_cancel(self.pending)
            self.pending = None
        self.error = ""
        self.position = 0.
        self.setting = True
        key = self.key
        stage = bgm.BY_KEY[key]
        item = self.session.edits[key]
        self.title.config(text=stage.name)
        self.hint.config(text=stage.event)
        self.level.set(item.gain)
        self.gain.set(str(item.gain))
        self.active.set(item.enabled)
        self.start.set(f"{item.start:g}")
        self.length.set(f"{item.length:g}")
        self.setting = False
        self.variants.pack_forget()
        self.duration.pack_forget()
        self.audio = None
        try:
            names = self.session.names(key)
            if self.index >= len(names):
                self.index = 0
            name, seconds, split = self.session.describe(key, self.index)
            if stage.loop:
                self.duration.pack(side="right")
            self.slot.config(text=(name + ".wav" if name else "此动作静音") +
                             (f"   × {len(names)}" if len(names)>1 else ""))
            if len(names)>1:
                self.variants["values"] = [n+".wav" for n in names]
                self.variants.current(self.index)
                self.variants.pack(side="right")
            self.source.config(text=short(item.label or ("原配乐" if split else "尚未选择音乐"), 21))
            if stage.loop:
                desc = ("时长填 0 自动匹配，短曲会循环补齐。试听播放两轮。"
                        + ("建议只为一位角色开启空闲音乐。" if key == "home"
                           else "可用起点和时长截取乐句。"))
            elif split:
                desc = "已识别原声和音效分轨。更换或关闭配乐都会保留它们，时长与原动作一致。"
            elif seconds:
                desc = "现有音频作为原声保留。如果已经混有音乐，请先在「语音与音效」中换入干净原声。"
            else:
                desc = ("还没有原声，选曲后将生成纯音乐。" if name else
                        "请先在「行为配置」中给此动作指定音效。")
            if len(names)>1:
                desc = "本段会应用到池内全部文件。可切换试听条目。" + ("未分轨的原音频会保留。" if not split else "")
            self.desc.config(text=desc)
            enabled = "normal" if item.source or split else "disabled"
            for w in (self.gain_box, self.start_box, self.length_box, self.slider, self.enabled):
                w.configure(state=enabled)
            self.update_wave()
        except Exception as exc:
            self.host.status.set(str(exc))
            self.slot.config(text="")
            self.source.config(text="素材需要检查")
            self.desc.config(text=str(exc))
            self.draw()

    def slide(self, value):
        if not self.setting:
            self.gain.set(str(round(float(value))))

    def change(self, *_):
        if self.setting or not self.session:
            return
        self.stop()
        try:
            item = replace(self.session.edits[self.key], gain=int(self.gain.get()),
                           enabled=self.active.get(), start=float(self.start.get() or 0),
                           length=float(self.length.get() or 0)).check()
        except ValueError:
            self.error = "请检查音量（0–150%）、起点及循环时长（0 为自动，或 0.25–30 秒）"
            self.host.status.set(self.error)
            return
        self.level.set(item.gain)
        self.session.edits[self.key] = item
        self.error = ""
        self.draft.config(text="尚未保存")
        if self.pending:
            self.root.after_cancel(self.pending)
        self.pending = self.root.after(130, self.update_wave)

    def update_wave(self):
        self.pending = None
        if not self.session:
            return
        try:
            self.audio = self.session.render(self.key, self.index) if self.session.names(self.key) else None
            self.solo.configure(state="normal" if self.audio and self.audio.music is not None else "disabled")
            self.position = 0.
            self.refresh()
            if self.session.dirty():
                self.host.status.set("试听使用当前设置，点击「保存更改」写入所选目录")
        except Exception as exc:
            self.audio = None
            self.host.status.set(str(exc))
        self.draw()

    def choose(self):
        if not self.session or self.host._busy:
            return
        path = filedialog.askopenfilename(title="为「" + bgm.BY_KEY[self.key].name + "」选择配乐",
                                          filetypes=[("音乐文件", "*.wav *.mp3 *.flac *.ogg")])
        if path:
            self.choose_path(path)

    def choose_path(self, path):
        self.stop()
        try:
            seconds = self.session.assign(self.key, path)
        except Exception as exc:
            messagebox.showerror("无法选择音乐", str(exc))
            return
        self.host.rules.sync_loops()
        self.load()
        self.host.status.set(f"已选择 {Path(path).name}  ·  全长 {seconds:.2f} 秒  ·  点击「保存更改」生效")

    def reset(self):
        if not self.session or self.host._busy:
            return
        self.stop()
        self.session.edits[self.key] = bgm.Edit()
        self.load()
        self.host.status.set("已恢复本段原配乐，点击「保存更改」写入")

    def draw(self):
        c = self.wave
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        if w < 20 or h < 25:
            return
        if not self.audio or not np.any(self.audio.mix):
            c.create_text(w/2, h/2, text="暂无声音", fill="#b7bbd8", font=("Microsoft YaHei UI", -14))
            self.clock.config(text="0.00 / 0.00 s")
            return
        center = h/2
        for n in range(1, 8):
            c.create_line(w*n/8, 0, w*n/8, h, fill="#30354f")
        c.create_line(0, center, w, center, fill="#666c8d")
        samples = self.audio.mix
        bins = min(len(samples), max(1, (w-20)//3))
        groups = np.arange(bins)*len(samples)//bins
        peak = max(200., float(np.max(np.abs(samples))))
        for layer, color in ((samples, "#b9b6f7"), (self.audio.music, "#7ce0cc")):
            if layer is None:
                continue
            heights = np.minimum(1., np.maximum.reduceat(np.abs(layer), groups)/peak)*(center-12)
            for i, height in enumerate(heights):
                x = 10 + i * (w-20)/bins
                c.create_line(x, center-height, x, center+height+1, fill=color, width=2)
        self.cursor(self.position)

    def cursor(self, seconds):
        if not self.audio:
            return
        self.position = max(0., min(seconds, self.audio.seconds))
        self.wave.delete("cursor")
        x = 10 + (self.wave.winfo_width()-20) * self.position/self.audio.seconds
        self.wave.create_line(x, 0, x, self.wave.winfo_height(), fill="#f4f5ff", width=2, tags="cursor")
        self.clock.config(text=f"{self.position:.2f} / {self.audio.seconds:.2f} s")

    def seek(self, event):
        if not self.audio:
            return
        play = self.timer is not None
        self.stop()
        self.cursor(max(0., min(.999, (event.x-10)/max(1, self.wave.winfo_width()-20))) * self.audio.seconds)
        if play:
            self.play(solo=self.last_solo)

    def stop(self):
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer = None
        if self.play_path:
            import winsound
            winsound.PlaySound(None, 0)
            try:
                os.unlink(self.play_path)
            except OSError:
                pass
            self.play_path = None
        self.cursor(0.)

    def play(self, solo=False, full=False):
        if not self.session or self.error:
            return
        import winsound
        rounds = 2 if not full and bgm.BY_KEY[self.key].loop else 1
        pos = self.position if not self.timer and not full else 0.
        self.stop()
        if self.pending:
            self.root.after_cancel(self.pending)
            self.update_wave()
        try:
            if full:
                item, cues = bgm.preview(self.session)
                audio = item.wav()
            else:
                item = self.session.render(self.key, self.index)
                if solo and item.music is None:
                    raise ValueError("本段没有独立配乐")
                data = item.music if solo else item.mix
                if not np.any(data):
                    self.host.status.set("此段当前没有声音")
                    return
                start = min(len(data)-1, round(pos*item.rate))
                audio = bgm.encode(np.tile(data, rounds)[start:], item.rate)
            with tempfile.NamedTemporaryFile(suffix=".wav", prefix="belt-", delete=False) as f:
                self.play_path = f.name
                f.write(audio)
            winsound.PlaySound(self.play_path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except Exception as exc:
            self.stop()
            messagebox.showerror("无法试听", str(exc))
            return
        self.last_solo = solo
        begin = time.monotonic()
        if not full:
            self.host.status.set("正在试听  ·  " + bgm.BY_KEY[self.key].name +
                                 ("  ·  仅配乐" if solo else "  ·  本段混音"))
        def tick():
            seconds = time.monotonic() - begin + pos
            if seconds >= rounds * item.seconds:
                self.stop()
                self.host.status.set("试听结束")
                return
            if full:
                current = next(k for k, at in reversed(cues) if at <= seconds)
                self.host.status.set(f"全流程试听  ·  {bgm.BY_KEY[current].name}   {seconds:.1f} / {item.seconds:.1f} 秒")
            else:
                self.cursor(seconds % item.seconds)
            self.timer = self.root.after(40, tick)
        tick()

    def export(self):
        if not self.session or self.error:
            return
        path = filedialog.asksaveasfilename(title="保存整套流程的混音试听",
                                            initialfile=f"{self.host.role}_全流程试听.wav",
                                            defaultextension=".wav", filetypes=[("WAV", "*.wav")])
        if not path:
            return
        try:
            if Path(path).resolve().is_relative_to(self.session.folder):
                raise ValueError("请选择角色目录以外的位置，以免将试听文件同步到腰带")
            data, _ = bgm.preview(self.session)
            with staged_file(path) as temp:
                Path(temp).write_bytes(data.wav())
            self.host.status.set("已导出全流程试听  ·  " + path)
        except Exception as exc:
            messagebox.showerror("无法导出", str(exc))
