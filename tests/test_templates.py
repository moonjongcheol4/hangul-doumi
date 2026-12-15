"""9단계 계획서·보고서 틀 목록 테스트 (한글 없이 실행)."""
import datetime
import json
import os
import tempfile
import unittest
import zipfile

from app.actions import templates as t


class TemplatesTest(unittest.TestCase):
    def test_real_list_all_files_exist(self):
        tpls, problems = t.load()
        self.assertEqual(problems, [])
        self.assertEqual([x.name for x in tpls],
                         ["교내 계획(안)", "부서 계획", "학운위 심의안", "결과 보고서", "회의록"])
        for x in tpls:
            self.assertTrue(os.path.isfile(x.path), x.path)
            self.assertTrue(x.path.lower().endswith(".hwpx"))

    def _section_text(self, path):
        with zipfile.ZipFile(path) as z:
            return "".join(z.read(n).decode("utf-8") for n in z.namelist()
                           if n.startswith("Contents/section") and n.endswith(".xml"))

    def test_real_files_have_year_marks_not_2026(self):
        """연도는 박아 두지 않고 {올해}·{학년도} 로 (부서 계획엔 연도가 없음)."""
        tpls, _ = t.load()
        for x in tpls:
            text = self._section_text(x.path)
            self.assertNotIn("2026", text, x.name)
            if x.name != "부서 계획":
                self.assertIn("{학년도}학년도", text, x.name)
                self.assertIn("{올해}", text, x.name)

    def test_prepare_fills_years(self):
        tpls, _ = t.load()
        meeting = [x for x in tpls if x.name == "회의록"][0]
        with tempfile.TemporaryDirectory() as d:
            out = t.prepare(meeting, datetime.date(2028, 2, 10), out_dir=d)
            self.assertTrue(out.startswith(d))
            text = self._section_text(out)
            self.assertIn("2027학년도", text)          # 2028년 2월 → 2027학년도
            self.assertIn("2028.", text)
            self.assertNotIn("{올해}", text)
            self.assertNotIn("{학년도}", text)
            with zipfile.ZipFile(out) as z:           # 한글이 읽을 수 있게 mimetype 이 맨 앞·압축 안 함
                first = z.infolist()[0]
                self.assertEqual((first.filename, first.compress_type), ("mimetype", zipfile.ZIP_STORED))
        self.assertIn("{학년도}", self._section_text(meeting.path))   # 원본은 그대로

    def test_prepare_hwp_just_copies(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "a.hwp")
            with open(src, "wb") as f:
                f.write("HWP{올해}".encode())
            out = t.prepare(t.DocTemplate("a", src), out_dir=os.path.join(d, "out"))
            with open(out, "rb") as f:
                self.assertEqual(f.read(), "HWP{올해}".encode())

    def test_text_width_real_files(self):
        # 틀 파일 = A4(59528) - 왼·오 30mm(8504) = 42520
        for x in t.load()[0]:
            self.assertEqual(t.text_width_of(self._section_text(x.path)), 42520, x.name)

    XML = ('<hp:pagePr landscape="WIDELY" width="1000" height="2000"><hp:margin header="0" footer="0" '
           'gutter="0" left="100" right="100" top="0" bottom="0"/></hp:pagePr>'
           '<hp:tbl id="1" colCnt="2"><hp:sz width="800" widthRelTo="ABSOLUTE"/>'
           '<hp:cellAddr colAddr="0" rowAddr="0"/><hp:cellSpan colSpan="1" rowSpan="1"/><hp:cellSz width="300" height="50"/>'
           '<hp:cellAddr colAddr="1" rowAddr="0"/><hp:cellSpan colSpan="1" rowSpan="1"/><hp:cellSz width="500" height="50"/></hp:tbl>'
           '<hp:p><hp:linesegarray><hp:lineseg horzsize="800"/></hp:linesegarray></hp:p>')

    def test_fit_tables_scales_widths_only(self):
        out = t.fit_tables(self.XML, 1200)          # 글자 영역 800 → 1200 (1.5배)
        self.assertIn('<hp:cellSz width="450" height="50"/>', out)
        self.assertIn('<hp:cellSz width="750" height="50"/>', out)
        self.assertIn('<hp:sz width="1200"', out)
        self.assertIn('width="1000" height="2000"', out)   # 용지 크기는 그대로
        self.assertIn('left="100" right="100"', out)       # 여백도 그대로
        self.assertNotIn("linesegarray", out)

    def test_fit_tables_caps_wide_table(self):
        wide = self.XML.replace('width="300"', 'width="400"')          # 표 900 > 글자 영역 800
        out = t.fit_tables(wide, 800)                                    # 같은 여백이라도 넘치는 표는 800 으로
        self.assertIn('<hp:cellSz width="356"', out)
        self.assertIn('<hp:cellSz width="444"', out)
        out = t.fit_tables(wide, 1200)                                   # 넓은 문서에서도 글자 영역(1200)까지만
        self.assertIn('<hp:cellSz width="533"', out)
        self.assertIn('<hp:cellSz width="667"', out)

    def test_fit_tables_counts_table_out_margin(self):
        # 표 바깥 여백 좌우 100씩 → 쓸 수 있는 너비 600. 틀 표 800(넘침)은 같은 여백에서도 600 으로 줄어듦
        xml = self.XML.replace('<hp:tbl id="1" colCnt="2">',
                               '<hp:tbl id="1" colCnt="2"><hp:outMargin left="100" right="100" top="0" bottom="0"/>')
        out = t.fit_tables(xml, 800)
        self.assertIn('<hp:cellSz width="225"', out)     # 300 × 600/800
        self.assertIn('<hp:cellSz width="375"', out)

    def test_fit_tables_same_or_unknown_width_unchanged(self):
        self.assertEqual(t.fit_tables(self.XML, 800), self.XML)
        self.assertEqual(t.fit_tables(self.XML, 804), self.XML)
        self.assertEqual(t.fit_tables(self.XML, None), self.XML)
        self.assertEqual(t.fit_tables("<hp:cellSz width=\"300\"/>", 1200), "<hp:cellSz width=\"300\"/>")

    def test_prepare_fits_real_file_to_narrow_page(self):
        # '좁게'(왼·오 10mm) 문서 = 59528 - 2*2835 = 53858 → 표 칸 너비 합이 그만큼 커짐
        import re
        tpl = [x for x in t.load()[0] if x.name == "학운위 심의안"][0]
        before = sum(map(int, re.findall(r'cellSz width="(\d+)"', self._section_text(tpl.path))))
        with tempfile.TemporaryDirectory() as d:
            out = t.prepare(tpl, out_dir=d, text_width=53858)
            after = sum(map(int, re.findall(r'cellSz width="(\d+)"', self._section_text(out))))
            self.assertGreater(before, 42520)           # 원래 틀 표가 글자 영역보다 조금 넓었음
            # 지금 문서 글자 영역 - 표 바깥 여백 좌우 0.5mm(141×2) 에 딱 맞춤 → 오른쪽이 여백 선을 넘지 않음
            self.assertLessEqual(abs(after - (53858 - 282)), 3)
            self.assertIn('left="8504"', self._section_text(out))

    def _load(self, data, files=()):
        with tempfile.TemporaryDirectory() as d:
            for f in files:
                open(os.path.join(d, f), "wb").close()
            p = os.path.join(d, "list.json")
            with open(p, "w", encoding="utf-8") as f:
                f.write(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False))
            return t.load(p, folder=d)

    def test_missing_file_skipped(self):
        tpls, problems = self._load({"틀": [{"이름": "가", "파일": "a.hwp"}, {"이름": "나", "파일": "없음.hwp"}]},
                                    files=["a.hwp"])
        self.assertEqual([x.name for x in tpls], ["가"])
        self.assertEqual(len(problems), 1)
        self.assertIn("없음.hwp", problems[0])

    def test_bad_entries_skipped(self):
        tpls, problems = self._load({"틀": ["글자", {"이름": "이름만"}, {"이름": "밖", "파일": "..\\a.hwp"}]},
                                    files=["a.hwp"])
        self.assertEqual(tpls, [])
        self.assertEqual(len(problems), 3)

    def test_broken_file(self):
        for data in ("{망가짐", "[]", '{"틀": "글자"}'):
            tpls, problems = self._load(data)
            self.assertEqual(tpls, [])
            self.assertTrue(problems)

    def test_no_file(self):
        tpls, problems = t.load(os.path.join(tempfile.gettempdir(), "없는파일_xyz.json"))
        self.assertEqual(tpls, [])
        self.assertTrue(problems)


class YearTest(unittest.TestCase):
    def test_school_year(self):
        """학년도는 3월 1일 시작: 1~2월은 지난해."""
        D = datetime.date
        self.assertEqual(t.school_year(D(2027, 2, 28)), 2026)
        self.assertEqual(t.school_year(D(2027, 1, 2)), 2026)
        self.assertEqual(t.school_year(D(2027, 3, 1)), 2027)
        self.assertEqual(t.school_year(D(2026, 12, 31)), 2026)
        self.assertEqual(t.fill_years("{학년도}학년도 ({올해}. 2. 5.)", D(2027, 2, 5)),
                         "2026학년도 (2027. 2. 5.)")


if __name__ == "__main__":
    unittest.main()
