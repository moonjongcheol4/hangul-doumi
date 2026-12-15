"""서식 목록 읽기 테스트 (한글 없이 실행)."""
import json
import os
import tempfile
import unittest
from unittest import mock

from app.actions import styles as st


class StylesTest(unittest.TestCase):
    def write(self, data):
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False))
        self.addCleanup(os.remove, path)
        return path

    def test_real_file_matches_design(self):
        # 설계서: 한컴산뜻돋움 / 큰 제목 20pt / 소제목 12pt 굵게 / 본문 10pt
        styles, rule, problems = st.load(st.DEFAULT_PATH)
        self.assertEqual(problems, [])
        got = {s.name: (s.font, s.size_pt, s.bold) for s in styles}
        self.assertEqual(got["큰 제목"], ("한컴산뜻돋움", 20, True))
        self.assertEqual(got["소제목"], ("한컴산뜻돋움", 12, True))
        self.assertEqual(got["본문"], ("한컴산뜻돋움", 10, False))
        # 설계서: 문단 위아래 간격 0, 줄 간격 160%, 들여쓰기·빈 줄·배경색·글자색 정리
        self.assertEqual((rule.prev_pt, rule.next_pt, rule.line_spacing), (0, 0, 160))
        self.assertTrue(rule.no_indent and rule.drop_blank and rule.black_text and rule.no_background)

    def test_missing_keys_mean_untouched(self):
        p = self.write({"서식": [{"이름": "크기만", "크기": 11}]})
        styles, rule, problems = st.load(p)
        s = styles[0]
        self.assertEqual((s.font, s.bold, s.line_spacing, s.indent_pt), (None, None, None, None))
        self.assertEqual(s.size_pt, 11)
        self.assertEqual(rule, st.CleanupRule())   # 정리 규칙이 없으면 기본값
        self.assertEqual(problems, [])

    def test_bad_styles_skipped(self):
        p = self.write({"서식": [{"크기": 10}, {"이름": "a", "크기": "크게"}, {"이름": "b", "크기": 0},
                                {"이름": "c", "굵게": "네"}, {"이름": "d", "글꼴": " "},
                                {"이름": "e", "줄간격": 900}, "본문", {"이름": "ok", "줄간격": 180}],
                        "붙여넣은 글 정리": {"빈 줄 없애기": "응"}})
        with self.assertLogs("hwp_helper", level="WARNING"):
            styles, rule, problems = st.load(p)
        self.assertEqual([s.name for s in styles], ["ok"])
        self.assertEqual(styles[0].line_spacing, 180)
        self.assertEqual(len(problems), 8)
        self.assertEqual(rule, st.CleanupRule())

    def test_broken_or_missing_file(self):
        p = self.write("{망가짐")
        with self.assertLogs("hwp_helper", level="ERROR"):
            styles, rule, problems = st.load(p)
        self.assertEqual(styles, [])
        self.assertTrue(problems)
        styles, rule, problems = st.load(p + ".없음")
        self.assertEqual(styles, [])
        self.assertTrue(problems)


class UnifyTest(unittest.TestCase):
    def test_real_file(self):
        r, problems = st.load_unify(st.DEFAULT_PATH)
        self.assertEqual(problems, [])
        self.assertEqual((r.font, r.ratio, r.spacing, r.body_pt, r.sub_pt, r.table_pt, r.title_pt, r.line_spacing),
                         ("한컴산뜻돋움", 100, 0, 10, 12, 10, 14, 160))

    def test_decide_size(self):
        r = st.UnifyRule()
        self.assertEqual(st.decide_size(r, True, 11, False), 10)     # 본문 보통 글
        self.assertEqual(st.decide_size(r, True, 13, True), 12)      # 본문 굵은 문단 = 소제목
        self.assertEqual(st.decide_size(r, True, 11, None), 10)      # 굵게가 섞인 문단 ('가. 성과:' 만 굵게)
        self.assertIsNone(st.decide_size(r, True, 20, True))         # 큰 제목은 그대로
        self.assertIsNone(st.decide_size(r, True, 14, False))
        self.assertIsNone(st.decide_size(r, True, None, False))      # 크기가 섞인 문단은 그대로
        self.assertEqual(st.decide_size(r, False, 12, True), 10)     # 표 안: 굵어도 10
        self.assertIsNone(st.decide_size(r, False, 20, True))        # 표 안 큰 제목(제목 상자)은 그대로

    def _load(self, data):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            return st.load_unify(p)

    def test_bad_values_fall_back(self):
        r, problems = self._load({"문서 서식 통일": {"글꼴": "굴림", "본문 크기": "열", "장평": 999, "배경색 없애기": "예"}})
        self.assertEqual(r.font, "굴림")
        self.assertEqual((r.body_pt, r.ratio, r.no_background), (10, 100, True))
        self.assertEqual(len(problems), 3)

    def test_missing_section_and_file(self):
        r, problems = self._load({"서식": []})
        self.assertEqual((r, problems), (st.UnifyRule(), []))
        r, problems = st.load_unify(os.path.join(tempfile.gettempdir(), "없는파일_한글도우미.json"))
        self.assertEqual(r, st.UnifyRule())
        self.assertTrue(problems)


class SaveSettingsTest(unittest.TestCase):
    def test_roundtrip_keeps_notes(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "styles.json")
            with open(st.DEFAULT_PATH, encoding="utf-8-sig") as f:
                original = json.load(f)
            with open(p, "w", encoding="utf-8") as f:
                json.dump(original, f, ensure_ascii=False)
            styles, rule, _ = st.load(p)
            unify, _ = st.load_unify(p)
            styles[2].font, styles[2].size_pt = "맑은 고딕", 11
            unify.font, unify.body_pt, unify.black_text = "맑은 고딕", 11, False
            rule.line_spacing = 180
            st.save_settings(styles, rule, unify, p)
            styles2, rule2, problems = st.load(p)
            unify2, problems2 = st.load_unify(p)
            self.assertEqual((problems, problems2), ([], []))
            self.assertEqual(styles2, styles)
            self.assertEqual((rule2, unify2), (rule, unify))
            with open(p, encoding="utf-8") as f:
                saved = json.load(f)
            self.assertEqual(saved["설명"], original["설명"])                       # 설명 글 유지
            self.assertEqual(saved["문서 서식 통일"]["_설명"], original["문서 서식 통일"]["_설명"])
            self.assertTrue(os.path.isfile(p + ".bak"))                            # 원래 파일 백업
            with open(p + ".bak", encoding="utf-8") as f:
                self.assertEqual(json.load(f), original)

    def test_saved_values_live_outside_program_folder(self):
        """[설정]에서 바꾼 값은 프로그램 폴더가 아닌 곳에 → 샘 도구함이 폴더를 새로 바꿔도 남는다."""
        with open(st.DEFAULT_PATH, "rb") as f:
            before = f.read()
        with tempfile.TemporaryDirectory() as d, mock.patch.object(st, "USER_PATH", os.path.join(d, "새폴더", "styles.json")):
            styles, rule, problems = st.load()                 # 저장한 값이 없으면 처음 값
            self.assertEqual((styles, problems), (st.load(st.DEFAULT_PATH)[0], []))
            unify, _ = st.load_unify()
            styles[0].size_pt, unify.font = 22, "맑은 고딕"
            st.save_settings(styles, rule, unify)
            self.assertEqual(st.load()[0][0].size_pt, 22)
            self.assertEqual(st.load_unify()[0].font, "맑은 고딕")
            with open(st.USER_PATH, encoding="utf-8") as f:
                self.assertIn("설명", json.load(f))
            styles[0].size_pt = 24
            st.save_settings(styles, rule, unify)               # 두 번째 저장: 앞의 값은 .bak 으로
            self.assertEqual(st.load(st.USER_PATH + ".bak")[0][0].size_pt, 22)
            with open(st.USER_PATH, "w", encoding="utf-8") as f:
                f.write("{ 망가짐")
            with self.assertLogs("hwp_helper", level="WARNING"):
                styles, _r, problems = st.load()               # 망가지면 처음 값 + 알림
                self.assertEqual(st.load_unify()[0].font, st.load_unify(st.DEFAULT_PATH)[0].font)
            self.assertEqual(styles[0].size_pt, 20)
            self.assertEqual(len(problems), 1)
        with open(st.DEFAULT_PATH, "rb") as f:
            self.assertEqual(f.read(), before)                  # 프로그램 폴더의 파일은 그대로

    def test_save_when_file_broken(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "styles.json")
            with open(p, "w", encoding="utf-8") as f:
                f.write("{ 망가짐")
            st.save_settings([st.TextStyle("본문", "굴림", 10, False, 160)], st.CleanupRule(), st.UnifyRule(), p)
            styles, _r, problems = st.load(p)
            self.assertEqual(problems, [])
            self.assertEqual(styles[0].font, "굴림")


if __name__ == "__main__":
    unittest.main()
