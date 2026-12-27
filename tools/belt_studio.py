"""方舟驱动器 · ARK DRIVER · Windows 统一素材、行为和音乐编辑器。"""
from __future__ import annotations

import argparse
import os
import queue
import shutil
import sys
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from PIL import Image, ImageDraw, ImageTk

import asset_studio as assets
import belt_usb
import op_configurator as op
import stage_bgm as bgm
from belt_config import parse_belt_cfg, role_directory
from studio_music import ACCENT, BG, INK, LINE, MUTED, MusicPage, button, short

VERSION = "1.0.2"
CREDITS = "青岛雀食二次元主题餐厅 × 苏牧之丶 · 联合研发"
NAME = "腰带工坊"
FONT = "Microsoft YaHei UI"
TUTORIAL = "腰带工坊使用教程.html"


def tutorial_path():
    if getattr(sys, "frozen", False):
        roots = (Path(sys.executable).parent, Path(sys._MEIPASS))
    else:
        roots = (Path(__file__).resolve().parents[1]/"docs",)
    return next((folder/TUTORIAL for folder in roots if (folder/TUTORIAL).is_file()), None)


def studio_icon():
    icon = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    draw = ImageDraw.Draw(icon)
    draw.rounded_rectangle((1, 1, 254, 254), radius=52, fill="#202338")
    for x, y in ((29, 69), (91, 39), (153, 69)):
        draw.polygon([(x, 204), (x+33, y), (x+72, y), (x+39, 204)],
                     fill="#8adacb" if x == 91 else "#c6bafb")
    return icon


def style_ui(root):
    root.configure(bg=BG)
    t = ttk.Style(root)
    t.theme_use("clam")
    t.configure(".", background=BG, foreground=INK, font=(FONT, -14), bordercolor=LINE,
                lightcolor=LINE, darkcolor=LINE, focuscolor=BG, selectbackground=ACCENT)
    root.option_add("*Font", (FONT, -14))
    root.option_add("*Listbox.background", "white")
    root.option_add("*Listbox.foreground", INK)
    root.option_add("*Listbox.selectBackground", "#e9e5fa")
    root.option_add("*Listbox.selectForeground", ACCENT)
    root.option_add("*Listbox.selectBorderWidth", 3)
    root.option_add("*Listbox.highlightThickness", 0)
    root.option_add("*Listbox.borderWidth", 0)
    root.option_add("*Listbox.exportSelection", False)
    t.configure("TButton", background="white", foreground=INK, width=0, padding=(12, 6),
                relief="flat", borderwidth=1, focusthickness=0)
    t.map("TButton", background=[("pressed", "#e6e3f4"), ("active", "#f4f2ff")],
          foreground=[("disabled", "#929aaa")], bordercolor=[("active", "#beb4ef")])
    t.configure("Primary.TButton", background=ACCENT, foreground="white", bordercolor=ACCENT,
                lightcolor=ACCENT, darkcolor=ACCENT, font=(FONT, -14, "bold"))
    t.map("Primary.TButton", background=[("pressed", "#423887"), ("active", "#705acb")],
          bordercolor=[("active", "#705acb")])
    t.configure("TNotebook", tabmargins=0, borderwidth=0, background=BG)
    t.configure("TNotebook.Tab", padding=(16, 7), background=BG, foreground=MUTED,
                borderwidth=0, font=(FONT, -14))
    t.map("TNotebook.Tab", padding=[("selected", (16, 7))], background=[("selected", "white"), ("active", "#e7e8f2")],
          foreground=[("selected", ACCENT)])
    t.configure("Main.TNotebook.Tab", padding=(20, 8), font=(FONT, -15, "bold"))
    t.map("Main.TNotebook.Tab", padding=[("selected", (20, 8))], background=[("selected", "white"), ("active", "#e7e8f2")],
          foreground=[("selected", ACCENT)])
    t.configure("Treeview", font=(FONT, -14), background="white", fieldbackground="white",
                rowheight=27, borderwidth=0)
    t.map("Treeview", background=[("selected", "#e9e6fa")], foreground=[("selected", ACCENT)])
    t.configure("Music.Treeview", rowheight=36)
    t.configure("Treeview.Heading", font=(FONT, -13, "bold"), foreground=MUTED,
                background="#f2f4f8", padding=(5, 6), relief="flat", borderwidth=0)
    t.configure("TCombobox", padding=(5, 5), arrowsize=14)
    t.map("TCombobox", fieldbackground=[("readonly", "white")],
          selectbackground=[("readonly", "white")], selectforeground=[("readonly", INK)])
    t.configure("TEntry", padding=(5, 5))
    t.configure("TSpinbox", padding=(5, 4), arrowsize=14)
    t.configure("White.TCheckbutton", background="white", padding=0)
    t.map("White.TCheckbutton", background=[("active", "white")])
    t.configure("Music.Horizontal.TScale", background=ACCENT, troughcolor="#edeaf8",
                lightcolor=ACCENT, darkcolor=ACCENT, bordercolor="#eeeafa", sliderlength=15)
    t.configure("TLabelFrame.Label", font=(FONT, -14, "bold"), foreground=INK)
    t.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor="white")


class Rules(op.App):
    def __init__(self, host, parent):
        self.host = host
        self.root, self.status = host.root, host.status
        self.dir_var = host.dir_var
        self.role, self.trig, self._pushing = None, None, False
        self.model, self.scan = op.new_model(), {"wavs": [], "anims": []}
        self._build_editor(parent)
        self.tree.column("#0", width=220)
        self.tab_json = ttk.Frame(self.editor_tabs, padding=10)
        self.editor_tabs.add(self.tab_json, text=" 配置预览 ")
        row = ttk.Frame(self.tab_json)
        row.pack(fill="x", pady=(0, 8))
        button(row, "刷新预览", self.preview).pack(side="left")
        button(row, "恢复固件默认行为", host.delete_config).pack(side="right")
        self.preview_text = tk.Text(self.tab_json, height=8, width=24, font=("Consolas", -14),
                                    bg="white", relief="flat", padx=12, pady=8, state="disabled")
        self.preview_text.pack(fill="both", expand=True)
        self.editor_tabs.bind("<<NotebookTabChanged>>", self.show_preview)
        self.sound_box.bind("<KeyRelease>", self.sound_typed)
        self.camera = tk.BooleanVar()
        ttk.Checkbutton(self.tab_look, variable=self.camera, command=self._camera,
                        text="实拍模式（隐藏屏幕上的调试信息）").pack(anchor="w")
        self.advanced = tk.BooleanVar()
        ttk.Checkbutton(self.tab_look, variable=self.advanced, command=self.show_reserved,
                        text="在编辑器中显示预留按键").pack(anchor="w", pady=3)
        self._reset_tabs()

    def show_reserved(self):
        if self.role:
            self.rebuild_tree(self.trig if self.trig and ".btn" not in self.trig else "standby.scan")
            self.on_pick()
        self.host.fixed_options()

    def rebuild_tree(self, keep=None):
        super().rebuild_tree(keep)
        if not self.advanced.get():
            for trig in op.TRIGGERS:
                if ".btn" in trig:
                    self.tree.delete(trig)

    def _sync_action_tab_inner(self):
        super()._sync_action_tab_inner()
        if not self.advanced.get():
            self.sound_box["values"] = [v for v in self.sound_box["values"]
                                        if not v.startswith(("attackA", "attackB", "attackC"))]

    def show_preview(self, _event=None):
        if self.editor_tabs.select() == str(self.tab_json):
            self.preview()

    def sound_typed(self, _event):
        if not self._syncing:
            self.apply_action_field()

    def _camera(self):
        self.model["extra"]["camera"] = self.camera.get()
        self.sync_loops()

    def attach(self, session):
        keep = self.trig if self.role and self.role["name"] == self.host.role else None
        self.role = None
        self.model, self.scan = op.new_model(), {"wavs": [], "anims": []}
        self.tree.delete(*self.tree.get_children())
        if session:
            self.model = session.model
            self.role = {"name": self.host.role, "folder": self.host._loaded_dir,
                         "dirname": session.folder.name}
            self.scan = op.scan_role_folder(session.folder)
        self._reset_tabs()
        self.camera.set(bool(self.model["extra"].get("camera")))
        if self.role:
            self.rebuild_tree(keep or "standby.scan")
            self.on_pick()
        self.show_preview()

    def sync_loops(self):
        extra = self.model["extra"]
        self.loop_music.set(extra.get("loopBgm") is True)
        self.home_music.set(extra.get("homeBgm", extra.get("camera")) is True)
        self.home_check.config(state="normal" if self.loop_music.get() else "disabled")
        self.host.music.refresh()

    def _apply_music(self):
        super()._apply_music()
        self.host.music.refresh()
        self.status.set("已调整循环播放，点击「保存更改」写入")

    def preview(self):
        self.preview_text.config(state="normal")
        self.preview_text.delete("1.0", "end")
        self.preview_text.insert("1.0", bgm.config_bytes(self.model).decode("utf8"))
        self.preview_text.config(state="disabled")


class Studio(assets.App):
    def __init__(self, root, sdroot):
        self.root = root
        self.sdroot = str(Path(sdroot).resolve())
        self.role, self.session, self._preview_ref = None, None, None
        self._busy = False
        self.status = tk.StringVar(value="请打开含 belt.cfg 的目录")
        self.dir_var = tk.StringVar(value=self.sdroot)
        self.role_var = tk.StringVar()
        self.role_info = tk.StringVar()
        self.com_var = tk.StringVar()
        self.mode = tk.StringVar(value="audio")
        self.include_table = tk.BooleanVar(value=False)
        style_ui(root)
        self.icon = ImageTk.PhotoImage(studio_icon().resize((64, 64), Image.Resampling.LANCZOS))
        root.iconphoto(True, self.icon)
        root.title(f"方舟驱动器 · ARK DRIVER  /  {NAME}  ·  {CREDITS}")
        root.geometry(f"{min(1160, root.winfo_screenwidth()-36)}x{min(790, root.winfo_screenheight()-80)}")
        root.minsize(970, 650)
        self._build()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.bind("<Control-s>", lambda e: self.save())
        self.root.bind("<Escape>", lambda e: self.stop_audio())
        self.root.bind("<F1>", lambda e: self.help())
        self.root.bind("<F2>", lambda e: self.about())
        self.refresh_roles()

    def _build(self):
        header = tk.Frame(self.root, bg="#202338", padx=22, pady=9)
        header.pack(fill="x")
        logo = tk.Canvas(header, bg="#202338", highlightthickness=0, width=33, height=32)
        logo.pack(side="left", padx=(0, 11))
        for x, y in ((1, 8), (11, 3), (21, 8)):
            logo.create_polygon(x, 29, x+5, y, x+11, y, x+6, 29,
                                fill="#8adacb" if x == 11 else "#c6bafb")
        tk.Label(header, text=NAME, font=(FONT, -21, "bold"), bg="#202338", fg="white").pack(side="left")
        tk.Label(header, text=f"  /  {VERSION}", font=("Consolas", -14),
                 fg="#b5b9d4", bg="#202338").pack(side="left", pady=(4, 0))
        tk.Button(header, text="使用教程   F1", command=self.help, font=(FONT, -13),
                  bg="#363b55", fg="white", relief="flat", bd=0, padx=13, pady=4,
                  activebackground="#4b5272", activeforeground="white", cursor="hand2").pack(side="right", padx=(18, 0))
        tk.Button(header, text=CREDITS + "    F2", command=self.about, font=(FONT, -13),
                  fg="#d6d8eb", bg="#202338", bd=0, relief="flat", cursor="hand2",
                  activebackground="#363b55", activeforeground="white").pack(side="right")
        top = ttk.Frame(self.root, padding=(20, 9, 20, 6))
        top.pack(fill="x")
        button(top, "USB 同步", self.open_usb).pack(side="right")
        button(top, "保存更改", self.save, True).pack(side="right", padx=(8, 8))
        ttk.Label(top, text="角色", foreground=MUTED).pack(side="left", padx=(0, 7))
        self.role_box = ttk.Combobox(top, textvariable=self.role_var, width=16, state="readonly")
        self.role_box.pack(side="left")
        self.role_box.bind("<<ComboboxSelected>>", self.switch)
        button(top, "新建角色", self.make_role).pack(side="left", padx=(8, 6))
        button(top, "选择目录", self.browse).pack(side="left")
        button(top, "打开文件夹", self.open_role_dir).pack(side="left", padx=6)
        button(top, "重新载入", self.reload).pack(side="left")
        ttk.Label(top, textvariable=self.role_info, foreground=MUTED).pack(side="left", padx=10)
        foot = ttk.Frame(self.root, padding=(20, 5, 20, 6))
        foot.pack(side="bottom", fill="x")
        ttk.Label(foot, textvariable=self.status, foreground=ACCENT).pack(side="left", fill="x", expand=True)
        self.folder_label = ttk.Label(foot, text="", foreground=MUTED, font=(FONT, -12))
        self.folder_label.pack(side="right")
        self.tabs = ttk.Notebook(self.root, style="Main.TNotebook")
        self.tabs.pack(fill="both", expand=True, padx=18, pady=(4, 0))
        self.tab_music, self.tab_aud, self.tab_anim, self.tab_rule, self.tab_chk = [
            ttk.Frame(self.tabs, padding=(0, 8, 0, 0)) for i in range(5)]
        for page, title in ((self.tab_music, "阶段配乐"), (self.tab_aud, "语音与音效"),
                            (self.tab_anim, "动画素材"), (self.tab_rule, "行为配置"),
                            (self.tab_chk, "素材检查")):
            self.tabs.add(page, text=title)
        self.rules = Rules(self, self.tab_rule)
        self.music = MusicPage(self, self.tab_music)
        for page in (self.tab_aud, self.tab_anim):
            ttk.Label(page, text="此页的素材操作会直接写入当前角色目录。阶段配乐和行为设置请用顶部「保存更改」。",
                      foreground=ACCENT).pack(anchor="w", pady=(0, 8))
        self._build_audio()
        self.fixed_options()
        self.pool_var.set(f"confirm  ({assets.AUDIO_HINT['confirm']})")
        self.aud_list.configure(selectmode="extended", height=5)
        self.aud_list.bind("<Double-1>", lambda e: self.aud_play())
        self._build_anim()
        self.anim_log.configure(height=3)
        self.preview.configure(bg="#202338", width=24, height=7)
        self._build_check()
        self.chk_text.configure(height=5, font=(FONT, -14), relief="flat", padx=17, pady=12, spacing1=3)
        self.tabs.bind("<<NotebookTabChanged>>", self.tab_changed)

    def about(self):
        win = getattr(self, "_credits", None)
        if win and win.winfo_exists():
            win.lift()
            return win
        win = self._credits = tk.Toplevel(self.root)
        win.title(f"方舟驱动器 · {NAME} {VERSION}  ·  联合研发与使用许可")
        win.transient(self.root)
        win.configure(bg="#202338")
        tk.Label(win, text=CREDITS, font=(FONT, -18, "bold"), fg="white",
                 bg="#202338").pack(pady=18, padx=22)
        bottom = ttk.Frame(win, padding=(16, 10))
        bottom.pack(side="bottom", fill="x")
        def copy():
            self.root.clipboard_clear()
            self.root.clipboard_append(CREDITS)
            copy_btn.configure(text="已复制")
        copy_btn = ttk.Button(bottom, text="复制署名", command=copy)
        copy_btn.pack(side="left")
        ttk.Button(bottom, text="关闭", command=win.destroy).pack(side="right")
        scroll = ttk.Scrollbar(win)
        scroll.pack(side="right", fill="y")
        body = tk.Text(win, width=73, height=19, font=(FONT, -15), wrap="char",
                       padx=20, pady=12, spacing2=4, relief="flat", yscrollcommand=scroll.set)
        scroll.configure(command=body.yview)
        body.pack(fill="both", expand=True)
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
        try:
            terms = (base / "LICENSE").read_text("utf-8-sig")
        except OSError:
            terms = "允许修改、分享和销售。请保留原项目署名，不冒充原创。带屏腰带须保留开机署名。第三方素材另计。"
        body.insert("1.0", terms)
        body.configure(state="disabled")
        win.bind("<Escape>", lambda e: win.destroy())
        return win

    def help(self):
        path = tutorial_path()
        if path:
            try:
                os.startfile(str(path))
                return
            except OSError as exc:
                self.status.set(str(exc))
        messagebox.showinfo("使用教程", "请选择含 belt.cfg 的素材目录，在「阶段配乐」中选择一个阶段，"
                            "选择音乐，试听后保存。连接腰带后可点「USB 同步」传入音频和配置。")

    def fixed_options(self):
        slots = assets.FIXED_SLOTS if self.rules.advanced.get() else assets.FIXED_SLOTS[:3]
        self.fix_combo.configure(values=[f"{s}  ({assets.AUDIO_HINT[s]})" for s in slots])
        self.fix_combo.current(0)

    def tab_changed(self, _event):
        page = self.tabs.select()
        self.stop_audio()
        if not self.session:
            return
        if self.music.error:
            self.status.set(self.music.error)
        else:
            self.status.set(f"{self.role}  ·  " + ("配乐或行为有未保存的更改" if self.session.dirty()
                             else "Ctrl + S 保存   ·   Esc 停止试听   ·   F1 使用教程"))
        if page == str(self.tab_music):
            self.music.refresh()
            if not self.music.error:
                self.music.load()
        elif page == str(self.tab_chk):
            self.refresh_check()

    def stop_audio(self):
        self.music.stop()
        if sys.platform == "win32":
            import winsound
            winsound.PlaySound(None, 0)

    def aud_play(self):
        self.stop_audio()
        super().aud_play()

    def _guard(self):
        if self._busy:
            self.status.set("请等当前任务完成")
            return False
        if self.session and (self.session.dirty() or self.music.error):
            save = messagebox.askyesnocancel("保存更改", f"{self.role} 有未保存的配乐或行为设置，是否先保存？")
            if save is None:
                return False
            if save and not self.save():
                return False
        return True

    def close(self):
        if self._guard():
            self.stop_audio()
            self.root.destroy()

    def switch(self, _event=None):
        name = self.role_var.get()
        if name == self.role:
            return
        self.role_var.set(self.role or "")
        if self._guard():
            self.load_selected(name)

    def browse(self):
        if self._busy:
            return
        dest = filedialog.askdirectory(title="选择含 belt.cfg 的 sd-card 目录或 TF 卡根目录",
                                       initialdir=self.dir_var.get())
        if not dest:
            return
        path = Path(dest)
        if not (path/"belt.cfg").exists() and (path/"sd-card/belt.cfg").is_file():
            path = path/"sd-card"
        if not (path/"belt.cfg").is_file():
            messagebox.showwarning("未找到角色表", "请选含 belt.cfg 的目录或 TF 卡根目录")
            return
        if self._guard():
            self.dir_var.set(str(path))
            self.role_var.set("")
            self.refresh_roles()

    def reload(self):
        if self._guard():
            self.refresh_roles()

    def make_role(self):
        if self._busy:
            return
        d = assets.NewRoleDialog(self.root)
        self.root.wait_window(d.top)
        if not d.result or not self._guard():
            return
        name, color = d.result
        try:
            _, added = assets.new_role(self.dir_var.get(), name, color)
        except (ValueError, OSError) as exc:
            messagebox.showerror("新建角色失败", str(exc))
            return
        self.role_var.set(name.upper())
        self.refresh_roles()
        if added:
            self.status.set(f"已新建 {name}。首次同步新角色请勾选更新全局角色表")

    def refresh_roles(self):
        self.sdroot = self.dir_var.get()
        try:
            roles = parse_belt_cfg(self.sdroot)
            names = [n for n, _, _ in roles]
        except (OSError, ValueError) as exc:
            self.status.set(str(exc))
            names = []
        self.role_box["values"] = names
        selected = self.role_var.get()
        if selected not in names:
            selected = "LAPPLAND" if "LAPPLAND" in names else names[0] if names else ""
        self.load_selected(selected)

    def load_selected(self, name):
        self.stop_audio()
        try:
            if not name:
                raise ValueError("请选择包含 belt.cfg 的素材目录")
            folder = role_directory(self.sdroot, name)
            if not os.path.isdir(folder):
                raise ValueError(f"角色目录不存在，请检查 {folder}")
            session = bgm.Session(folder)
        except (OSError, ValueError) as exc:
            self.role, self.session = None, None
            self.role_var.set(name)
            self.role_info.set("未载入")
            self.folder_label.config(text=short(self.sdroot, 46))
            for box in (self.aud_list, self.anim_list, self.gif_list):
                box.delete(0, "end")
            self.preview.config(image="")
            self.rules.attach(None)
            self.music.attach(None)
            self.refresh_check()
            self.status.set(str(exc))
            return
        self.session, self.role, self._loaded_dir = session, name, folder
        self.role_var.set(name)
        self.folder_label.config(text="…" + folder[-49:] if len(folder) > 50 else folder)
        self.preview.config(image="")
        self._preview_ref = None
        self.rules.attach(self.session)
        self.refresh_assets()
        self.music.attach(self.session)
        self.status.set(f"{name} 已载入  ·  Ctrl + S 保存  ·  Esc 停止试听")

    def refresh_assets(self):
        folder = self._loaded_dir
        self.refresh_audio_list()
        self.refresh_gif_list()
        self.refresh_anim_list()
        scan = op.scan_role_folder(folder)
        self.role_info.set(f"{len(scan['wavs'])} 段音频  ·  {len(scan['anims'])} 组动画")
        self.rules.scan = scan
        self.rules.refresh_pool_tab()
        self.rules._sync_action_tab()
        self.refresh_check()

    def load_role(self):
        # 原素材页处理完 GIF / WAV 后回调到这里。不能丢掉其他页面的草稿。
        if self.session:
            self.session.refresh_files()
            self.refresh_assets()
            self.music.attach(self.session)

    def _write_dir(self):
        if not self.valid_folder():
            return None
        self.stop_audio()
        return super()._write_dir()

    def valid_folder(self):
        if self._busy or not self.session or not self.role:
            self.status.set("请先选择角色并等待当前任务完成")
            return False
        try:
            actual = Path(role_directory(self.dir_var.get(), self.role)).resolve()
            if actual != self.session.folder or not actual.is_dir():
                raise ValueError("角色目录已改变，请重新载入")
        except (OSError, ValueError) as exc:
            messagebox.showerror("无法访问素材", str(exc))
            return False
        return True

    def save(self):
        if not self.valid_folder():
            return False
        if self.music.error:
            messagebox.showerror("请检查阶段配乐", self.music.error)
            return False
        self.stop_audio()
        try:
            changed = [s.name for s in bgm.STAGES if self.session.changed(s.key)]
            saved = self.session.save()
        except Exception as exc:
            messagebox.showerror("保存失败", str(exc))
            return False
        self.rules.attach(self.session)
        self.refresh_assets()
        self.music.attach(self.session)
        summary = f"已保存 {self.role}  ·  {len(changed)} 个阶段的配乐" if changed else (
            f"已保存 {self.role} 的行为配置" if saved else "当前设置已经保存")
        self.status.set(summary + "  ·  USB 同步需单独点击")
        return True

    def delete_config(self):
        if not self.valid_folder():
            return
        if not messagebox.askyesno("恢复默认行为",
                                   "将当前角色的行为、主题色和循环开关恢复为固件默认值。"
                                   "保留音频和动画文件。点击「保存更改」后生效。"):
            return
        self.session.model = op.new_model()
        self.rules.attach(self.session)
        self.music.refresh()
        self.status.set("行为已恢复默认，点击「保存更改」写入空配置")

    def refresh_check(self):
        self.chk_text.configure(state="normal")
        self.chk_text.delete("1.0", "end")
        if self.session:
            ss = self.session
            problems = op.validate(ss.model, self.rules.scan)
            summary = []
            for stage in bgm.STAGES:
                try:
                    names = ss.names(stage.key)
                    if not names:
                        state = "已设为静音"
                    else:
                        audio = ss.render(stage.key)
                        state = f"{audio.seconds:.2f} 秒   ·   {', '.join(n+'.wav' for n in names)}"
                        if not stage.loop and not ss.edits[stage.key].source:
                            missing = [n for n in names if not (ss.folder/(n+".wav")).exists()]
                            if missing:
                                problems.append(stage.name + " 缺少 " + "、".join(missing))
                        if not ss.describe(stage.key)[1] and not ss.edits[stage.key].source:
                            state = "未导入"
                except (OSError, ValueError) as exc:
                    problems.append(str(exc))
                    state = "请检查"
                summary.append(f"  {stage.name}    {state}")
            size = sum(v[0] for v in ss.sizes.values())/1048576
            if size > 5:
                problems.append("音频总量较大，建议缩短循环或精简随机池，降低设备缓存压力")
            # v3.9.2 有 24 个待加载任务，但播放缓存只有 clips[20]。
            if len(ss.sizes) > 20:
                problems.append("固件的角色音频缓存最多容纳 20 条，超出的动作音频可能需要即时读卡")
            if ss.model["extra"].get("loopBgm") and ss.model["extra"].get("homeBgm", ss.model["extra"].get("camera")):
                for other, _, _ in parse_belt_cfg(self.sdroot):
                    if other == self.role:
                        continue
                    try:
                        model, _ = op.load_opjson(Path(role_directory(self.sdroot, other))/"op.json")
                        ex = model["extra"] if model else {}
                        if ex.get("loopBgm") and ex.get("homeBgm", ex.get("camera")):
                            problems.append(f"{other} 也启用了空闲音乐。腰带优先使用已绑定的角色，只播放一首")
                    except (OSError, ValueError):
                        continue
            lines = [f"{self.role}    /    已保存 WAV 共 {size:.2f} MiB",
                     "含未保存的更改" if ss.dirty() else "已保存", ""]
            lines += ["需要留意"] + ["  · " + p for p in dict.fromkeys(problems)] if problems else ["检查通过"]
            lines += ["", "阶段配乐"] + summary
            anims = assets.anim_dirs(self._loaded_dir)
            lines += ["", "动画文件"] + [f"  {k}    {v} 帧" for k, v in anims.items()]
            if not anims:
                lines.append("  未导入动画")
            lines += ["", "所有音频"] + [f"  {n}.wav    {v[0]/1024:.1f} KiB" for n, v in ss.sizes.items()]
            self.chk_text.insert("1.0", "\n".join(lines))
        self.chk_text.configure(state="disabled")

    def open_usb(self):
        if not self.valid_folder():
            return
        if self.session.dirty() or self.music.error:
            if not messagebox.askokcancel("同步前保存", "先保存当前配乐和行为更改，再选择同步范围。") or not self.save():
                return
        self.stop_audio()
        self.include_table.set(False)
        self.mode.set("audio")
        win = tk.Toplevel(self.root)
        win.title("USB 同步  ·  " + self.role)
        win.transient(self.root)
        win.grab_set()
        win.resizable(False, False)
        p = ttk.Frame(win, padding=20)
        p.pack(fill="both", expand=True)
        ttk.Label(p, text=self.role + "  /  同步到腰带", font=(FONT, -18, "bold")).pack(anchor="w")
        ttk.Label(p, text="同步完成后腰带自动重启。过程中请保持数据线连接。", foreground=MUTED).pack(anchor="w", pady=6)
        controls = ttk.Frame(p)
        controls.pack(fill="x")
        for key, label in (("audio", "音频和配置    ·    只改了配乐、语音或音效"),
                           ("all", "整套角色       ·    包含动画、音频和配置"),
                           ("config", "仅行为配置    ·    不含音乐文件")):
            ttk.Radiobutton(controls, text=label, value=key, variable=self.mode).pack(anchor="w", pady=2)
        ttk.Checkbutton(controls, text="同时覆盖全局 belt.cfg（首次添加角色时使用）",
                        variable=self.include_table).pack(anchor="w", pady=6)
        ttk.Label(controls, text="不传输 NFC 绑卡记录、工程原件或分轨，不删除卡上的旧文件。",
                  foreground=MUTED).pack(anchor="w")
        row = ttk.Frame(controls)
        row.pack(fill="x", pady=9)
        ttk.Label(row, text="串口").pack(side="left")
        portbox = ttk.Entry(row, width=10, textvariable=self.com_var)
        portbox.pack(side="left", padx=7)
        ttk.Label(row, text="留空自动查找，或输入 COM4 等端口名", foreground=MUTED).pack(side="left")
        bar = ttk.Progressbar(p, mode="determinate")
        bar.pack(fill="x")
        log = tk.Text(p, height=7, width=62, relief="flat", state="disabled", wrap="word", padx=6, pady=6)
        log.pack(fill="both", pady=10)

        def write(text):
            log.config(state="normal")
            log.insert("end", text + "\n")
            log.see("end")
            log.config(state="disabled")

        def close():
            if not self._busy:
                win.destroy()

        def toggle(busy):
            self._busy = busy
            state = "disabled" if busy else "normal"
            for widget in list(controls.winfo_children()) + [portbox, send, cancel]:
                if not isinstance(widget, ttk.Frame):
                    widget.config(state=state)

        def start():
            if not self.valid_folder():
                return
            mode, table, port = self.mode.get(), self.include_table.get(), self.com_var.get().strip() or None
            if table and not messagebox.askyesno("确认覆盖角色表",
                                                 "belt.cfg 包含全局音量、灯带设置和所有角色路径。确认用本机版本覆盖？", parent=win):
                return
            root, name = self.sdroot, self.role
            toggle(True)
            bar.configure(value=0)
            write(f"正在连接  ·  {port or '自动查找'}")
            q = queue.Queue()

            def work():
                try:
                    result = belt_usb.push_studio(root, name, mode, table, port=port,
                                                  log=lambda s: q.put(("log", s)),
                                                  progress=lambda i, n: q.put(("progress", (i, n))))
                    q.put(("done", result))
                except Exception as exc:
                    q.put(("error", str(exc)))

            def poll():
                while not q.empty():
                    key, val = q.get_nowait()
                    if key == "log":
                        write(val)
                    elif key == "progress":
                        bar.configure(maximum=val[1], value=val[0])
                    else:
                        toggle(False)
                        msg = (f"同步完成  ·  写入 {val[0]} 个，相同跳过 {val[1]} 个" if key == "done"
                               else "同步失败  ·  " + val)
                        write(msg)
                        self.status.set(msg)
                        return
                win.after(80, poll)

            threading.Thread(target=work, daemon=True).start()
            poll()

        row = ttk.Frame(p)
        row.pack(fill="x")
        send = button(row, "开始同步", start, True)
        send.pack(side="right")
        cancel = button(row, "关闭", close)
        cancel.pack(side="right", padx=8)
        win.protocol("WM_DELETE_WINDOW", close)


def selftest(sdroot):
    """随打包版运行。只在临时目录测试写入，绝不连接设备。"""
    root = tk.Tk()
    root.withdraw()
    try:
        if getattr(sys, "frozen", False):
            internal = Path(sys.executable).parent / "_internal"
            if Path(sys._MEIPASS).resolve() != internal.resolve():
                raise RuntimeError("工坊需要从完整解压的文件夹启动")
            data = internal / "_tcl_data"
            for rel in ("encoding/gb2312-raw.enc", "tzdata/Asia/Beirut"):
                if not (data / rel).stat().st_size:
                    raise RuntimeError(f"Tcl 资源缺失 {rel}")
            if root.tk.call("file", "normalize", root.tk.call("info", "library")) != root.tk.call("file", "normalize", str(data)):
                raise RuntimeError("未从随包目录加载 Tcl")
            root.tk.call("encoding", "convertto", "gb2312", "方舟")
            root.tk.call("clock", "format", 0, "-timezone", ":Asia/Beirut")
            print("ONEDIR PASS · Tcl encoding and timezone")
        app = Studio(root, sdroot)
        root.update()
        if not tutorial_path() or "腰带工坊使用教程" not in tutorial_path().read_text("utf8"):
            raise RuntimeError("图文教程缺失")
        if not app.session:
            raise RuntimeError(app.status.get())
        for page in app.tabs.tabs():
            app.tabs.select(page)
            root.update()
        session = app.session
        if len(app.music.table.get_children()) != len(bgm.STAGES):
            raise RuntimeError("阶段列表异常")
        audio, _ = bgm.preview(session)
        if audio.seconds < 1:
            raise RuntimeError("预览异常")
        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory)
            source = session.folder/"standby.wav"
            shutil.copyfile(source, dest/"standby.wav")
            test = bgm.Session(dest)
            test.assign("idle", source)
            test.assign("standby", source)
            test.save()
            check = bgm.Session(dest)
            if check.dirty() or not check.model["extra"]["loopBgm"] or not (dest/"idle.wav").is_file():
                raise RuntimeError("工程读写异常")
        print(f"STUDIO PASS · {app.role} · {len(app.music.table.get_children())} stages · {audio.seconds:.3f}s")
    finally:
        root.destroy()
    return 0


def main():
    parser = argparse.ArgumentParser(description=NAME)
    parser.add_argument("sdroot", nargs="?", default=assets.default_sd_dir())
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    if args.selftest:
        if sys.stdout is None:
            sys.stdout = open(os.devnull, "w")
        if assets.selftest(args.sdroot) or op.selftest(args.sdroot):
            return 1
        return selftest(args.sdroot)
    root = tk.Tk()
    Studio(root, args.sdroot)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
