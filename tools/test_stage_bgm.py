"""纯合成测试素材，不依赖个人分轨、当前 TF 卡或真实串口。"""
import json
import os
import shutil
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np

import belt_usb
import stage_bgm as bgm
from test_belt_usb import Card


def signal(hz, seconds=1, level=3000, rate=22050):
    t = np.arange(round(rate*seconds), dtype=float)/rate
    return np.rint(np.sin(2*np.pi*hz*t)*level).astype("f4")


class MusicTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root/"role"
        self.folder.mkdir()
        (self.root/"belt.cfg").write_text("TEST=/role,0x112233\n", encoding="utf8")
        self.song = self.root/"新 曲.wav"
        self.song.write_bytes(bgm.encode(signal(425, 2.15), bgm.SR))
        self.fx = signal(211, 1.3)
        self.old = signal(667, 1.3)
        self.original = bgm.encode(self.fx+self.old, bgm.SR)
        self.action = self.folder/"standby.wav"
        self.action.write_bytes(self.original)
        self.stems = self.folder/"_src/分轨"
        self.stems.mkdir(parents=True)
        (self.stems/"01_测试_音乐.wav").write_bytes(bgm.encode(self.old, bgm.SR))
        (self.stems/"01_测试_音效.wav").write_bytes(bgm.encode(self.fx, bgm.SR))
        (self.folder/"op.json").write_text(
            '{"camera":true,"loopBgm":true,"extra":3,"actions":{"standby.scan":{"future":true}}}',
            encoding="utf8")
        self.s = bgm.Session(self.folder)

    def test_all_stages_render_and_restore(self):
        for k in self.s.edits:
            self.s.assign(k, self.song)
        preview, cues = bgm.preview(self.s)
        self.assertTrue(np.isfinite(preview.mix).all())
        self.assertEqual(set(k for k, _ in cues), set(bgm.BY_KEY))
        self.assertLessEqual(np.max(abs(preview.mix)), 32767)
        expected = {k: self.s.render(k).wav() for k in self.s.edits}
        self.s.save()
        self.assertFalse(self.s.dirty())
        self.assertEqual(self.s.save(), [])
        self.song.unlink()
        shutil.rmtree(self.stems)
        for k in expected:
            self.assertEqual(self.s.render(k).wav(), expected[k])
            self.assertEqual((self.folder/(self.s.names(k)[0]+".wav")).read_bytes(), expected[k])
            self.s.edits[k] = bgm.Edit()
        self.s.save()
        self.assertEqual(self.action.read_bytes(), self.original)
        self.assertEqual(list(self.folder.glob("*.wav")), [self.action])
        self.assertEqual(self.s.model["extra"]["extra"], 3)
        self.assertTrue(self.s.model["actions"]["standby.scan"]["future"])

    def test_stems_preserve_fx_on_mute_and_edits(self):
        self.assertTrue(self.s.render("standby").separate)
        self.s.edits["standby"] = bgm.Edit(enabled=False)
        np.testing.assert_array_equal(self.s.render("standby").mix, self.fx)
        self.s.assign("standby", self.song)
        self.s.save()
        shutil.rmtree(self.stems)
        self.song.unlink()
        self.s.edits["standby"] = replace(self.s.edits["standby"], gain=25)
        a = self.s.render("standby")
        np.testing.assert_allclose(a.mix-a.music, self.fx, atol=.005)
        self.s.save()
        self.s.edits["standby"] = replace(self.s.edits["standby"], enabled=False)
        self.s.save()
        np.testing.assert_array_equal(bgm.decode(self.action.read_bytes())[1], self.fx)

    def test_nonmatching_stems_never_subtracted(self):
        self.action.write_bytes(bgm.encode(self.fx, bgm.SR))
        self.s.refresh_files()
        self.assertFalse(self.s.render("standby").separate)
        self.s.assign("standby", self.song)
        a = self.s.render("standby")
        np.testing.assert_allclose(a.mix-a.music, self.fx, atol=.005)

    def test_custom_loop_and_seam(self):
        self.s.assign("ready", self.song)
        self.s.edits["ready"] = replace(self.s.edits["ready"], length=3.75, start=.158, gain=145)
        a = self.s.render("ready")
        self.assertEqual(len(a.mix), round(3.75*bgm.SR))
        self.assertLessEqual(abs(a.mix[0]-a.mix[-1]), .01)
        self.assertLessEqual(np.max(abs(a.mix)), 32767)
        self.s.edits["ready"] = replace(self.s.edits["ready"], enabled=False)
        self.s.save()
        self.assertFalse(np.any(bgm.decode((self.folder/"ready.wav").read_bytes())[1]))

    def test_random_pool_all_members_use_own_duration(self):
        for i in (1, 2, 3):
            (self.folder/f"confirm{i}.wav").write_bytes(bgm.encode(signal(300*i,.35*i), bgm.SR))
        self.s.refresh_files()
        self.s.assign("confirm", self.song)
        self.s.save()
        self.assertEqual(self.s.names("confirm"), ["confirm1", "confirm2", "confirm3"])
        for i in (1, 2, 3):
            a = self.s.render("confirm", i-1)
            self.assertEqual(len(a.mix), len(signal(300*i,.35*i)))
            np.testing.assert_allclose(a.mix-a.music, signal(300*i,.35*i), atol=.005)
        self.assertFalse(self.s.dirty())

    def test_custom_filename_and_pool(self):
        self.s.model["pools"]["random"] = ["ann01", "ann02"]
        self.s.model["actions"]["transformed.tap"] = {"sound": "random"}
        self.s.model["actions"]["confirmed.scan"] = {"sound": "alt"}
        for key in ("finisher", "transform"):
            self.s.assign(key, self.song)
        self.s.save()
        for n in ("ann01", "ann02", "alt"):
            self.assertTrue((self.folder/(n+".wav")).is_file())
        self.assertFalse((self.folder/"finisher1.wav").exists())

    def test_no_collisions_and_no_path_escape(self):
        self.s.assign("transform", self.song)
        for invalid in ("standby", "../bad", "/shared", "D:evil", "x\\name", None):
            self.s.model["actions"]["confirmed.scan"] = {"sound": invalid}
            with self.assertRaises(ValueError):
                self.s.save()
        self.assertFalse((self.root/"bad.wav").exists())
        self.assertEqual(self.action.read_bytes(), self.original)

    def test_malformed_project_never_trusted(self):
        meta = self.folder/bgm.META
        meta.parent.mkdir(parents=True)
        meta.write_text(json.dumps({"version": 1, "stages": {"idle": {"source": "../../bad.wav"}},
                                    "files": {}}), "utf8")
        with self.assertRaises(ValueError):
            bgm.Session(self.folder)

    def test_stale_edit_conflict(self):
        self.s.assign("standby", self.song)
        self.action.write_bytes(bgm.encode(self.fx[:-5], bgm.SR))
        with self.assertRaises(ValueError):
            self.s.save()
        changed = self.action.read_bytes()
        self.s.refresh_files()
        (self.folder/"op.json").write_text("{}", "utf8")
        with self.assertRaises(ValueError):
            self.s.save()
        self.assertEqual(self.action.read_bytes(), changed)

    def test_rollback(self):
        real = os.replace
        def broken(src, dst):
            if Path(dst).name == "third" and str(src).endswith(".new"):
                raise OSError("simulated write failure")
            return real(src, dst)
        with patch.object(bgm.os, "replace", side_effect=broken):
            with self.assertRaises(OSError):
                bgm.commit(self.folder, {"new": b"new", "standby.wav": b"X", "third": b"last"})
        self.assertEqual(self.action.read_bytes(), self.original)
        self.assertFalse((self.folder/"new").exists())
        self.assertFalse(any(p.name.startswith(".studio-") for p in self.folder.iterdir()))

    def test_import_bad_settings(self):
        for edit in (bgm.Edit(gain=-1), bgm.Edit(gain=151), bgm.Edit(start=float("nan")),
                     bgm.Edit(length=40), bgm.Edit(start=-1), bgm.Edit(length=.02)):
            with self.assertRaises(ValueError):
                edit.check()
        self.s.assign("standby", self.song)
        self.s.edits["standby"] = replace(self.s.edits["standby"], start=9.)
        with self.assertRaises(ValueError):
            self.s.save()
        self.assertEqual(self.action.read_bytes(), self.original)

    def test_alias_route_and_usb_scopes(self):
        idle = self.folder/"anim/idle"
        idle.mkdir(parents=True)
        (idle/"f001.jpg").write_bytes(b"image")
        (idle/"box.txt").write_bytes(b"box")
        (self.root/"uidmap.cfg").write_bytes(b"private")
        self.s.assign("awake", self.song)
        self.s.assign("ready", self.song)
        self.s.save()
        for trigger in ("standby.tap", "confirmed.scan", "transformed.tap", "transformed.scan"):
            self.assertEqual(self.s.model["actions"][trigger]["anim"][-1], "bgmwait:*")
        self.assertEqual((self.folder/"anim/bgmwait/f001.jpg").read_bytes(), b"image")
        def files(mode, table=False):
            return [p for _, p in belt_usb.studio_files(self.root, "TEST", mode, table)]
        self.assertEqual(files("config"), ["/role/op.json"])
        self.assertNotIn("/role/anim/idle/f001.jpg", files("audio"))
        self.assertIn("/role/anim/bgmwait/f001.jpg", files("audio"))
        self.assertEqual(files("audio")[-1], "/role/op.json")
        self.assertIn("/role/anim/idle/f001.jpg", files("all"))
        self.assertNotIn("/belt.cfg", files("all"))
        self.assertEqual(files("all", True)[-1], "/belt.cfg")
        self.assertFalse(any("_src" in f or "uidmap" in f for f in files("all", True)))

    def test_mock_usb_keeps_binding_and_role_list(self):
        card = Card()
        card.files = {"/uidmap.cfg": b"private", "/belt.cfg": b"keep me"}
        self.s.assign("ready", self.song)
        self.s.edits["ready"] = replace(self.s.edits["ready"], length=.3)
        self.s.save()
        progress = []
        with patch.object(belt_usb.serial, "Serial", return_value=card):
            self.assertEqual(belt_usb.push_studio(self.root, "TEST", port="mock",
                                                  progress=lambda i, n: progress.append((i,n))), (3,0,0))
            self.assertEqual(belt_usb.push_studio(self.root, "TEST", port="mock"), (0,3,0))
            self.assertEqual(progress, [(1,3), (2,3), (3,3)])
        self.assertEqual(card.files["/uidmap.cfg"], b"private")
        self.assertEqual(card.files["/belt.cfg"], b"keep me")
        self.assertEqual(card.files["/role/ready.wav"], (self.folder/"ready.wav").read_bytes())


if __name__ == "__main__":
    unittest.main()
