"""표 버튼 목록 불러오기 테스트 (한글 없이 실행)."""
import json
import os
import tempfile
import unittest

from app.actions import table as t


class TableTest(unittest.TestCase):
    def write(self, data):
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False))
        self.addCleanup(os.remove, path)
        return path

    def test_width_index(self):
        # 6단계 실험으로 확인한 번호: 0.12mm=1, 0.4mm=6, 0.5mm=7
        self.assertEqual(t.width_index(0.12), 1)
        self.assertEqual(t.width_index("0.4"), 6)
        self.assertEqual(t.width_index(0.5), 7)
        self.assertEqual(t.width_index(1), 10)
        for bad in (0.13, "굵게", None):
            with self.assertRaises(ValueError):
                t.width_index(bad)

    def test_line_type(self):
        self.assertEqual(t.line_type("실선"), 1)
        self.assertEqual(t.line_type("점선"), 3)
        self.assertEqual(t.line_type("이중선"), 8)
        self.assertEqual(t.line_type("긴 점선"), 2)
        self.assertEqual(t.line_type("없음"), 0)
        with self.assertRaises(ValueError):
            t.line_type("물결")

    def test_border_change(self):
        double, solid, dot, none = 8, 1, 3, 0
        # 얇은 실선 → 이중선: 두 줄이 보이게 0.5mm. 이미 더 굵으면 그대로
        self.assertEqual(t.border_change(solid, 1, double, None), (double, 7))
        self.assertEqual(t.border_change(solid, 10, double, None), (double, None))
        # 이중선 → 실선·점선: 이중선 때문에 커진 굵기도 되돌림
        self.assertEqual(t.border_change(double, 7, solid, None), (solid, 1))
        self.assertEqual(t.border_change(double, 7, dot, None), (dot, 1))
        self.assertEqual(t.border_change(solid, 6, dot, None), (dot, None))
        # 굵기 단추: 이중선·선 없음·섞인 곳은 실선으로, 점선은 점선 그대로
        self.assertEqual(t.border_change(double, 7, None, 6), (solid, 6))
        self.assertEqual(t.border_change(none, 1, None, 6), (solid, 6))
        self.assertEqual(t.border_change(None, None, None, 6), (solid, 6))
        self.assertEqual(t.border_change(dot, 1, None, 6), (None, 6))
        # 칸마다 선이 달라도 건너뛰지 않음
        self.assertEqual(t.border_change(None, None, double, None), (double, 7))
        self.assertEqual(t.border_change(None, None, solid, None), (solid, 1))
        self.assertEqual(t.border_change(None, 6, solid, None), (solid, None))
        self.assertEqual(t.border_change(double, 7, none, None), (none, None))

    def test_real_file_loads(self):
        groups, problems = t.load_groups()
        self.assertEqual(problems, [])
        acts = {b.action for g in groups for b in g.buttons}
        # 설계서 F: 합치기·나누기·줄칸 추가삭제·너비높이·테두리·제목 줄·안 여백 모두 있어야 함
        self.assertEqual(acts, set(t.ACTIONS))
        outer = [b for g in groups for b in g.buttons if b.label == "바깥 굵게"][0]
        self.assertEqual(outer.params, {"outer": 6, "inner": 1})

    def test_button_params(self):
        p = self.write({"묶음": [{"이름": "가", "버튼": [
            {"이름": "a", "동작": "나누기", "줄": 1, "칸": 3},
            {"이름": "b", "동작": "줄넣기", "위치": "위"},
            {"이름": "c", "동작": "테두리", "굵기": 0.5, "선": "점선"},
            {"이름": "d", "동작": "제목줄", "배경색": "#FF0080", "굵게": False},
            {"이름": "e", "동작": "안여백", "왼쪽": 1, "위": 0},
            {"이름": "f", "동작": "칸 넣기"},
        ]}]})
        groups, problems = t.load_groups(p)
        self.assertEqual(problems, [])
        b = groups[0].buttons
        self.assertEqual(b[0].params, {"rows": 1, "cols": 3})
        self.assertEqual(b[1].params, {"where": "위"})
        self.assertEqual(b[2].params, {"outer": 7, "inner": 7, "line": 3})
        self.assertEqual(b[3].params, {"rgb": (255, 0, 128), "center": True, "bold": False})
        self.assertEqual(b[4].params, {"left": 1.0, "right": 1.8, "top": 0.0, "bottom": 0.5})
        self.assertEqual((b[5].action, b[5].params), ("칸넣기", {"where": "오른쪽"}))

    def test_edge_buttons(self):
        groups, _ = t.load_groups()
        edges = [b.params["edge"] for g in groups for b in g.buttons if b.action == "선고르기"]
        self.assertEqual(set(edges), set(t.EDGE_NAMES) | {"전체"})
        p = self.write({"묶음": [{"이름": "가", "버튼": [
            {"이름": "a", "동작": "선고르기", "쪽": "안쪽 가로"},
            {"이름": "b", "동작": "선고르기", "쪽": "가운데"},
        ]}]})
        with self.assertLogs("hwp_helper", level="WARNING"):
            groups, problems = t.load_groups(p)
        self.assertEqual([b.params for b in groups[0].buttons], [{"edge": "안쪽가로"}])
        self.assertEqual(len(problems), 1)

    def test_bad_buttons_skipped(self):
        p = self.write({"묶음": [{"이름": "가", "버튼": [
            {"이름": "x", "동작": "날기"},
            {"동작": "합치기"},
            {"이름": "y", "동작": "테두리", "굵기": 0.33},
            {"이름": "z", "동작": "테두리"},
            {"이름": "w", "동작": "나누기", "줄": 1, "칸": 1},
            {"이름": "v", "동작": "제목줄", "배경색": "회색"},
            {"이름": "u", "동작": "줄넣기", "위치": "왼쪽"},
            {"이름": "ok", "동작": "합치기"},
        ]}]})
        with self.assertLogs("hwp_helper", level="WARNING"):
            groups, problems = t.load_groups(p)
        self.assertEqual([b.label for b in groups[0].buttons], ["ok"])
        self.assertEqual(len(problems), 7)

    def test_broken_or_missing_file(self):
        p = self.write("{망가짐")
        with self.assertLogs("hwp_helper", level="ERROR"):
            groups, problems = t.load_groups(p)
        self.assertEqual(groups, [])
        self.assertTrue(problems)
        groups, problems = t.load_groups(p + ".없음")
        self.assertEqual(groups, [])
        self.assertTrue(problems)


if __name__ == "__main__":
    unittest.main()
