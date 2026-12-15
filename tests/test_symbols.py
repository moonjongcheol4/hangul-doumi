"""버튼 목록 불러오기 테스트 (한글 없이 실행)."""
import json
import os
import tempfile
import unittest

from app.actions import symbols as s


class SymbolsTest(unittest.TestCase):
    def write(self, data):
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False))
        self.addCleanup(os.remove, path)
        return path

    def test_real_file_loads(self):
        groups, problems = s.load_groups()
        self.assertEqual(problems, [])
        names = [g.name for g in groups]
        self.assertEqual(names, ["기호"])          # 2026-12-07: 문구 뺌, 기호는 한 묶음
        all_text = [b.text for g in groups for b in g.buttons]
        for ch in ["※", "℃", "₂", "(        )", "Ⅳ", "Ⅴ", "④", "⑤"]:
            self.assertIn(ch, all_text)
        for ch in ["⑥", "Ⅵ", "  끝.", "붙임과 같이"]:
            self.assertNotIn(ch, all_text)
        self.assertTrue(any(b.underline_blank for g in groups for b in g.buttons))

    def test_plain_and_dict_buttons(self):
        p = self.write({"묶음": [{"이름": "가", "버튼": ["※", {"이름": "끝.", "글자": "  끝."},
                                                    {"이름": "밑줄", "밑줄칸": 5}]}]})
        groups, problems = s.load_groups(p)
        b = groups[0].buttons
        self.assertEqual((b[0].label, b[0].text), ("※", "※"))
        self.assertEqual((b[1].label, b[1].text), ("끝.", "  끝."))
        self.assertEqual(b[2].underline_blank, 5)
        self.assertEqual(problems, [])

    def test_bad_items_skipped(self):
        p = self.write({"묶음": [{"이름": "가", "버튼": ["", 3, {"글자": "x"}, {"이름": "a", "밑줄칸": "많이"}, "○"]},
                                {"버튼": ["※"]}]})
        with self.assertLogs("hwp_helper", level="WARNING"):
            groups, problems = s.load_groups(p)
        self.assertEqual(len(groups), 1)
        self.assertEqual([b.text for b in groups[0].buttons], ["○"])
        self.assertEqual(len(problems), 5)

    def test_broken_file(self):
        p = self.write("{망가짐")
        with self.assertLogs("hwp_helper", level="ERROR"):
            groups, problems = s.load_groups(p)
        self.assertEqual(groups, [])
        self.assertTrue(problems)

    def test_real_file_tabs(self):
        """2026-12-07 사용자 요청: 기호 탭 하나뿐 (문구 탭 없음)."""
        groups, _ = s.load_groups()
        self.assertEqual([t for t, _ in s.tab_layout(groups)], ["기호"])

    def test_tab_layout_order_and_default(self):
        G = s.SymbolGroup
        groups = [G("a", [], "X"), G("b", []), G("c", [], "X"), G("d", [], "  ")]
        p = self.write({"묶음": [{"이름": "d", "탭": "  ", "버튼": []}, {"이름": "e", "탭": 3, "버튼": []}]})
        loaded, _ = s.load_groups(p)
        self.assertEqual([(t, [g.name for g in gs]) for t, gs in s.tab_layout(loaded)], [("d", ["d"]), ("e", ["e"])])
        self.assertEqual([t for t, _ in s.tab_layout(groups[:3])], ["X", "b"])

    def test_underline_count_limited(self):
        p = self.write({"묶음": [{"이름": "가", "버튼": [{"이름": "a", "밑줄칸": 500}]}]})
        groups, _ = s.load_groups(p)
        self.assertEqual(groups[0].buttons[0].underline_blank, 60)


if __name__ == "__main__":
    unittest.main()
