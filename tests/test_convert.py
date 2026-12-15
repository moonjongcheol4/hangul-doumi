"""금액·날짜 변환 테스트 (한글 없이 실행)."""
import unittest
from datetime import date

from app.actions import convert as c


class MoneyTest(unittest.TestCase):
    def test_real_examples_from_design(self):
        # 설계서·실제 공문에 나온 예
        self.assertEqual(c.convert_money("416690"), (True, "금416,690원(금사십일만육천육백구십원)"))
        self.assertEqual(c.convert_money("416,690"), (True, "금416,690원(금사십일만육천육백구십원)"))
        self.assertEqual(c.convert_money("14210890"), (True, "금14,210,890원(금일천사백이십일만팔백구십원)"))
        self.assertEqual(c.convert_money("157,900"), (True, "금157,900원(금십오만칠천구백원)"))

    def test_korean_reading(self):
        cases = {
            1: "일", 10: "십", 11: "십일", 100: "백", 110: "백십", 1000: "일천", 1001: "일천일",
            10000: "일만", 10500: "일만오백", 40700: "사만칠백", 100000: "십만",
            1000000: "백만", 10000000: "일천만", 100000000: "일억", 120000000: "일억이천만",
            1000010000: "십억일만", 3_0000_0000_0005: "삼조오",
        }
        for n, want in cases.items():
            with self.subTest(n=n):
                self.assertEqual(c.number_to_korean(n), want)

    def test_option_no_il_before_cheon(self):
        self.assertEqual(c.number_to_korean(14210890, il_before_cheon=False), "천사백이십일만팔백구십")

    def test_option_jeong(self):
        self.assertEqual(c.convert_money("157900", jeong=True), (True, "금157,900원(금십오만칠천구백원정)"))

    def test_accepts_won_and_geum(self):
        for t in ["금416,690원", "416,690원", " 416690 ", "금 416690", "416,690원정"]:
            with self.subTest(t=t):
                self.assertEqual(c.convert_money(t)[1], "금416,690원(금사십일만육천육백구십원)")

    def test_already_converted_again(self):
        done = "금416,690원(금사십일만육천육백구십원)"
        self.assertEqual(c.convert_money(done), (True, done))

    def test_errors(self):
        self.assertEqual(c.convert_money("")[0], False)
        self.assertIn("마침표", c.convert_money("금40.700원")[1])   # 실제 공문에서 발견된 실수
        self.assertIn("쉼표", c.convert_money("41,6690")[1])
        self.assertFalse(c.convert_money("0")[0])
        self.assertFalse(c.convert_money("사만원")[0])
        self.assertFalse(c.convert_money("12.5")[0])
        self.assertFalse(c.convert_money("-500")[0])
        self.assertFalse(c.convert_money("1" + "0" * 16)[0])


class DateTest(unittest.TestCase):
    TODAY = date(2026, 12, 7)

    def conv(self, t):
        return c.convert_date(t, today=self.TODAY)

    def test_design_examples(self):
        for t in ["6/10", "6.10", "2026-6-10"]:
            with self.subTest(t=t):
                self.assertEqual(self.conv(t), (True, "2026. 6. 10.(수)"))

    def test_more_shapes(self):
        for t in ["2026.6.10", "2026. 6. 10.", "2026/06/10", "06/10", "6. 10.", "6월 10일",
                  "2026년 6월 10일", " 6/10 "]:
            with self.subTest(t=t):
                self.assertEqual(self.conv(t), (True, "2026. 6. 10.(수)"))

    def test_weekday_recomputed(self):
        # 틀린 요일이 붙어 있어도 다시 계산
        self.assertEqual(self.conv("2026. 6. 10.(목)"), (True, "2026. 6. 10.(수)"))
        self.assertEqual(self.conv("6/10(수요일)"), (True, "2026. 6. 10.(수)"))

    def test_weekdays(self):
        self.assertEqual(self.conv("2026-3-24")[1], "2026. 3. 24.(화)")   # 관련 공문 날짜
        self.assertEqual(self.conv("2026-2-27")[1], "2026. 2. 27.(금)")
        self.assertEqual(self.conv("2027-1-3")[1], "2027. 1. 3.(일)")
        self.assertEqual(self.conv("2028-2-29")[1], "2028. 2. 29.(화)")   # 윤년

    def test_year_omitted_uses_this_year(self):
        self.assertEqual(self.conv("1/5")[1], "2026. 1. 5.(월)")

    def test_errors(self):
        self.assertIn("없는 날짜", self.conv("2/30")[1])
        self.assertIn("없는 날짜", self.conv("13/1")[1])
        self.assertFalse(self.conv("")[0])
        self.assertFalse(self.conv("내일")[0])
        self.assertFalse(self.conv("416690")[0])
        self.assertFalse(self.conv("6/10/2026")[0])


if __name__ == "__main__":
    unittest.main()
