"""python -B tools/test_belt_usb.py，无需连接设备。"""
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

import belt_usb


class Card:
    """内存串口，按固件帧格式验证客户端的实际收发序列。"""
    def __init__(self):
        self.files = {}
        self.responses = []
        self.checked = True
        self.receiving = None
        self.closed = self.rebooted = self.fail = False

    def close(self):
        self.closed = True

    def reset_input_buffer(self):
        assert not self.responses

    def flush(self):
        pass

    def readline(self):
        return (self.responses.pop(0) + "\r\n").encode()

    def write(self, data):
        if self.receiving is not None:
            if self.fail:
                self.responses.append("ERR transfer")
                return
            assert len(data) == min(128, self.size - len(self.receiving))
            self.receiving += data
            self.responses.append("CK")
            if len(self.receiving) == self.size:
                if self.checked:
                    assert self.crc == zlib.crc32(self.receiving)
                self.files[self.path] = self.receiving
                self.receiving = None
                self.responses.append("DONE")
            return
        cmd, _, args = data.decode().strip().partition(" ")
        if cmd == "PING3":
            self.responses.extend(["[USB] ready", "BELT3" if self.checked else "OK"])
        elif cmd in ("SIZE", "CRC"):
            assert self.checked or cmd == "SIZE"
            value = self.files.get(args)
            reply = "-1" if value is None else str(len(value))
            if cmd == "CRC" and value is not None:
                reply += f" {zlib.crc32(value):08x}"
            self.responses.append(reply)
        elif cmd == "RST":
            self.rebooted = True
            self.responses.append("OK")
        else:
            if self.checked:
                assert cmd == "PUT3"
                crc, args = args.split(" ", 1)
                self.crc = int(crc, 16)
            else:
                assert cmd == "PUT2"
            self.path, size = args.rsplit(" ", 1)
            self.size = int(size)
            self.receiving = b""
            self.responses.append("RDY")


class UsbTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "belt.cfg").write_bytes(b"VOLUME=200\nTEST=/other,0x112233\n")
        (self.root / "other").mkdir()
        (self.root / "other/voice1.wav").write_bytes(b"a" * 321)
        (self.root / "other/op.json").write_bytes(b"{}")
        self.card = Card()
        self.card.files["/belt.cfg"] = b"VOLUME=100\nTEST=/other,0x112233\n"
        self.card.files["/other/op.json"] = b"{}"
        self.card.files["/other/voice2.wav"] = b"remote"
        mock = patch.object(belt_usb.serial, "Serial", return_value=self.card)
        mock.start()
        self.addCleanup(mock.stop)

    def push(self, log=None):
        return belt_usb.push_role_to_belt(self.root, "TEST", log=log, port="mock")

    def test_equal_length_and_trailing_audio(self):
        messages = []
        self.assertEqual(self.push(messages.append), (2, 1, 0))
        self.assertEqual(self.card.files["/belt.cfg"], (self.root / "belt.cfg").read_bytes())
        self.assertTrue(any("voice2.wav" in msg for msg in messages))
        self.assertEqual(self.card.files["/other/voice2.wav"], b"remote")
        self.assertTrue(self.card.closed and self.card.rebooted)
        self.assertEqual(self.push(), (0, 3, 0))

    def test_legacy_forces_upload(self):
        self.card.checked = False
        self.assertEqual(self.push(), (3, 0, 0))
        self.assertEqual(self.card.files["/belt.cfg"], (self.root / "belt.cfg").read_bytes())

    def test_config_only(self):
        self.card.files["/other/op.json"] = b"[]"
        self.assertEqual(belt_usb.push_config_to_belt(self.root, "TEST", port="mock"), (1, 0, 0))
        self.assertEqual(self.card.files["/other/op.json"], b"{}")
        self.assertIn(b"100", self.card.files["/belt.cfg"])

    def test_failed_block_never_sends_reset_as_file_bytes(self):
        self.card.fail = True
        with self.assertRaises(belt_usb.BeltLinkError):
            self.push()
        self.assertTrue(self.card.closed)
        self.assertFalse(self.card.rebooted)
        self.assertIn(b"100", self.card.files["/belt.cfg"])


if __name__ == "__main__":
    unittest.main()
