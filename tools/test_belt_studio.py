"""工坊界面联调。所有写入只发生在临时目录，串口和声卡不参与。"""
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

import belt_studio as studio
import stage_bgm as bgm


class StudioTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.song = self.dir/"测试音乐.wav"
        x = np.arange(bgm.SR, dtype=np.float32)
        self.song.write_bytes(bgm.encode(np.sin(.13*x)*8330, bgm.SR))
        self.cfg = self.dir/"belt.cfg"
        self.cfg.write_text("DEMO=/demo,0xFFFFFF\nLAPPLAND=/alt,0xF0EFFE\n", "utf8")
        self.folder = self.dir/"alt"
        self.folder.mkdir()
        (self.dir/"demo").mkdir()
        (self.folder/"standby.wav").write_bytes(bgm.encode(np.sin(.07*x)*18000, bgm.SR))
        (self.folder/"op.json").write_text('{"camera":true,"actions":{"transformed.btnA":{"sound":null}}}', "utf8")
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        self.errors = []
        self.root.report_callback_exception = lambda *err: self.errors.append(str(err[1]))
        error = patch.object(studio.messagebox, "showerror", side_effect=lambda a, b: self.errors.append(b))
        error.start()
        self.addCleanup(error.stop)
        self.app = studio.Studio(self.root, self.dir)
        self.root.update()
        self.assertEqual(self.app.role, "LAPPLAND")
        self.music = self.app.music

    def test_credits(self):
        self.assertTrue(self.root.bind("<F2>"))
        win = self.app.about()
        self.assertIs(self.app.about(), win)
        text = next(w for w in win.winfo_children() if isinstance(w, tk.Text))
        terms = text.get("1.0", "end-1c")
        self.assertEqual(terms, (Path(studio.__file__).resolve().parents[1]/"LICENSE").read_text("utf8"))
        self.assertIn(studio.CREDITS, terms)
        button = next(b for frame in win.winfo_children() for b in frame.winfo_children()
                      if isinstance(b, studio.ttk.Button) and b["text"] == "复制署名")
        with patch.object(self.root, "clipboard_clear"), patch.object(self.root, "clipboard_append") as add:
            button.invoke()
            add.assert_called_once_with(studio.CREDITS)
        win.destroy()

    def pick(self, key):
        self.music.table.selection_set(key)
        self.root.update()
        self.assertEqual(self.music.key, key)

    def test_same_editor_preserves_drafts(self):
        self.assertEqual(len(self.music.table.get_children()), 10)
        self.pick("ready")
        self.music.choose_path(self.song)
        self.music.start.set("0.1")
        self.music.length.set("2.35")
        self.music.gain.set("47")
        self.app.tabs.select(self.app.tab_rule)
        self.root.update()
        self.assertTrue(self.app.rules.loop_music.get())
        self.app.rules.color_var.set("826CA9")
        self.app.load_role()
        self.assertEqual(self.app.session.edits["ready"].gain, 47)
        self.assertTrue(self.app.save())
        self.root.update()
        s = bgm.Session(self.folder)
        self.assertTrue(s.model["extra"]["camera"])
        self.assertEqual(s.model["color"], "826CA9")
        self.assertIsNone(s.model["actions"]["transformed.btnA"]["sound"])
        self.assertEqual(s.edits["ready"].length, 2.35)
        self.assertFalse(self.app.session.dirty())
        self.assertFalse(self.errors)

    def test_switch_cancel_and_discard(self):
        self.pick("standby")
        self.music.choose_path(self.song)
        for answer, expected in ((None, "LAPPLAND"), (False, "DEMO")):
            with patch.object(studio.messagebox, "askyesnocancel", return_value=answer):
                self.app.role_var.set("DEMO")
                self.app.switch()
                self.root.update()
                self.assertEqual(self.app.role_var.get(), expected)
                self.assertEqual(self.app.role, expected)
        self.assertFalse((self.folder/bgm.META).exists())
        self.assertFalse(self.errors)

    def test_invalid_fields_block_save(self):
        self.pick("idle")
        self.music.choose_path(self.song)
        self.music.gain.set("-2")
        self.assertFalse(self.app.save())
        self.assertTrue(self.errors)
        self.assertFalse((self.folder/"idle.wav").exists())
        self.music.gain.set("40")
        self.assertTrue(self.app.save())

    def test_preview_export_and_reset(self):
        self.pick("standby")
        original = (self.folder/"standby.wav").read_bytes()
        self.music.choose_path(self.song)
        out = self.dir/"预览.wav"
        with patch.object(studio.filedialog, "asksaveasfilename", return_value=str(out)):
            self.music.export()
        self.assertGreater(len(bgm.decode(out.read_bytes())[1]), 10*bgm.SR)
        self.assertEqual(original, (self.folder/"standby.wav").read_bytes())
        self.assertTrue(self.app.save())
        self.music.reset()
        self.assertTrue(self.app.save())
        self.assertEqual(original, (self.folder/"standby.wav").read_bytes())
        self.assertFalse(self.errors)

    def test_invalid_role_never_reuses_previous_files(self):
        self.cfg.write_text("LAPPLAND=/missing,0xF0EFFE\n", "utf8")
        self.app.refresh_roles()
        self.assertIsNone(self.app.session)
        self.assertIsNone(self.app.role)
        self.assertFalse(self.app.save())
        self.assertFalse(self.music.table.get_children())
        self.assertFalse(self.errors)

    def test_help_and_usb_are_explicit(self):
        with patch.object(studio.os, "startfile", create=True) as opener:
            self.app.help()
            self.assertEqual(opener.call_args.args[0], str(studio.tutorial_path()))
        with patch.object(studio.belt_usb, "push_studio") as send:
            self.app.open_usb()
            self.root.update()
            self.assertEqual(self.app.mode.get(), "audio")
            self.assertFalse(self.app.include_table.get())
            send.assert_not_called()
        self.assertFalse(self.errors)

    def test_cache_capacity_is_not_the_load_queue_size(self):
        for count in (20, 21):
            for i in range(1, count):
                path = self.folder/f"voice{i}.wav"
                if not path.exists():
                    path.write_bytes(bgm.encode(np.zeros(2205), bgm.SR))
            self.app.load_role()
            report = self.app.chk_text.get("1.0", "end")
            self.assertEqual("最多容纳 20 条" in report, count > 20)
        self.assertFalse(self.errors)


if __name__ == "__main__":
    unittest.main()
