"""发布前核对署名。只改临时副本。"""
import shutil
import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory

import check_credits as cc
import make_source_package as source


class CreditsTest(unittest.TestCase):
    def test_publish_copies_to_output_before_replace(self):
        with TemporaryDirectory() as build, TemporaryDirectory() as public:
            src, dst = Path(build)/"工坊.zip", Path(public)/"工坊.zip"
            src.write_bytes(b"release")
            self.assertEqual(source.publish_file(src, dst), dst)
            self.assertEqual(src.read_bytes(), dst.read_bytes())
            self.assertFalse(src.samefile(dst))
            src.write_bytes(b"updated")
            with patch.object(Path, "replace", side_effect=PermissionError):
                new = source.publish_file(src, dst)
            self.assertEqual(dst.read_bytes(), b"release")
            self.assertEqual(new.read_bytes(), b"updated")
            self.assertEqual(set(Path(public).iterdir()), {new, dst})

    def test_source_inventory(self):
        cc.check_credits()
        for name in ("LICENSE", "AUTHORS.md", "tools/check_credits.py", "docs/联合研发.jpg",
                     "firmware/belt_driver_m5_unitnfc/belt_startup.cpp",
                     "firmware/belt_driver_m5_unitnfc/credit_strip.h"):
            self.assertIn(name, source.FILES)

    def test_modified_header_rejected(self):
        with TemporaryDirectory() as tmp:
            header = Path(tmp)/"boot_credit.h"
            shutil.copyfile(cc.ROOT/cc.FIRMWARE/header.name, header)
            header.write_bytes(header.read_bytes().replace(b"0xff", b"0xfe", 1))
            with self.assertRaisesRegex(ValueError, "boot_credit"):
                cc.read_art(header.parent, header.name, cc.LOGO_HASH)

    def test_binary_omissions(self):
        parts = (cc.read_art(cc.ROOT/cc.FIRMWARE, "boot_credit.h", cc.LOGO_HASH),
                 cc.read_art(cc.ROOT/cc.FIRMWARE, "credit_strip.h", cc.STRIP_HASH),
                 cc.CREDIT.encode())
        with TemporaryDirectory() as tmp:
            file = Path(tmp)/"demo.bin"
            file.write_bytes(b"".join(parts))
            cc.check_credits(binary=file)
            for i in range(len(parts)):
                file.write_bytes(b"".join(parts[:i] + parts[i+1:]))
                with self.assertRaisesRegex(ValueError, "停止发布"):
                    cc.check_credits(binary=file)
