"""금액·날짜 변환 (한글 없이 돌아가는 순수 함수 — tests/test_convert.py 로 검사).

금액: 416690 / 416,690 / 금416,690원  →  금416,690원(금사십일만육천육백구십원)
날짜: 6/10, 6.10, 2026-6-10, 2026. 6. 10., 6월 10일  →  2026. 6. 10.(수)

모든 함수는 (성공여부, 결과 글자 또는 실패 이유) 를 돌려준다.
"""
import re
from datetime import date

DIGITS = "영일이삼사오육칠팔구"
SMALL_UNITS = ["", "십", "백", "천"]
BIG_UNITS = ["", "만", "억", "조"]
MAX_MONEY = 10 ** 16 - 1          # 9999조 9999억 ... 까지
WEEKDAYS = "월화수목금토일"


# ── 금액 ──────────────────────────────────────────────────
def _group_to_korean(n: int, il_before_cheon: bool) -> str:
    """0~9999 를 한글로. 십·백 앞의 1은 읽지 않고(십, 백), 천 앞의 1은 설정에 따라 '일천'."""
    out = ""
    for pos in (3, 2, 1, 0):
        d = (n // 10 ** pos) % 10
        if d == 0:
            continue
        if pos == 0:
            out += DIGITS[d]
        elif d == 1:
            out += ("일" if pos == 3 and il_before_cheon else "") + SMALL_UNITS[pos]
        else:
            out += DIGITS[d] + SMALL_UNITS[pos]
    return out


def number_to_korean(n: int, il_before_cheon: bool = True) -> str:
    """정수를 한글 금액 읽기로. 예: 14210890 → 일천사백이십일만팔백구십"""
    if n == 0:
        return "영"
    parts = []
    for i in range(len(BIG_UNITS)):
        g = (n // 10000 ** i) % 10000
        if g:
            parts.append(_group_to_korean(g, il_before_cheon) + BIG_UNITS[i])
    return "".join(reversed(parts))


_MONEY_RE = re.compile(r"^\s*(?:금\s*)?([0-9][0-9,]*)\s*(?:원\s*(?:정)?)?\s*$")


def parse_money(text: str):
    """선택한 글자에서 금액 숫자를 꺼낸다. (성공, 정수 또는 실패 이유)"""
    t = (text or "").strip()
    if not t:
        return False, "변환할 금액을 먼저 선택하세요"
    # 이미 변환된 글자(금416,690원(금…원))를 다시 누른 경우: 괄호 앞만 본다
    t = re.sub(r"\(.*\)\s*$", "", t)
    m = _MONEY_RE.match(t)
    if not m:
        if re.search(r"\d\.\d{3}", t):
            return False, "쉼표(,) 대신 마침표(.)가 있어요"
        return False, "숫자만 선택해 주세요 (예: 416690 또는 416,690)"
    raw = m.group(1)
    if "," in raw and not re.fullmatch(r"[0-9]{1,3}(,[0-9]{3})+", raw):
        return False, "쉼표(,) 위치가 이상해요"
    n = int(raw.replace(",", ""))
    if n <= 0:
        return False, "0원은 변환하지 않아요"
    if n > MAX_MONEY:
        return False, "금액이 너무 커요"
    return True, n


def format_money(n: int, il_before_cheon: bool = True, jeong: bool = False) -> str:
    """416690 → 금416,690원(금사십일만육천육백구십원)"""
    return f"금{n:,}원(금{number_to_korean(n, il_before_cheon)}원{'정' if jeong else ''})"


def convert_money(text: str, il_before_cheon: bool = True, jeong: bool = False):
    ok, v = parse_money(text)
    return (True, format_money(v, il_before_cheon, jeong)) if ok else (False, v)


# ── 날짜 ──────────────────────────────────────────────────
_SEP = r"\s*[-./]\s*"
_DATE_PATTERNS = [
    # 2026-6-10, 2026.6.10, 2026. 6. 10., 2026/6/10
    re.compile(rf"^(?P<y>\d{{4}}){_SEP}(?P<m>\d{{1,2}}){_SEP}(?P<d>\d{{1,2}})\.?$"),
    # 6/10, 6.10, 6. 10.
    re.compile(rf"^(?P<m>\d{{1,2}}){_SEP}(?P<d>\d{{1,2}})\.?$"),
    # 2026년 6월 10일, 6월 10일
    re.compile(r"^(?:(?P<y>\d{4})\s*년\s*)?(?P<m>\d{1,2})\s*월\s*(?P<d>\d{1,2})\s*일$"),
]


def parse_date(text: str, today: date = None):
    """선택한 글자에서 날짜를 꺼낸다. 연도가 없으면 올해. (성공, date 또는 실패 이유)"""
    today = today or date.today()
    t = (text or "").strip()
    if not t:
        return False, "변환할 날짜를 먼저 선택하세요"
    # 뒤에 붙은 요일 (수) / (수요일) 은 떼고 다시 계산 (틀린 요일 고치기에도 쓸 수 있음)
    t = re.sub(r"\s*\(\s*[월화수목금토일](?:요일)?\s*\)\s*$", "", t)
    for pat in _DATE_PATTERNS:
        m = pat.match(t)
        if m:
            y = int(m.group("y")) if m.groupdict().get("y") else today.year
            try:
                return True, date(y, int(m.group("m")), int(m.group("d")))
            except ValueError:
                return False, "없는 날짜예요 (월·일을 확인하세요)"
    return False, "날짜 모양이 아니에요 (예: 6/10, 6.10, 2026-6-10)"


def format_date(d: date) -> str:
    """date(2026,6,10) → 2026. 6. 10.(수)"""
    return f"{d.year}. {d.month}. {d.day}.({WEEKDAYS[d.weekday()]})"


def convert_date(text: str, today: date = None):
    ok, v = parse_date(text, today)
    return (True, format_date(v)) if ok else (False, v)
