"""PC 工具回归测试。临时目录、隐藏窗口，USB 使用模拟对象。"""
import tempfile
import threading
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

import asset_studio as studio
import belt_config as cfg
import belt_usb
import op_configurator as op


class ToolTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.card = self.base / "belt.cfg"
        self.card.write_text("TEST=/custom,0x001234", encoding="utf-8")
        self.role = self.base / "custom"
        self.role.mkdir()
        self.path = self.role / "op.json"

    def _app(self, cls):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        app = cls(self.root, str(self.base))
        self.assertIn("青岛雀食二次元主题餐厅 × 苏牧之丶 · 联合研发", self.root.title())
        self.root.update()
        return app

    def _wait(self, done):
        until = time.monotonic() + 4
        while not done():
            self.assertLess(time.monotonic(), until)
            self.root.update()
            time.sleep(.01)

    def test_role_mapping_and_limits(self):
        self.assertEqual(cfg.parse_belt_cfg(self.base), [("TEST", "custom", "001234")])
        path, added = studio.new_role(self.base, "test", "111111")
        self.assertFalse(added)
        self.assertEqual(Path(path), self.role)
        for i in range(15):
            studio.new_role(self.base, f"USER{i}", "000000")
        self.assertEqual(len(cfg.parse_belt_cfg(self.base)), 16)
        before = self.card.read_bytes()
        with self.assertRaises(ValueError):
            studio.new_role(self.base, "OVER", "888888")
        self.assertEqual(self.card.read_bytes(), before)
        self.assertFalse((self.base / "over").exists())

    def test_invalid_directory(self):
        self.card.write_text("TEST=/../custom,0xFFFFFF", encoding="utf-8")
        with self.assertRaises(ValueError):
            cfg.role_directory(self.base, "TEST")

    def test_staged_write_failure(self):
        before = self.card.read_bytes()
        with self.assertRaises(OSError):
            with cfg.staged_file(self.card) as tmp:
                Path(tmp).write_bytes(b"partial")
                raise OSError("full")
        self.assertEqual(self.card.read_bytes(), before)

    def test_config_limits(self):
        model = op.new_model()
        action = model["actions"]["standby.scan"] = {"anim": ["a" * 23 + ":1"] * 6}
        model["pools"]["p"] = ["a" * 19] * 6
        self.assertEqual(op.firmware_errors(model), [])
        model["pools"]["p"].append("超" * 7)
        action["anim"].append("b" * 24 + ":1")
        model["extra"]["notes"] = "字" * 2800
        self.assertEqual(len(op.firmware_errors(model)), 5)

    def test_camera_config_roundtrip(self):
        self.card.write_text("CAMERA_IDLE=1\nTEST=/custom,0x001234\n", encoding="utf-8")
        self.assertEqual(cfg.parse_belt_cfg(self.base), [("TEST", "custom", "001234")])
        self.path.write_text('{"camera":true,"actions":{"transformed.tap":{"flash":false}}}', encoding="utf-8")
        model, err = op.load_opjson(self.path)
        self.assertIsNone(err)
        model["color"] = "82D8FF"
        self.assertEqual(op.firmware_errors(model), [])
        self.path.write_text(op.build_json(model), encoding="utf-8")
        saved, err = op.load_opjson(self.path)
        self.assertIsNone(err)
        self.assertIs(saved["extra"]["camera"], True)
        self.assertIs(saved["actions"]["transformed.tap"]["flash"], False)

    def test_music_settings_and_slots(self):
        self.path.write_text('{"camera":true,"loopBgm":true,"testField":12}', encoding="utf8")
        app = self._app(op.App)
        self.assertTrue(app.loop_music.get())
        self.assertTrue(app.home_music.get())
        app.home_check.invoke()
        self.assertFalse(app.model["extra"]["homeBgm"])
        self.assertTrue(app.model["extra"]["loopBgm"])
        self.assertEqual(app.model["extra"]["testField"], 12)
        self.path.write_text(op.build_json(app.model), encoding="utf8")
        model, err = op.load_opjson(self.path)
        self.assertIsNone(err)
        self.assertFalse(model["extra"]["homeBgm"])
        self.assertEqual(op.firmware_errors(model), [])
        self.assertEqual(len(op.reference_warnings(model, {"wavs":[],"anims":[]})), 3)
        self.assertEqual(op.reference_warnings(model, {"wavs":studio.LOOP_SLOTS[1:],"anims":[]}), [])
        model["extra"]["homeBgm"] = "false"
        self.assertTrue(op.firmware_errors(model))

    def test_mute_preserves_animation_on_save(self):
        model = op.new_model()
        for key in ("transformed.btnA","transformed.btnB","transformed.btnC"):
            model["actions"][key] = {"sound": None}
        self.path.write_text(op.build_json(model), encoding="utf-8")
        saved, err = op.load_opjson(self.path)
        self.assertIsNone(err)
        for key in ("transformed.btnA","transformed.btnB","transformed.btnC"):
            self.assertEqual(saved["actions"][key], {"sound": None})

    def test_config_editor_and_push(self):
        app = self._app(op.App)
        app.tree.selection_set("standby.btnA")
        self.root.update()
        app.anim_var.set("seg")
        app.apply_action_field()
        self.root.update()
        self.assertEqual(app.anim_var.get(), "seg")
        app.seg_dir_var.set("idle")
        app.add_seg()
        self.assertEqual(app.model["actions"]["standby.btnA"]["anim"], ["idle:1"])
        with patch.object(op.messagebox, "showinfo"), patch.object(op.messagebox, "askyesno", return_value=True):
            app.save()
        before = self.path.read_bytes()
        with patch.object(belt_usb, "push_config_to_belt") as push:
            app.push()
            self._wait(lambda: not app._pushing)
            push.assert_called_once_with(str(self.base), "TEST", port=None)
        app.dir_var.set(str(self.role))
        self.assertIsNone(app._save_path())
        app.refresh()
        app.save()
        self.assertEqual(self.path.read_bytes(), before)

    def test_bad_json_does_not_replace_file(self):
        self.path.write_text("[", encoding="utf-8")
        app = self._app(op.App)
        self.assertIsNone(app._save_path())
        app.save()
        self.assertEqual(self.path.read_bytes(), b"[")

    def test_render_keeps_lock_after_progress(self):
        src = self.role / "_src"
        src.mkdir()
        (src / "a.gif").touch()
        app = self._app(studio.App)
        self.assertEqual(Path(app._role_dir()), self.role)
        finish = threading.Event()

        def render(folder, log):
            log("processing")
            finish.wait(4)
            return []

        with patch.object(studio, "process_gifs_for_role", side_effect=render) as run, \
                patch.object(studio, "push_role_to_belt") as push:
            try:
                app.anim_process()
                self._wait(lambda: "processing" in app.anim_log.get("1.0", "end"))
                self.assertTrue(app._busy)
                app.anim_process()
                app.usb_push()
                run.assert_called_once()
                push.assert_not_called()
            finally:
                finish.set()
            self._wait(lambda: not app._busy)

    def test_failure_keeps_original_frames(self):
        slot = self.role / "anim" / "idle"
        slot.mkdir(parents=True)
        old = slot / "f001.jpg"
        old.write_bytes(b"old")
        img = studio.Image.new("RGB", (32, 32))
        with patch.object(studio.Image.Image, "save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                studio.g2f.process_role([("idle", [(img, None)])], slot.parent)
        self.assertEqual(old.read_bytes(), b"old")


if __name__ == "__main__":
    unittest.main()
