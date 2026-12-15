"""활성 창 감지: 지금 맨 앞 창이 한글인지 판단한다.
(에듀파인 기안기도 알아볼 수 있지만, 2026-12-15부터 규칙 파일에서 빼서 한글에서만 패널이 보인다)

판단 규칙은 data/window_rules.json 에 있다 (코드에 박지 않음).
"""
import json
import os

import psutil
import win32gui
import win32process

from app.logger import get_logger
from app.paths import ROOT

log = get_logger()

RULES_PATH = os.path.join(ROOT,
                          "data", "window_rules.json")

# 판단 결과
HWP, EDUFINE, SELF, OTHER, NONE = "hwp", "edufine", "self", "other", "none"


def load_rules(path=RULES_PATH):
    try:
        with open(path, encoding="utf-8-sig") as f:
            r = json.load(f)
        return {
            "hwp_programs": [s.lower() for s in r.get("hwp_programs", ["hwp.exe"])],
            "browser_programs": [s.lower() for s in r.get("browser_programs", [])],
            "edufine_title_keywords": list(r.get("edufine_title_keywords", [])),
            # 에듀파인 기안기처럼 브라우저 밖에서 따로 뜨는 프로그램 (제목 상관없이 기안기로 봄)
            "edufine_programs": [s.lower() for s in r.get("edufine_programs", [])],
        }
    except Exception:  # noqa: BLE001
        log.exception("창 규칙 파일을 읽지 못해 기본값 사용: %s", path)
        return {"hwp_programs": ["hwp.exe"], "browser_programs": [], "edufine_title_keywords": [],
                "edufine_programs": []}


def classify(exe: str, title: str, pid: int, my_pid: int, rules: dict) -> str:
    """창 정보로 종류를 판단한다 (한글 없이 테스트 가능한 순수 함수)."""
    if pid == my_pid:
        return SELF
    exe = (exe or "").lower()
    if exe in rules["hwp_programs"]:
        return HWP
    if exe in rules.get("edufine_programs", []):
        return EDUFINE
    if exe in rules["browser_programs"] and any(k in (title or "") for k in rules["edufine_title_keywords"]):
        return EDUFINE
    return OTHER


class WindowWatch:
    def __init__(self):
        self.rules = load_rules()
        self.my_pid = os.getpid()
        self._exe_cache = {}

    def _exe_name(self, pid):
        if pid not in self._exe_cache:
            try:
                self._exe_cache[pid] = psutil.Process(pid).name()
            except Exception:  # noqa: BLE001
                return ""
            if len(self._exe_cache) > 200:
                self._exe_cache.clear()
        return self._exe_cache[pid]

    def foreground_kind(self):
        """(종류, 창 제목) 을 돌려준다."""
        try:
            hwnd = win32gui.GetForegroundWindow()
            if not hwnd:
                return NONE, ""
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            title = win32gui.GetWindowText(hwnd)
            return classify(self._exe_name(pid), title, pid, self.my_pid, self.rules), title
        except Exception:  # noqa: BLE001
            log.exception("활성 창 확인 실패")
            return NONE, ""
