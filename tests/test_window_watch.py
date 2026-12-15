"""활성 창 판단 규칙 테스트 (한글 없이 실행)."""
import unittest

from app import window_watch as w

RULES = {"hwp_programs": ["hwp.exe"], "browser_programs": ["chrome.exe", "msedge.exe"],
         "edufine_title_keywords": ["에듀파인", "기안"]}


class ClassifyTest(unittest.TestCase):
    def c(self, exe, title, pid=10):
        return w.classify(exe, title, pid, my_pid=1, rules=RULES)

    def test_hwp(self):
        self.assertEqual(self.c("Hwp.exe", "빈 문서 1 - 한글"), w.HWP)

    def test_hwp_dialog_title_any(self):
        self.assertEqual(self.c("hwp.exe", "글자 모양"), w.HWP)

    def test_edufine_browser(self):
        self.assertEqual(self.c("chrome.exe", "K-에듀파인 - Chrome"), w.EDUFINE)
        self.assertEqual(self.c("msedge.exe", "문서 기안"), w.EDUFINE)

    def test_other_browser_page(self):
        self.assertEqual(self.c("chrome.exe", "YouTube - Chrome"), w.OTHER)

    def test_keyword_in_non_browser(self):
        self.assertEqual(self.c("notepad.exe", "기안 메모.txt"), w.OTHER)

    def test_edufine_drafter_program(self):
        rules = dict(RULES, edufine_programs=["wxsclient.exe"])
        # 실제 학교 PC에서 확인한 기안기 창 (2026-12-07)
        self.assertEqual(w.classify("WXSClient.exe", "일반기안문 서식(결재4인,협조8인)_", 10, 1, rules), w.EDUFINE)
        self.assertEqual(w.classify("WXSClient.exe", "", 10, 1, rules), w.EDUFINE)

    def test_real_rules_only_hwp(self):
        """2026-12-15 사용자 요청: 공문 기능을 공문 도우미로 옮겼으므로 한글에서만 표시 (기안기·에듀파인 웹은 숨김)."""
        r = w.load_rules()
        self.assertEqual(w.classify("Hwp.exe", "빈 문서 1 - 한글", 10, 1, r), w.HWP)
        self.assertEqual(w.classify("WXSClient.exe", "일반기안문 서식(결재4인,협조8인)_", 10, 1, r), w.OTHER)
        self.assertEqual(w.classify("chrome.exe", "K-에듀파인 - Chrome", 10, 1, r), w.OTHER)

    def test_self(self):
        self.assertEqual(w.classify("python.exe", "한글 도우미", 1, 1, RULES), w.SELF)

    def test_rules_file_loads(self):
        r = w.load_rules()
        self.assertIn("hwp.exe", r["hwp_programs"])


if __name__ == "__main__":
    unittest.main()
