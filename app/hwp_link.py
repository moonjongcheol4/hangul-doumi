"""한글(HWP) 연결 — 한글을 조작하는 코드는 모두 이 파일에만 둔다.

0단계에서 확인한 사실 (한글 2018, 10.0.0.14910):
- win32com.client.GetActiveObject("HWPFrame.HwpObject") 는 실패한다.
- 대신 실행 중인 한글은 윈도우 ROT(실행 객체 목록)에 "!HwpObject.100.1" 같은
  이름으로 등록되어 있어, 이 목록에서 찾아 연결한다.
- 이름 뒤 숫자(100 = 2018)는 버전마다 다르므로 "!HwpObject." 로 시작하는지만 본다.
- 함수 인자는 생략할 수 없다 (예: MovePos(3) 는 오류, MovePos(3, 0, 0) 은 됨).

모든 함수는 (성공여부, 메시지) 를 돌려주고, 실패 이유를 로그에 남긴다.
"""
import ctypes
import os
import shutil
import tempfile
import time
from ctypes import wintypes

import pythoncom
import win32clipboard
import win32com.client
import win32gui
import win32process

from app.actions.table import border_change
from app.logger import get_logger

log = get_logger()


class _GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("hwndActive", wintypes.HWND), ("hwndFocus", wintypes.HWND),
                ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
                ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND),
                ("rcCaret", wintypes.RECT)]


def _open_clipboard(tries=10):
    """다른 프로그램이 클립보드를 잡고 있으면 잠깐 기다렸다 다시 시도."""
    for _ in range(tries):
        try:
            win32clipboard.OpenClipboard()
            return True
        except Exception:  # noqa: BLE001
            time.sleep(0.02)
    return False


def _clipboard_get_text():
    """클립보드의 글자를 읽는다. 글자가 아니면(그림 등) None."""
    if not _open_clipboard():
        return None
    try:
        if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
            return win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
        return None
    finally:
        win32clipboard.CloseClipboard()


def _clipboard_set_text(text):
    if not _open_clipboard():
        return False
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardText(text, win32clipboard.CF_UNICODETEXT)
        return True
    finally:
        win32clipboard.CloseClipboard()


def _active_hwp_caption():
    """맨 앞 한글 창 제목에서 문서 이름만 뽑는다 (예: '빈 문서 1 - 한글' → '빈 문서 1')."""
    found = []

    def each(h, _):
        t = win32gui.GetWindowText(h)
        if win32gui.IsWindowVisible(h) and t.endswith(" - 한글"):
            found.append(t[: -len(" - 한글")])
    try:
        win32gui.EnumWindows(each, None)   # 위(맨 앞) 창부터 순서대로 나옴
    except Exception:  # noqa: BLE001
        log.exception("한글 창 제목 읽기 실패")
    return found[0] if found else ""


def _clipboard_clear():
    if _open_clipboard():
        try:
            win32clipboard.EmptyClipboard()
        finally:
            win32clipboard.CloseClipboard()


class HwpLink:
    def __init__(self):
        self.hwp = None

    # ── 연결 ─────────────────────────────────────────────
    def connect(self):
        """실행 중인 한글을 찾아 연결한다."""
        try:
            pythoncom.CoInitialize()
            ctx = pythoncom.CreateBindCtx(0)
            rot = pythoncom.GetRunningObjectTable()
            for moniker in rot:
                name = moniker.GetDisplayName(ctx, None)
                if name.startswith("!HwpObject."):
                    obj = rot.GetObject(moniker)
                    self.hwp = win32com.client.Dispatch(
                        obj.QueryInterface(pythoncom.IID_IDispatch))
                    log.info("한글 연결 성공: %s", name)
                    return True, "한글 연결됨"
            self.hwp = None
            return False, "한글 대기 중 (실행 중인 한글을 찾지 못함)"
        except Exception as e:  # noqa: BLE001
            self.hwp = None
            log.exception("한글 연결 실패")
            return False, f"실패: 한글 연결 오류 ({e})"

    @staticmethod
    def is_running():
        """한글이 실행 중인지 (실행 객체 목록에 있는지) 가볍게 확인. 한글 명령은 보내지 않는다."""
        try:
            pythoncom.CoInitialize()
            ctx = pythoncom.CreateBindCtx(0)
            for moniker in pythoncom.GetRunningObjectTable():
                if moniker.GetDisplayName(ctx, None).startswith("!HwpObject."):
                    return True
            return False
        except Exception:  # noqa: BLE001
            log.exception("한글 실행 여부 확인 실패")
            return False

    def check(self):
        """주기적으로 부르는 연결 상태 확인. (연결여부, 상태 문구)"""
        if not self.is_running():
            if self.hwp is not None:
                log.info("한글이 꺼짐 → 대기 중")
            self.hwp = None
            return False, "한글 대기 중"
        if self.hwp is None:
            ok, _ = self.connect()
            return ok, ("한글 연결됨" if ok else "한글 대기 중")
        return True, "한글 연결됨"

    def diagnose(self):
        """연결 진단: 한글 버전, 연결 여부, 현재 문서 제목."""
        ok, msg = self.connect()   # 진단은 항상 새로 연결해 본다
        if not ok:
            return False, f"연결 실패 — {msg}"
        try:
            path = self.hwp.Path
            title = os.path.basename(path) if path else _active_hwp_caption() or "(저장 안 된 새 문서)"
            return True, f"연결 성공 / 한글 {self.hwp.Version} / 문서: {title}"
        except Exception as e:  # noqa: BLE001
            log.exception("진단 실패")
            return False, f"실패: 진단 오류 ({e})"

    # ── 입력 ─────────────────────────────────────────────
    def commit_composition(self):
        """한글 자모 조합 중인 글자(예: '요'를 치는 중)를 확정한다.

        한글 2018은 윈도우 입력기 대신 자체 조합기를 쓴다 (입력기 API로는 안 보임).
        조합 중에 글자를 넣으면 조합 글자 '앞'에 들어가고, 이어 치는 글자가 넣은 글자를 덮는다.
        → 편집 창의 포커스를 '진짜로' 부모 창으로 옮겼다가 돌려놓으면 확정된다.
          (WM_KILLFOCUS 메시지만 보내는 방법은 화면만 바뀌고 내부는 그대로라 실패했음)
        한글 편집 창이 포커스를 갖고 있을 때만 동작하고, 아니면 아무것도 안 한다.
        """
        try:
            user32 = ctypes.windll.user32
            fg = user32.GetForegroundWindow()
            tid, _ = win32process.GetWindowThreadProcessId(fg)
            info = _GUITHREADINFO(cbSize=ctypes.sizeof(_GUITHREADINFO))
            if not user32.GetGUIThreadInfo(tid, ctypes.byref(info)):
                return False
            edit = info.hwndFocus
            if not edit or win32gui.GetClassName(edit) != "HwpMainEditWnd":
                return False
            me = ctypes.windll.kernel32.GetCurrentThreadId()
            user32.AttachThreadInput(me, tid, True)
            try:
                user32.SetFocus(win32gui.GetParent(edit))
                user32.SetFocus(edit)
            finally:
                user32.AttachThreadInput(me, tid, False)
            return True
        except Exception:  # noqa: BLE001
            log.exception("조합 글자 확정 실패")
            return False

    def insert_text(self, text: str):
        """커서 위치에 글자를 넣는다.

        한글 2018은 연달아 입력한 글자(InsertText 포함)를 Ctrl+Z 한 번에 통째로 지운다.
        붙여넣기는 따로 기록되므로, 클립보드에 잠깐 넣고 '붙여넣기'로 넣는다.
        원래 클립보드의 글자는 끝난 뒤 되돌려 놓는다.
        (SetPos·커서 이동 명령으로 묶음을 끊는 방법은 시험해 보니 안 됐음)
        """
        if self.hwp is None:
            return False, "실패: 한글에 연결되지 않음"
        self.commit_composition()
        try:
            old = _clipboard_get_text()
            if not _clipboard_set_text(text):
                log.warning("클립보드를 쓸 수 없어 InsertText로 넣음 (Ctrl+Z가 앞 글자와 묶일 수 있음)")
                return self._insert_text_action(text)
            try:
                self.hwp.Run("Paste")
            finally:
                if old is not None:
                    _clipboard_set_text(old)
                else:
                    _clipboard_clear()
            return True, "완료!"
        except Exception as e:  # noqa: BLE001
            log.exception("붙여넣기 입력 오류 (text=%r)", text)
            return False, f"실패: 입력 오류 ({e})"

    def _set_underline(self, on: bool) -> bool:
        """커서 자리(또는 선택 영역)의 밑줄을 켜거나 끈다. 선택이 없으면 '앞으로 칠 글자'에 적용된다."""
        act = self.hwp.CreateAction("CharShape")
        pset = act.CreateSet()
        act.GetDefault(pset)
        pset.SetItem("UnderlineType", 1 if on else 0)
        return bool(act.Execute(pset))

    def _cursor_font(self):
        """커서 자리의 (한글 글꼴 이름, 크기 pt). 못 읽으면 (None, None)."""
        try:
            act = self.hwp.CreateAction("CharShape")
            pset = act.CreateSet()
            act.GetDefault(pset)
            face = pset.Item("FaceNameHangul")
            height = pset.Item("Height")          # 1/100 pt 단위 (10pt → 1000)
            return face, (height / 100 if height else None)
        except Exception:  # noqa: BLE001
            log.exception("커서 글자 모양 읽기 실패")
            return None, None

    def insert_underline_blank(self, count: int):
        """밑줄 친 빈칸(공백 count개)을 넣는다.

        3단계 실험 결과 (한글 2018):
        - '밑줄 켜기 → 공백 → 밑줄 끄기'는 켜기·끄기가 각각 기록돼 되돌리기가 Ctrl+Z 3번.
        - 밑줄 친 공백을 작은 HTML 조각으로 SetTextFile(..., "insertfile")로 끼워 넣으면 '켜기' 기록이 없다.
          단, 커서가 빈칸 '앞'에 남으므로 빈칸 수만큼 오른쪽으로 옮긴다.
          옮긴 자리는 앞 글자(밑줄)를 따라가므로 밑줄을 한 번 꺼야 한다 → 되돌리기 Ctrl+Z 2번
          (첫 번은 '밑줄 끄기'라 화면 변화 없음). InsertFile(html 파일)도 커서가 앞에 남아 같았음.
        - HTML 기본 글꼴(굴림)로 바뀌지 않도록 지금 커서의 글꼴·크기를 같이 적어 준다.
        """
        if self.hwp is None:
            return False, "실패: 한글에 연결되지 않음"
        self.commit_composition()
        try:
            face, size = self._cursor_font()
            style = ""
            if face:
                style += f"font-family:'{face.replace(chr(39), '')}';"
            if size:
                style += f"font-size:{size:g}pt;"
            html = ("<html><body><!--StartFragment-->"
                    f"<span style=\"{style}\"><u>{'&nbsp;' * count}</u></span>"
                    "<!--EndFragment--></body></html>")
            if not self.hwp.SetTextFile(html, "HTML", "insertfile"):
                log.error("밑줄 빈칸 SetTextFile 결과 실패")
                return False, "실패: 한글이 밑줄 빈칸을 거부함"
            for _ in range(count):           # 커서를 빈칸 뒤로
                self.hwp.Run("MoveRight")
            if not self._set_underline(False):
                log.error("밑줄 끄기 실패 — 뒤에 치는 글자에 밑줄이 붙을 수 있음")
                return False, "실패: 밑줄을 끄지 못함 (Ctrl+U로 꺼 주세요)"
            return True, "완료!"
        except Exception as e:  # noqa: BLE001
            log.exception("밑줄 빈칸 오류")
            return False, f"실패: 밑줄 빈칸 오류 ({e})"

    def _insert_text_action(self, text: str):
        try:
            act = self.hwp.CreateAction("InsertText")
            pset = act.CreateSet()
            act.GetDefault(pset)
            pset.SetItem("Text", text)
            if act.Execute(pset):
                return True, "완료!"
            log.error("InsertText 실행 결과 False (text=%r)", text)
            return False, "실패: 한글이 입력을 거부함"
        except Exception as e:  # noqa: BLE001
            log.exception("InsertText 오류")
            return False, f"실패: 입력 오류 ({e})"

    NO_COLOR = 0xFFFFFFFF   # 한글에서 '색 없음'

    def set_markpen(self, color_hex):
        """선택 영역에 형광펜을 칠한다. color_hex=None 이면 형광펜을 뺀다.

        5단계 실험 결과 (한글 2018):
        - 형광펜은 'MarkPenShape' 명령, 항목은 'Color' 하나. 색 없음(0xFFFFFFFF)을 넣으면 빠진다.
        - 넣기·빼기 모두 Ctrl+Z 1번에 되돌아간다.
        - '글자 음영'(CharShape ShadeColor)은 눈으로는 비슷하지만 다른 기능이라 형광펜 빼기로 안 지워진다.
        """
        if self.hwp is None:
            return False, "실패: 한글에 연결되지 않음"
        self.commit_composition()
        try:
            if not self.hwp.SelectionMode:
                return False, "형광펜을 " + ("칠할" if color_hex else "뺄") + " 글자를 먼저 선택하세요"
            if color_hex:
                c = color_hex.lstrip("#")
                color = self.hwp.RGBColor(int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))
            else:
                color = self.NO_COLOR
            act = self.hwp.CreateAction("MarkPenShape")
            pset = act.CreateSet()
            act.GetDefault(pset)
            pset.SetItem("Color", color)
            if act.Execute(pset):
                return True, "완료!"
            log.error("MarkPenShape 실행 결과 False (color=%r)", color_hex)
            return False, "실패: 한글이 형광펜 명령을 거부함"
        except Exception as e:  # noqa: BLE001
            log.exception("형광펜 오류")
            return False, f"실패: 형광펜 오류 ({e})"

    def get_selected_text(self):
        """선택한 글자를 읽는다. (성공, 글자 또는 실패 이유)

        4단계 실험 결과 (한글 2018):
        - GetTextFile("TEXT", "saveblock") 은 ◦☑✎ 같은 기호를 '&#9702;' 처럼 바꿔서 돌려준다.
          → "UNICODE" 형식을 쓰면 글자 그대로 나온다.
        - 선택이 없으면 SelectionMode 가 0 이고 결과는 None.
        - 선택한 상태에서 붙여넣기(insert_text)를 하면 선택 글자가 바뀌고, Ctrl+Z 1번에 원래대로 돌아온다.
        """
        if self.hwp is None:
            return False, "실패: 한글에 연결되지 않음"
        self.commit_composition()
        try:
            if not self.hwp.SelectionMode:
                return False, "바꿀 글자를 먼저 마우스로 선택하세요"
            text = self.hwp.GetTextFile("UNICODE", "saveblock")
            if not text or not text.strip():
                return False, "선택한 곳에 글자가 없어요"
            return True, text.strip("\r\n")
        except Exception as e:  # noqa: BLE001
            log.exception("선택 글자 읽기 오류")
            return False, f"실패: 선택 글자 읽기 오류 ({e})"

    def get_all_text(self):
        """문서 전체 글자를 읽는다 (점검·확인용)."""
        if self.hwp is None:
            return False, ""
        try:
            return True, self.hwp.GetTextFile("TEXT", "")
        except Exception as e:  # noqa: BLE001
            log.exception("GetTextFile 오류")
            return False, f"실패: 읽기 오류 ({e})"

    # ── 6단계: 표 ─────────────────────────────────────────
    # 6단계 실험 결과 (한글 2018):
    # - 커서가 표 칸 안이면 ParentCtrl.CtrlID == "tbl"
    # - SelectionMode: 글자 선택 1, 칸 1개 선택(F5) 3, 여러 칸 선택 19 → 칸 선택은 2번 비트로 구분
    # - F5 3번 = TableCellBlock, TableCellBlockExtend, TableCellBlockExtend → 모든 칸 선택
    #   TableCellBlockRow → 커서가 있는 줄 선택
    # - 여러 칸을 선택하고 CellBorderFill 의 BorderType/Width(Left·Right·Top·Bottom)를 바꾸면 '바깥'만 바뀜.
    #   이때만 생기는 TypeHorz/TypeVert/WidthHorz/WidthVert 로 '안쪽' 선을 바꿈. 바깥+안쪽이 Ctrl+Z 1번.
    # - 선택 칸의 현재 선 값은 GetDefault 로 바깥·안쪽 따로 정확히 읽힘
    # - ApplyTo=3 은 한글 안에서 오류가 나므로 쓰지 않음
    # - Run(...) 은 이 연결 방식에서 결과가 항상 None 이라 성공 여부를 못 받음 → 미리 표 안인지 검사
    # - 안 여백: TablePropertyDialog 의 CellMarginLeft…(표 전체) + ShapeTableCell.HasMargin=0(칸마다 따로 준 여백 풀기)

    def _in_table(self):
        pc = self.hwp.ParentCtrl
        return pc is not None and pc.CtrlID == "tbl"

    def _table_do(self, what, func, scope="cell"):
        """표 명령 공통 처리. func() 가 False 를 돌려주면 실패, 글자를 돌려주면 그 글자를 안내 문구로 보여 준다.

        scope: "cell"  → 지금 커서·선택 그대로
               "block" → 칸을 2개 이상 선택해야 함
               "table" → 칸 선택이 없으면 표 전체를 잠깐 선택해서 실행
               "row"   → 칸 선택이 없으면 커서가 있는 줄을 잠깐 선택해서 실행
               "all"   → 언제나 표 전체를 선택해서 실행
        """
        if self.hwp is None:
            return False, "실패: 한글에 연결되지 않음"
        self.commit_composition()
        h = self.hwp
        try:
            if not self._in_table():
                return False, "표 안(칸 안)에 커서를 두고 누르세요"
            mode = h.SelectionMode
            cell_block = bool(mode & 2)
            if scope == "block" and mode != 19:
                return False, f"{what}: 칸을 2개 이상 먼저 선택하세요 (마우스로 끌거나 F5)"
            auto = None
            if scope == "all" or (scope in ("table", "row") and not cell_block):
                auto = h.GetPos()
                h.Run("Cancel")
                if scope == "row":
                    h.Run("TableCellBlockRow")
                else:
                    for name in ("TableCellBlock", "TableCellBlockExtend", "TableCellBlockExtend"):
                        h.Run(name)
            try:
                result = func()
            finally:
                if auto is not None:      # 잠깐 만든 선택을 풀고 커서를 원래 자리로
                    h.Run("Cancel")
                    h.SetPos(*auto)
            if isinstance(result, str):          # func 가 돌려준 안내 문구 (실행 안 함)
                return False, result
            if result is False:
                log.error("표 명령 실패: %s (SelectionMode=%s)", what, mode)
                return False, f"실패: 한글이 '{what}' 명령을 거부함"
            if auto is not None and scope in ("table", "all"):
                return True, "완료! (표 전체)"
            return True, "완료!"
        except Exception as e:  # noqa: BLE001
            log.exception("표 명령 오류: %s", what)
            return False, f"실패: {what} 오류 ({e})"

    def table_merge(self):
        return self._table_do("칸 합치기", lambda: self.hwp.Run("TableMergeCell"), "block")

    def table_split(self, rows, cols):
        """rows×cols 로 나누기. 1 은 '그 방향은 안 나눔'(한글에는 0으로 넘김)."""
        def run():
            act = self.hwp.CreateAction("TableSplitCell")
            pset = act.CreateSet()
            act.GetDefault(pset)
            pset.SetItem("Rows", rows if rows > 1 else 0)
            pset.SetItem("Cols", cols if cols > 1 else 0)
            return bool(act.Execute(pset))
        return self._table_do("칸 나누기", run)

    def table_insert(self, where):
        names = {"위": "TableInsertUpperRow", "아래": "TableInsertLowerRow",
                 "왼쪽": "TableInsertLeftColumn", "오른쪽": "TableInsertRightColumn"}
        return self._table_do("줄·칸 추가", lambda: self.hwp.Run(names[where]))

    def table_delete(self, row):
        name = "TableDeleteRow" if row else "TableDeleteColumn"
        return self._table_do("줄 삭제" if row else "칸 삭제", lambda: self.hwp.Run(name))

    def table_same_size(self, width):
        name = "TableDistributeCellWidth" if width else "TableDistributeCellHeight"
        return self._table_do("너비 같게" if width else "높이 같게", lambda: self.hwp.Run(name), "table")

    # 선 고르기 이름 → 한글 항목 (종류, 굵기, 바깥/안쪽)
    EDGES = {"왼쪽": ("BorderTypeLeft", "BorderWidthLeft", "outer"),
             "오른쪽": ("BorderTypeRight", "BorderWidthRight", "outer"),
             "위": ("BorderTypeTop", "BorderWidthTop", "outer"),
             "아래": ("BorderTypeBottom", "BorderWidthBottom", "outer"),
             "안쪽가로": ("TypeHorz", "WidthHorz", "inner"),
             "안쪽세로": ("TypeVert", "WidthVert", "inner")}

    def table_border(self, outer=None, inner=None, line=None, edges=None):
        """테두리. outer/inner = 한글 굵기 번호(None 은 그대로), line = 한글 선 번호(None 은 그대로, 0 은 없음).
        edges = 바꿀 선 이름 목록(EDGES 의 이름). 비어 있으면 모든 선 + 칸 선택이 없을 땐 표 전체.
                골랐으면 그 선만 + 칸 선택이 없을 땐 커서가 있는 칸만.
        실제로 무엇을 바꿀지는 app.actions.table.border_change 가 정한다.
        6단계 실험: 칸 하나의 아래 선을 없애면 한글이 아래 칸의 위 선도 같이 없앤다(겹친 선 처리)."""
        chosen = [e for e in (edges or []) if e in self.EDGES]

        def run():
            act = self.hwp.CreateAction("CellBorderFill")
            pset = act.CreateSet()
            act.GetDefault(pset)
            # 안쪽 선이 없는 선택(칸 하나, 한 줄의 가로선)이면 항목이 없다
            names = [n for n in (chosen or self.EDGES) if pset.ItemExist(self.EDGES[n][0])]
            if not names:
                return "안쪽 선은 칸을 2개 이상 선택해야 바꿀 수 있어요"

            def now(key):     # 선택한 칸마다 값이 다르면 한글은 65535를 준다 (2026-12-16 한글 2018에서 확인) → None
                v = pset.Item(key) if pset.ItemExist(key) else None
                return v if v is not None and 0 <= v < 100 else None
            for name in names:
                type_key, width_key, side = self.EDGES[name]
                kind, width = border_change(now(type_key), now(width_key), line, outer if side == "outer" else inner)
                if kind is not None:
                    pset.SetItem(type_key, kind)
                if width is not None:
                    pset.SetItem(width_key, width)
            return bool(act.Execute(pset))
        if not chosen:
            return self._table_do("테두리", run, "table")
        ok, msg = self._table_do("테두리", run, "cell")
        if ok and msg.startswith("완료"):
            msg = f"완료! ({'·'.join(chosen)} 선)"
        return ok, msg

    def table_header(self, rgb, center=True, bold=True):
        """제목 줄: 회색 배경 + 가운데 + 굵게. (배경·정렬·굵게가 각각 Ctrl+Z 1번)"""
        def run():
            h = self.hwp
            act = h.CreateAction("CellBorderFill")
            pset = act.CreateSet()
            act.GetDefault(pset)
            fill = pset.CreateItemSet("FillAttr", "DrawFillAttr")
            fill.SetItem("Type", h.BrushType("NullBrush|WinBrush"))
            fill.SetItem("WinBrushFaceColor", h.RGBColor(*rgb))
            fill.SetItem("WinBrushHatchColor", h.RGBColor(0, 0, 0))
            fill.SetItem("WinBrushFaceStyle", h.HatchStyle("None"))
            fill.SetItem("WindowsBrush", 1)
            if not act.Execute(pset):
                return False
            if center:
                h.Run("TableCellAlignCenterCenter")
            if bold:
                act = h.CreateAction("CharShape")
                pset = act.CreateSet()
                act.GetDefault(pset)
                pset.SetItem("Bold", 1)
                if not act.Execute(pset):
                    return False
            return True
        return self._table_do("제목 줄", run, "row")

    # ── 7단계: 서식 맞추기 ────────────────────────────────
    # 7단계 실험 결과 (한글 2018):
    # - 글자 모양 'CharShape': 글꼴은 FaceNameHangul/Latin/Hanja/Japanese/Other/Symbol/User 7곳, FontType*=1(트루타입),
    #   크기 Height 는 1/100 pt (10pt → 1000), 굵게 Bold, 글자색 TextColor(검정 0), 음영 ShadeColor(없음 0xFFFFFFFF)
    # - 문단 모양 'ParagraphShape': 줄 간격 LineSpacingType 0(%)·LineSpacing 160, 문단 위/아래 PrevSpacing/NextSpacing,
    #   첫 줄 Indentation, 왼쪽 LeftMargin. 이 넷은 1pt = 200 (자로 재서 확인: 2000 → 0.35cm = 10pt)
    # - 워드·웹 글을 붙이면 글꼴(Arial·맑은 고딕)·크기·색·줄 간격 200%·문단 간격·들여쓰기가 그대로 따라온다
    # - 워드 '형광펜'은 한글 글자 음영(ShadeColor)으로, 워드 '문단 음영'은 문단 모양 BorderFill 의 배경으로 들어온다
    # - 빈 줄은 '찾아 바꾸기'(^n)로 못 찾음 → 문단을 뒤에서부터 보며 지움. 지운 줄마다 Ctrl+Z 1번씩 따로 기록됨
    FACE_KEYS = ("Hangul", "Latin", "Hanja", "Japanese", "Other", "Symbol", "User")
    PARA_UNIT = 200    # 문단 간격·들여쓰기: 1pt 당 값

    def _char_shape(self, **items):
        act = self.hwp.CreateAction("CharShape")
        pset = act.CreateSet()
        act.GetDefault(pset)
        for k, v in items.items():
            pset.SetItem(k, v)
        return bool(act.Execute(pset))

    def _para_shape(self, **items):
        act = self.hwp.CreateAction("ParagraphShape")
        pset = act.CreateSet()
        act.GetDefault(pset)
        for k, v in items.items():
            pset.SetItem(k, v)
        return bool(act.Execute(pset))

    def apply_text_style(self, style):
        """선택한 글(선택이 없으면 커서가 있는 문단)에 서식(큰 제목·소제목·본문 등)을 입힌다.
        style: app.actions.styles.TextStyle"""
        if self.hwp is None:
            return False, "실패: 한글에 연결되지 않음"
        self.commit_composition()
        h = self.hwp
        try:
            back = None
            if not h.SelectionMode:
                back = h.GetPos()
                h.Run("MoveParaBegin")
                h.Run("MoveSelParaEnd")
            try:
                char = {}
                if style.font:
                    for k in self.FACE_KEYS:
                        char["FaceName" + k] = style.font
                        char["FontType" + k] = 1
                if style.size_pt:
                    char["Height"] = int(round(style.size_pt * 100))
                if style.bold is not None:
                    char["Bold"] = 1 if style.bold else 0
                para = {}
                if style.line_spacing:
                    para.update(LineSpacingType=0, LineSpacing=int(style.line_spacing))
                if style.indent_pt is not None:
                    para["Indentation"] = int(round(style.indent_pt * self.PARA_UNIT))
                if style.left_pt is not None:
                    para["LeftMargin"] = int(round(style.left_pt * self.PARA_UNIT))
                if char and not self._char_shape(**char):
                    log.error("CharShape 실패: %r", char)
                    return False, f"실패: 한글이 '{style.name}' 글자 모양을 거부함"
                if para and not self._para_shape(**para):
                    log.error("ParagraphShape 실패: %r", para)
                    return False, f"실패: 한글이 '{style.name}' 문단 모양을 거부함"
            finally:
                if back is not None:
                    h.Run("Cancel")
                    h.SetPos(*back)
            return True, f"완료! ({style.name})" + (" — 커서가 있는 문단" if back else "")
        except Exception as e:  # noqa: BLE001
            log.exception("서식 적용 오류")
            return False, f"실패: 서식 오류 ({e})"

    def cleanup_pasted(self, rule):
        """선택한 글을 정리한다 (워드·웹에서 붙여넣은 글). rule: app.actions.styles.CleanupRule
        글자색·배경 → 문단 간격·줄 간격·들여쓰기 → 빈 줄 순서. (성공, 안내 문구)"""
        if self.hwp is None:
            return False, "실패: 한글에 연결되지 않음"
        self.commit_composition()
        h = self.hwp
        try:
            if not h.SelectionMode:
                return False, "정리할 글을 먼저 선택하세요 (문서 전체는 Ctrl+A)"
            ok, sl, sp, _spos, el, ep, _epos = h.GetSelectedPos()
            steps = 0
            char = {}
            if rule.black_text:
                char["TextColor"] = 0
            if rule.no_background:
                char["ShadeColor"] = self.NO_COLOR
            if char:
                if not self._char_shape(**char):
                    return False, "실패: 한글이 글자색·배경 정리를 거부함"
                steps += 1
            para = {"PrevSpacing": int(rule.prev_pt * self.PARA_UNIT),
                    "NextSpacing": int(rule.next_pt * self.PARA_UNIT),
                    "LineSpacingType": 0, "LineSpacing": int(rule.line_spacing)}
            if rule.no_indent:
                para.update(Indentation=0, LeftMargin=0)
            act = h.CreateAction("ParagraphShape")
            pset = act.CreateSet()
            act.GetDefault(pset)
            for k, v in para.items():
                pset.SetItem(k, v)
            if rule.no_background:
                # 워드의 '문단 음영'은 한글 문단 모양의 BorderFill 배경으로 들어온다 → 채우기 없음
                fill = pset.CreateItemSet("BorderFill", "BorderFill").CreateItemSet("FillAttr", "DrawFillAttr")
                fill.SetItem("Type", 0)
                fill.SetItem("WinBrushFaceColor", self.NO_COLOR)
                fill.SetItem("WindowsBrush", 0)
            if not act.Execute(pset):
                return False, "실패: 한글이 문단 정리를 거부함"
            steps += 1
            removed = 0
            if rule.drop_blank and ok and sl == el:
                h.Run("Cancel")
                removed = self._drop_blank_paras(sl, sp, ep)
                steps += removed
            h.Run("Cancel")
            msg = "완료! 정리함"
            if removed:
                msg += f" (빈 줄 {removed}개 지움)"
            return True, msg + f" · 되돌리기 Ctrl+Z {steps}번"
        except Exception as e:  # noqa: BLE001
            log.exception("붙여넣은 글 정리 오류")
            return False, f"실패: 정리 오류 ({e})"

    def _drop_blank_paras(self, lst, first, last):
        """lst 목록의 first~last 문단 중 빈 문단(글자 없음·공백만)을 뒤에서부터 지운다. 지운 개수.
        표·그림 같은 개체가 든 문단은 남긴다. 표 칸 안(lst≠0)에서는 정말 비어 있는 문단만 지운다."""
        h = self.hwp
        ctrl_paras = set()
        c = h.HeadCtrl
        while c:
            try:
                ap = c.GetAnchorPos(0)
                if ap.Item("List") == lst:
                    ctrl_paras.add(ap.Item("Para"))
            except Exception:  # noqa: BLE001  (위치를 못 읽는 개체는 건너뜀)
                pass
            c = c.Next
        removed = 0
        for i in range(last, first - 1, -1):
            if not h.SetPos(lst, i, 0):
                continue
            h.Run("MoveParaEnd")
            length = h.GetPos()[2]
            if length:
                if lst != 0 or i in ctrl_paras:
                    continue
                h.SetPos(lst, i, 0)
                h.Run("MoveSelParaEnd")
                text = h.GetTextFile("UNICODE", "saveblock") or ""
                h.Run("Cancel")
                if text.strip():
                    continue
            if i > first:            # 앞 문단 끝 ~ 이 문단 끝을 지워 앞 문단 모양은 그대로
                h.SetPos(lst, i - 1, 0)
                h.Run("MoveParaEnd")
                h.SelectText(i - 1, h.GetPos()[2], i, length)
            else:
                h.SetPos(lst, i, 0)
                h.SelectText(i, 0, i + 1, 0)
            h.Run("Delete")
            h.Run("Cancel")
            removed += 1
        return removed

    # ── 문서 서식 통일 (2026-12-07 사용자 요청) ──
    # 실험(한글 2018): Ctrl+A 후 글자 모양을 바꿔도 **표 안 글자는 안 바뀜** → 문서 훑기(InitScan)로
    #   본문(list 0)과 표 칸 안(list 1~)의 문단을 모두 모아 문단마다 처리한다.
    # 문단을 통째로 선택해 읽으면 섞인 값(크기·굵게)은 None 으로 나옴 → styles.decide_size 가 판단.
    def _scan_paras(self):
        """문서의 모든 문단 위치 [(list, para)] 를 문서 순서대로. 표 칸 문단은 표가 붙은 본문 문단 바로 뒤에 나옴."""
        h = self.hwp
        h.Run("MoveDocBegin")
        seen, order = set(), []
        if not h.InitScan(0x04, 0x0077, 0, 0, 0, 0):     # 0x0077: 문서 처음~끝 (실험으로 확인)
            raise RuntimeError("문서 훑기를 시작하지 못함")
        try:
            for _ in range(200000):
                state, _text = h.GetText()
                if state in (0, 1):                       # 0 없음, 1 문서 끝
                    break
                h.MovePos(201, 0, 0)                      # 훑는 위치로 커서 이동
                pos = tuple(h.GetPos()[:2])
                if pos not in seen:
                    seen.add(pos)
                    order.append(pos)
        finally:
            h.ReleaseScan()
        return order

    def _para_end(self, lst, para):
        h = self.hwp
        h.SetPos(lst, para, 0)
        h.Run("MoveParaEnd")
        return h.GetPos()[2]

    def unify_document(self, rule, decide_size):
        """문서(선택이 있으면 선택한 범위와 그 안의 표)의 글꼴·장평·자간·크기·색을 rule 로 통일.
        rule: styles.UnifyRule, decide_size: styles.decide_size. 들여쓰기는 건드리지 않음."""
        if self.hwp is None:
            return False, "실패: 한글에 연결되지 않음"
        self.commit_composition()
        h = self.hwp
        back = h.GetPos()
        try:
            rng = None
            if h.SelectionMode:
                ok, sl, sp, _a, el, ep, _b = h.GetSelectedPos()
                if ok and sl == el:
                    rng = (sl, sp, ep)
                h.Run("Cancel")
            paras, anchor = [], None
            for lst, para in self._scan_paras():
                if lst == 0:
                    anchor = para
                if rng:
                    sl, sp, ep = rng
                    if sl == 0:   # 본문을 선택: 그 범위 문단 + 그 범위에 붙은 표
                        if not sp <= (para if lst == 0 else anchor if anchor is not None else -1) <= ep:
                            continue
                    elif not (lst == sl and sp <= para <= ep):   # 표 칸 안을 선택: 그 칸 범위만
                        continue
                paras.append((lst, para))
            if not paras:
                return False, "통일할 글을 찾지 못함"

            # 1) 문단마다 지금 크기·굵게를 읽어 새 크기를 정함
            plan, kept = [], 0
            for lst, para in paras:
                end = self._para_end(lst, para)
                size = bold = None
                if end:
                    h.SetPos(lst, para, 0)
                    h.Run("MoveSelParaEnd")
                    act = h.CreateAction("CharShape")
                    pset = act.CreateSet()
                    act.GetDefault(pset)
                    height, b = pset.Item("Height"), pset.Item("Bold")
                    h.Run("Cancel")
                    size = height / 100 if height else None
                    bold = None if b is None else bool(b)
                new = decide_size(rule, lst == 0, size, bold)
                if new is None and end:
                    kept += 1
                plan.append((lst, para, end, new))

            # 2) 적용. 되돌리기(Ctrl+Z) 횟수를 줄이려고 묶어서 한 번에 한다
            char = {}
            for k in self.FACE_KEYS:
                char.update({"FaceName" + k: rule.font, "FontType" + k: 1,
                             "Ratio" + k: rule.ratio, "Spacing" + k: rule.spacing})
            if rule.black_text:
                char["TextColor"] = 0
            if rule.no_background:
                char["ShadeColor"] = self.NO_COLOR
            steps = 0

            def apply(new_pt):
                items = dict(char)
                if new_pt is not None:
                    items["Height"] = int(round(new_pt * 100))
                ok = self._char_shape(**items)
                h.Run("Cancel")
                return ok

            fail = "실패: 한글이 글자 모양 바꾸기를 거부함 (지금까지 바꾼 것은 Ctrl+Z {}번으로 되돌림)"
            # 2-1) 표: 칸 글자가 모두 '표 안 크기'로 갈 표는 표 전체 칸을 선택해 한 번에
            todo, i = [], 0
            while i < len(plan):
                if plan[i][0] == 0:
                    todo.append(plan[i])
                    i += 1
                    continue
                j = i
                while j < len(plan) and plan[j][0] != 0:
                    j += 1
                run = plan[i:j]          # 본문 문단 사이에 이어서 나온 표 칸 문단들
                i = j
                if not all(e == 0 or n == rule.table_pt for _l, _p, e, n in run):
                    todo.extend(run)     # 제목 상자처럼 큰 글이 든 표 → 칸별로
                    continue
                h.SetPos(run[0][0], run[0][1], 0)
                for name in ("TableCellBlock", "TableCellBlockExtend", "TableCellBlockExtend"):
                    h.Run(name)
                if not apply(rule.table_pt):
                    return False, fail.format(steps)
                steps += 1
                # 한 문단에 표가 2개 붙어 있으면 첫 표만 선택됨 → 마지막 칸이 안 바뀌었으면 칸별로 다시
                filled = [r for r in run if r[2]]
                if filled:
                    lst, para, _e, _n = filled[-1]
                    h.SetPos(lst, para, 0)
                    h.Run("MoveSelParaEnd")
                    act = h.CreateAction("CharShape")
                    pset = act.CreateSet()
                    act.GetDefault(pset)
                    face = pset.Item("FaceNameHangul")
                    h.Run("Cancel")
                    if face != rule.font:
                        todo.extend(run)
            # 2-2) 나머지: 같은 칸·이어진 문단·같은 새 크기끼리 묶음 (빈 문단은 아무 묶음에나 붙음)
            groups = []
            for lst, para, end, new in todo:
                g = groups[-1] if groups else None
                if g and g[0] == lst and g[2] == para - 1 and (end == 0 or g[4] == new or g[4] == "빈"):
                    g[2], g[3] = para, end
                    if g[4] == "빈" and end:
                        g[4] = new
                else:
                    groups.append([lst, para, para, end, new if end else "빈"])
            for lst, first, last, end, new in groups:
                h.SetPos(lst, first, 0)
                h.SelectText(first, 0, last, end)
                if not apply(None if new == "빈" else new):
                    log.error("통일 CharShape 실패: list %s 문단 %s~%s", lst, first, last)
                    return False, fail.format(steps)
                steps += 1
            # 줄 간격은 본문만, 한 번에 (실험: 본문을 통째로 선택해 문단 모양을 바꾸면 표 안은 안 바뀜 → 표 높이 그대로)
            body = [(p, e) for lst, p, e, _n in plan if lst == 0]
            if body and rule.line_spacing:
                h.SetPos(0, body[0][0], 0)
                h.SelectText(body[0][0], 0, body[-1][0], body[-1][1])
                if self._para_shape(LineSpacingType=0, LineSpacing=int(rule.line_spacing)):
                    steps += 1
                h.Run("Cancel")
            n_body = sum(1 for p in paras if p[0] == 0)
            log.info("문서 서식 통일: 본문 %d · 표 안 %d 문단, 묶음 %d, 크기 그대로 %d", n_body, len(paras) - n_body,
                     len(groups), kept)
            msg = f"완료! 본문 {n_body}·표 안 {len(paras) - n_body} 문단 통일"
            if kept:
                msg += f" (큰 제목 등 {kept}곳은 크기 그대로)"
            return True, msg + f" · 되돌리기 Ctrl+Z {steps}번"
        except Exception as e:  # noqa: BLE001
            log.exception("문서 서식 통일 오류")
            return False, f"실패: 서식 통일 오류 ({e})"
        finally:
            try:
                h.Run("Cancel")
                h.SetPos(*back)
            except Exception:  # noqa: BLE001
                pass

    def table_cell_margin(self, left, right, top, bottom):
        """표 전체 칸의 안 여백(mm)을 맞춘다. 칸마다 따로 준 여백도 풀어서 똑같이 만든다."""
        def run():
            h = self.hwp
            act = h.CreateAction("TablePropertyDialog")
            pset = act.CreateSet()
            act.GetDefault(pset)
            for key, mm in (("Left", left), ("Right", right), ("Top", top), ("Bottom", bottom)):
                pset.SetItem("CellMargin" + key, h.MiliToHwpUnit(mm))
            cell = pset.CreateItemSet("ShapeTableCell", "Cell")
            cell.SetItem("HasMargin", 0)
            return bool(act.Execute(pset))
        return self._table_do("안 여백 맞추기", run, "all")

    # ── 9단계: 계획서·보고서 틀 끼워 넣기 ─────────────────────
    # 'InsertFile'(파일 끼워 넣기): 서식·표·쪽 나누기까지 그대로 커서 자리에 들어간다.
    # KeepSection=0 → 틀 파일의 용지·여백 설정은 가져오지 않고 지금 문서 설정을 따른다.
    # 9단계 실험: 프로그램이 한글에게 파일을 넘기면 한글 2018이 '접근 허용?' 보안 창을 띄운다
    #   (templates 폴더, AppData 폴더 모두). 단 윈도우 임시 폴더(%TEMP%) 안의 파일은 창 없이 된다.
    #   → 틀 파일을 임시 폴더에 복사한 뒤 그 복사본을 넣는다. 원본 틀 파일은 그대로.
    TEMP_DIR = os.path.join(tempfile.gettempdir(), "한글도우미_틀")

    def _para_is_empty(self):
        """커서가 있는 문단에 글자가 하나도 없는지. 커서는 원래 자리로 돌려놓는다."""
        h = self.hwp
        pos = h.GetPos()
        try:
            h.Run("MoveParaBegin")
            start = h.GetPos()
            h.Run("MoveParaEnd")
            return h.GetPos() == start
        finally:
            h.SetPos(*pos)

    def text_width(self):
        """지금 커서가 있는 쪽의 글자 영역 너비(한글 단위) = 용지 너비 - 왼쪽·오른쪽·제본 여백.
        사용자가 정한 쪽 여백은 읽기만 하고 바꾸지 않는다 (사용자 요청 2026-12-07). 못 읽으면 None."""
        if self.hwp is None:
            return None
        try:
            act = self.hwp.CreateAction("PageSetup")
            pset = act.CreateSet()
            act.GetDefault(pset)
            pd = pset.Item("PageDef")
            paper = pd.Item("PaperHeight") if pd.Item("Landscape") else pd.Item("PaperWidth")
            w = int(paper) - int(pd.Item("LeftMargin")) - int(pd.Item("RightMargin")) - int(pd.Item("GutterLen"))
            return w if w > 0 else None
        except Exception:  # noqa: BLE001
            log.exception("쪽 너비 읽기 실패")
            return None

    def insert_file(self, path):
        if self.hwp is None:
            return False, "실패: 한글에 연결되지 않음"
        if not os.path.isfile(path):
            return False, f"실패: 틀 파일이 없음 ({os.path.basename(path)})"
        self.commit_composition()
        h = self.hwp
        try:
            if self._in_table():
                return False, "표 안에서는 넣을 수 없어요. 표 밖에 커서를 두고 누르세요"
            if h.SelectionMode:
                h.Run("Cancel")       # 선택된 글이 지워지지 않게 선택만 풂
            # 9단계 실험: 글자가 있는 줄에서 넣으면 틀 첫 줄·끝 줄이 그 글자와 한 줄로 붙어 버림
            #   → 빈 줄에서만 넣는다 (자동으로 줄을 바꾸면 Ctrl+Z 가 2번 필요해져서 안내만 함)
            if not self._para_is_empty():
                return False, "빈 줄에 커서를 두고 누르세요 (Enter로 빈 줄을 만든 뒤)"
            temp_root = os.path.normcase(os.path.abspath(tempfile.gettempdir()))
            if os.path.normcase(os.path.abspath(path)).startswith(temp_root + os.sep):
                copy = path                   # 이미 임시 폴더 안 (연도를 채운 복사본 등)
            else:
                os.makedirs(self.TEMP_DIR, exist_ok=True)
                copy = os.path.join(self.TEMP_DIR, os.path.basename(path))
                shutil.copyfile(path, copy)
            act = h.CreateAction("InsertFile")
            pset = act.CreateSet()
            act.GetDefault(pset)
            pset.SetItem("FileName", copy)
            pset.SetItem("KeepSection", 0)
            pset.SetItem("KeepCharshape", 1)
            pset.SetItem("KeepParashape", 1)
            pset.SetItem("KeepStyle", 1)
            if not act.Execute(pset):
                log.error("틀 끼워 넣기 거부: %s", path)
                return False, "실패: 한글이 틀 파일 끼워 넣기를 거부함"
            log.info("틀 끼워 넣음: %s", path)
            return True, "완료!"
        except Exception as e:  # noqa: BLE001
            log.exception("틀 끼워 넣기 오류: %s", path)
            return False, f"실패: 틀 끼워 넣기 오류 ({e})"
