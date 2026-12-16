"""6단계: 표 버튼 목록 읽기 (data/table.json).

한글 없이 돌아가는 부분만 여기 둔다 (mm → 한글 굵기 번호, 선 이름 → 한글 선 번호, 목록 검사).
실제 한글 조작은 app/hwp_link.py 의 table_* 함수가 한다.
"""
import json
import os
from dataclasses import dataclass, field

from app.logger import get_logger

log = get_logger()

from app.paths import ROOT  # noqa: E402  (.exe 일 때는 .exe 옆 폴더)
DEFAULT_PATH = os.path.join(ROOT, "data", "table.json")

# 한글 테두리 굵기 번호 순서 (0번 = 0.1mm, 1번 = 0.12mm ...). 6단계 실험: 1=0.12, 6=0.4, 7=0.5 확인
LINE_WIDTHS_MM = (0.1, 0.12, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5, 0.6, 0.7, 1.0, 1.5, 2.0, 3.0, 4.0, 5.0)

# 한글 선 종류 번호. 6단계 실험: 1=실선, 2=긴 점선, 3=점선, 8=이중 실선 화면으로 확인
LINE_TYPES = {"없음": 0, "실선": 1, "긴점선": 2, "점선": 3, "이중선": 8}

ACTIONS = ("합치기", "나누기", "줄넣기", "줄지우기", "칸넣기", "칸지우기",
           "너비같게", "높이같게", "테두리", "제목줄", "안여백", "선고르기")

# '선고르기' 버튼이 켜고 끄는 선 이름 ("전체" 는 모두 끄기)
EDGE_NAMES = ("위", "아래", "왼쪽", "오른쪽", "안쪽가로", "안쪽세로")


def width_index(mm):
    """mm 굵기 → 한글 굵기 번호. 한글에 없는 굵기면 ValueError."""
    try:
        mm = float(mm)
    except (TypeError, ValueError):
        raise ValueError(f"굵기 '{mm}' 는 숫자가 아님") from None
    for i, w in enumerate(LINE_WIDTHS_MM):
        if abs(w - mm) < 0.001:
            return i
    raise ValueError(f"굵기 {mm}mm 는 한글에 없음 (가능: {', '.join(str(w) for w in LINE_WIDTHS_MM)})")


def line_type(name):
    key = str(name).replace(" ", "")
    if key not in LINE_TYPES:
        raise ValueError(f"선 종류 '{name}' 를 모름 (가능: {', '.join(LINE_TYPES)})")
    return LINE_TYPES[key]


DOUBLE = LINE_TYPES["이중선"]
THIN, DOUBLE_MIN = width_index(0.12), width_index(0.5)


def border_change(kind, width, line, new_width):
    """선 하나를 어떻게 바꿀지 → (선 번호, 굵기 번호). None 은 그대로 둔다.
    kind·width: 지금 선 번호·굵기 번호 (선택한 칸마다 다르면 None).  line: 바꿀 선 번호.  new_width: 바꿀 굵기 번호.

    - 이중선은 얇으면 두 줄이 붙어 굵은 선 하나처럼 보인다 → 0.5mm 보다 얇으면 0.5mm 로
    - 이중선을 실선·점선으로 바꾸면 그 굵기가 남아 혼자 두꺼워진다 → 0.12mm 로
    - 굵기 단추를 누르면 실선이 된다 (점선은 그대로). 이중선이 남아 실선과 섞이지 않게
    """
    if line is not None:
        if new_width is None and line == DOUBLE and (width is None or width < DOUBLE_MIN):
            new_width = DOUBLE_MIN
        elif new_width is None and line not in (0, DOUBLE) and (kind == DOUBLE or (kind is None and width is None)):
            new_width = THIN      # 선도 굵기도 제각각이면 이중선이 섞인 것이니 같이 정리한다
        return line, new_width
    if new_width is None:
        return None, None
    return (1 if kind in (None, 0, DOUBLE) else None), new_width


@dataclass
class TableButton:
    label: str
    action: str
    params: dict = field(default_factory=dict)   # 한글에 바로 쓸 값으로 바꿔 둔 것
    tip: str = ""


@dataclass
class TableGroup:
    name: str
    buttons: list


def _parse_button(raw):
    label = str(raw.get("이름", "")).strip()
    action = str(raw.get("동작", "")).replace(" ", "")
    if not label:
        raise ValueError("'이름'이 없음")
    if action not in ACTIONS:
        raise ValueError(f"'{label}': 동작 '{raw.get('동작')}' 를 모름")
    p = {}
    if action == "나누기":
        p["rows"] = int(raw.get("줄", 1))
        p["cols"] = int(raw.get("칸", 1))
        if p["rows"] < 1 or p["cols"] < 1 or (p["rows"] == 1 and p["cols"] == 1):
            raise ValueError(f"'{label}': 줄·칸 수가 이상함")
    elif action in ("줄넣기", "칸넣기"):
        where = str(raw.get("위치", "아래" if action == "줄넣기" else "오른쪽"))
        ok = ("위", "아래") if action == "줄넣기" else ("왼쪽", "오른쪽")
        if where not in ok:
            raise ValueError(f"'{label}': 위치는 {'/'.join(ok)} 중 하나")
        p["where"] = where
    elif action == "테두리":
        if "굵기" in raw:
            p["outer"] = p["inner"] = width_index(raw["굵기"])
        if "바깥" in raw:
            p["outer"] = width_index(raw["바깥"])
        if "안쪽" in raw:
            p["inner"] = width_index(raw["안쪽"])
        if "선" in raw:
            p["line"] = line_type(raw["선"])
        if not p:
            raise ValueError(f"'{label}': 굵기·바깥·안쪽·선 중 하나는 있어야 함")
    elif action == "제목줄":
        color = str(raw.get("배경색", "#D9D9D9")).lstrip("#")
        if len(color) != 6 or any(c not in "0123456789abcdefABCDEF" for c in color):
            raise ValueError(f"'{label}': 배경색 '{raw.get('배경색')}' 이 #RRGGBB 모양이 아님")
        p["rgb"] = (int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16))
        p["center"] = bool(raw.get("가운데", True))
        p["bold"] = bool(raw.get("굵게", True))
    elif action == "선고르기":
        edge = str(raw.get("쪽", "")).replace(" ", "")
        if edge not in EDGE_NAMES + ("전체",):
            raise ValueError(f"'{label}': 쪽은 {', '.join(EDGE_NAMES)}, 전체 중 하나")
        p["edge"] = edge
    elif action == "안여백":
        for key, name in (("left", "왼쪽"), ("right", "오른쪽"), ("top", "위"), ("bottom", "아래")):
            v = float(raw.get(name, 1.8 if key in ("left", "right") else 0.5))
            if not 0 <= v <= 20:
                raise ValueError(f"'{label}': {name} 여백 {v}mm 가 이상함")
            p[key] = v
    return TableButton(label, action, p, str(raw.get("설명", "")))


def load_groups(path=DEFAULT_PATH):
    """(묶음 목록, 문제 목록). 잘못된 버튼은 빼고 문제 목록에 이유를 남긴다."""
    problems = []
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except FileNotFoundError:
        return [], [f"표 버튼 목록 파일이 없음: {path}"]
    except (OSError, ValueError) as e:
        log.exception("table.json 읽기 실패")
        return [], [f"표 버튼 목록을 못 읽음: {e}"]
    # 메모장으로 고치다 모양이 틀어져도 패널은 켜지도록 (틀린 부분만 건너뜀)
    if not isinstance(data, dict) or not isinstance(data.get("묶음", []), list):
        return [], ["표 버튼 목록 파일 모양이 이상함 ('묶음' 목록을 찾지 못함)"]
    groups = []
    for g in data.get("묶음", []):
        if not isinstance(g, dict) or not isinstance(g.get("버튼", []), list):
            problems.append(f"표 묶음 건너뜀: 모양이 이상함 ({g!r})")
            continue
        buttons = []
        for raw in g.get("버튼", []):
            try:
                buttons.append(_parse_button(raw))
            except (ValueError, TypeError, AttributeError) as e:
                problems.append(f"표 버튼 건너뜀: {e}")
                log.warning("표 버튼 건너뜀: %s (%r)", e, raw)
        if buttons:
            groups.append(TableGroup(str(g.get("이름", "")), buttons))
    return groups, problems
