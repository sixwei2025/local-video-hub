"""Unit tests for Windows / macOS / Linux compatibility across video-hub and article-hub."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import hub_lib
import platform_compat
import queue_lib
import source_classifier


class CrossPlatformTests(unittest.TestCase):
    def test_zone_identifier_parsing_prioritizes_referrer(self):
        sample = """[ZoneTransfer]
ZoneId=3
ReferrerUrl=https://jimeng.jianying.com/ai-tool/video/generate
HostUrl=https://v3-dreamina.byteimg.com/cdn/clip.mp4
"""
        urls = source_classifier.parse_zone_identifier_urls(sample)
        self.assertEqual(
            urls,
            [
                "https://jimeng.jianying.com/ai-tool/video/generate",
                "https://v3-dreamina.byteimg.com/cdn/clip.mp4",
            ],
        )

    def test_zone_identifier_classifies_kling_and_hailuo(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "clip_01.mp4"
            p.write_bytes(b"\x00\x00\x00\x18ftypmp42")
            with mock.patch.object(
                source_classifier,
                "read_where_froms",
                return_value=["https://klingai.kuaishou.com/text-to-video"],
            ):
                res = source_classifier.classify_video(
                    str(p),
                    rules_path=Path(tmp) / "rules.json",
                )
            self.assertEqual(res["source_tool"], "可灵 AI")
            self.assertEqual(res["confidence"], "high")
            self.assertIn("klingai.kuaishou.com", res["reason"])

    def test_is_subpath_handles_mixed_separators_and_cross_platform(self):
        with tempfile.TemporaryDirectory() as tmp:
            sub = os.path.join(tmp, "workbuddy", "demo.mp4")
            os.makedirs(os.path.dirname(sub), exist_ok=True)
            Path(sub).write_bytes(b"0")
            self.assertTrue(platform_compat.is_subpath(sub, tmp))
            self.assertFalse(platform_compat.is_subpath(tmp, sub))
        self.assertEqual(
            platform_compat.norm_match_path(r"C:\Users\Alice\Desktop\demo\final.mp4"),
            "C:/Users/Alice/Desktop/demo/final.mp4",
        )

    def test_find_bin_and_venv_python(self):
        py = platform_compat.find_venv_python(Path(__file__).resolve().parent)
        self.assertTrue(os.path.isfile(py))
        ff = platform_compat.find_bin("ffmpeg")
        self.assertTrue(bool(ff))
        fp = platform_compat.find_bin("ffprobe")
        self.assertTrue(bool(fp))

    def test_file_lock_context_manager(self):
        with tempfile.TemporaryDirectory() as tmp:
            lp = Path(tmp) / "test.lock"
            with platform_compat.FileLock(lp) as lk:
                self.assertTrue(lp.exists())
                self.assertIsNotNone(lk)

    def test_trash_paths_rejects_outside_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "outside.mp4"
            f.write_bytes(b"123")
            ok, bad = platform_compat.trash_paths([str(f)], under_root_fn=lambda _: False)
            self.assertEqual(ok, [])
            self.assertEqual(len(bad), 1)
            self.assertIn("拒绝删除", bad[0][1])

    def test_trash_paths_dispatches_windows_recycle_bin(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "win.mp4"
            f.write_bytes(b"123")
            with mock.patch.object(platform_compat.sys, "platform", "win32"), mock.patch.object(
                platform_compat, "_trash_windows", return_value=(True, "")
            ) as m_win:
                # Force fallback away from send2trash/macOS branch
                with mock.patch.dict(sys.modules, {"send2trash": None}):
                    ok, bad = platform_compat.trash_paths([str(f)], under_root_fn=lambda _: True)
            self.assertEqual(ok, [str(f)])
            self.assertEqual(bad, [])
            m_win.assert_called_once_with(str(f))

    def test_reveal_path_dispatches_windows_explorer(self):
        with mock.patch.object(platform_compat.sys, "platform", "win32"), mock.patch(
            "subprocess.Popen"
        ) as m_popen:
            res = platform_compat.reveal_path(r"/tmp/demo.mp4")
        self.assertTrue(res)
        args = m_popen.call_args[0][0]
        self.assertEqual(args[0], "explorer")
        self.assertTrue(args[1].startswith("/select,"))

    def test_queue_and_publish_modules_import_without_fcntl(self):
        self.assertTrue(issubclass(queue_lib._Lock, platform_compat.FileLock))
        self.assertTrue(callable(hub_lib.trash))


if __name__ == "__main__":
    unittest.main(verbosity=2)
