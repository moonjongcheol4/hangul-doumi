"""메모장으로 목록 파일을 잘못 고쳐도 프로그램이 멈추지 않는지 (한글 없이 실행).

멈추면 패널이 아예 켜지지 않으므로, 틀린 부분만 건너뛰고 '문제 목록'으로 알려 줘야 한다.
"""
import json
import os
import tempfile
import unittest

from app.actions import styles, symbols, table, templates

LOADERS = {
    "표": table.load_groups,
    "서식": lambda p: styles.load(p)[::2],      # (서식, 규칙, 문제) → (서식, 문제)
    "계획서·보고서 틀": templates.load,
    "특수문자": symbols.load_groups,
}

BROKEN = {
    "맨 바깥이 목록": [1, 2],
    "맨 바깥이 글자": "안녕",
    "목록 자리에 글자": {"묶음": "x", "서식": "x", "틀": "x"},
    "목록 자리에 숫자": {"묶음": 5, "서식": 5, "틀": 5},
    "묶음이 글자": {"묶음": ["x"], "서식": ["x"], "틀": ["x"]},
    "버튼 자리에 글자": {"묶음": [{"이름": "a", "버튼": "x"}]},
    "버튼 자리에 숫자": {"묶음": [{"이름": "a", "버튼": 3}]},
}


class BrokenFilesTest(unittest.TestCase):
    def write(self, data):
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        self.addCleanup(os.remove, path)
        return path

    def test_never_crash(self):
        for case, data in BROKEN.items():
            path = self.write(data)
            for name, load in LOADERS.items():
                with self.subTest(파일=name, 경우=case):
                    items, problems = load(path)       # 여기서 멈추면 실패
                    self.assertIsInstance(items, list)
                    self.assertIsInstance(problems, list)

    def test_problem_is_reported(self):
        path = self.write({"묶음": 5, "서식": 5, "틀": 5})
        for name, load in LOADERS.items():
            with self.subTest(파일=name):
                self.assertTrue(load(path)[1], "고장 난 곳을 문제 목록으로 알려 줘야 함")


if __name__ == "__main__":
    unittest.main()
