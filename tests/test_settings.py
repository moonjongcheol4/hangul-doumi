"""설정 저장·불러오기 테스트 (한글 없이 실행).  실행: python -m unittest discover tests"""
import json
import os
import tempfile
import unittest
from unittest import mock

from app import settings


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        path = os.path.join(self.tmp.name, "settings.json")
        self.patches = [mock.patch.object(settings, "SETTINGS_DIR", self.tmp.name),
                        mock.patch.object(settings, "SETTINGS_PATH", path)]
        for p in self.patches:
            p.start()
        self.path = path

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_no_file_gives_defaults(self):
        self.assertEqual(settings.load(), settings.DEFAULTS)

    def test_save_then_load(self):
        data = dict(settings.DEFAULTS, panel_x=100, panel_y=50, opacity=60, collapsed=True)
        settings.save(data)
        self.assertEqual(settings.load(), data)

    def test_broken_file_gives_defaults(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{망가진 파일")
        # assertLogs: 오류 기록을 진짜 로그 파일 대신 테스트가 가로챔 (로그 파일이 지저분해지지 않게)
        with self.assertLogs("hwp_helper", level="ERROR"):
            self.assertEqual(settings.load(), settings.DEFAULTS)

    def test_opacity_clamped(self):
        for raw, expect in [(5, 30), (150, 100), ("abc", 85)]:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump({"opacity": raw}, f)
            self.assertEqual(settings.load()["opacity"], expect)

    def test_wrong_types_give_defaults(self):
        # 메모장으로 잘못 고쳐도 패널이 켜지다 멈추지 않게 기본값으로
        bad = {"panel_width": "넓게", "panel_x": "왼쪽", "collapsed": "아니오",
               "border_edges": 3, "symbol_group": 7, "panel_height": 400.7, "panel_y": None}
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(bad, f, ensure_ascii=False)
        with self.assertLogs("hwp_helper", level="WARNING"):
            data = settings.load()
        for key in ("panel_width", "panel_x", "collapsed", "border_edges", "symbol_group"):
            self.assertEqual(data[key], settings.DEFAULTS[key], key)
        self.assertEqual(data["panel_height"], 400)      # 소수는 정수로
        self.assertIsNone(data["panel_y"])

    def test_file_with_bom(self):
        # 메모장·파워셸로 저장하면 파일 앞에 BOM 표시가 붙을 수 있음
        with open(self.path, "w", encoding="utf-8-sig") as f:
            json.dump({"opacity": 55}, f)
        self.assertEqual(settings.load()["opacity"], 55)

    def test_old_ai_settings_are_kept(self):
        """공문 기능을 뺀 뒤에도 예전에 저장한 AI 항목(암호화된 키)은 지우지 않고 그대로 둔다."""
        ai = {"keys_enc": {"groq": "dpapi:abc"}, "priority": "groq"}
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"ai": ai, "ai_writer": {"template": "② 실시·개최"}}, f, ensure_ascii=False)
        settings.save(dict(settings.load(), opacity=60))
        data = settings.load()
        self.assertEqual((data["ai"], data["ai_writer"], data["opacity"]), (ai, {"template": "② 실시·개최"}, 60))

    def test_unknown_keys_ignored(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"이상한값": 1, "opacity": 70}, f)
        data = settings.load()
        self.assertNotIn("이상한값", data)
        self.assertEqual(data["opacity"], 70)


if __name__ == "__main__":
    unittest.main()
