"""9단계: 계획서·보고서 틀 목록 (data/templates.json + templates 폴더). 한글 없이 돈다.

실제로 한글에 끼워 넣는 일은 app/hwp_link.py 의 insert_file 이 한다.

연도 자동: 틀 파일(.hwpx)에 {올해}·{학년도} 라고 써 두면, 버튼을 누를 때 임시 폴더에 만든
복사본에서 그해 연도로 바꾼 뒤 넣는다. (.hwpx 는 압축 파일 안에 글자가 그대로 들어 있어 바꿀 수 있음.
.hwp 는 바꿀 수 없어서 그대로 넣음) 원본 틀 파일은 건드리지 않는다.
"""
import datetime
import json
import os
import re
import tempfile
import zipfile
from dataclasses import dataclass

from app.logger import get_logger

log = get_logger()

from app.paths import ROOT  # noqa: E402  (.exe 일 때는 .exe 옆 폴더)
DEFAULT_PATH = os.path.join(ROOT, "data", "templates.json")
TEMPLATE_DIR = os.path.join(ROOT, "templates")
# 윈도우 임시 폴더 안: 한글 2018이 이 폴더 파일은 '접근 허용?' 창 없이 넣어 줌 (9단계 실험)
COPY_DIR = os.path.join(tempfile.gettempdir(), "한글도우미_틀")
_SECTION = re.compile(r"Contents/section\d+\.xml$")


def school_year(today=None):
    """학년도: 3월 1일에 시작한다 → 1~2월이면 지난해, 3~12월이면 올해."""
    d = today or datetime.date.today()
    return d.year if d.month >= 3 else d.year - 1


def fill_years(text, today=None):
    """{올해} → 그날의 연도, {학년도} → 그날이 속한 학년도."""
    d = today or datetime.date.today()
    return text.replace("{올해}", str(d.year)).replace("{학년도}", str(school_year(d)))


# ── 표 너비를 문서에 맞추기 (사용자 요청 2026-12-07) ──
# 사용자가 정한 쪽 여백(예: '좁게')은 절대 바꾸지 않는다. 대신 틀 안의 표 너비를
# '틀의 글자 영역 너비 → 지금 문서의 글자 영역 너비' 비율만큼 늘리거나 줄여서 넣는다.
_PAGE = re.compile(r"<hp:pagePr\b[^>]*?\bwidth=\"(\d+)\"")
_MARGIN = re.compile(r"<hp:margin\b([^>]*)/?>")
_CELL_W = re.compile(r'(<hp:cellSz width=")(\d+)(")')
_TBL_W = re.compile(r'(<hp:tbl\b[^>]*><hp:sz width=")(\d+)(")')
_LINESEG = re.compile(r"<hp:linesegarray>.*?</hp:linesegarray>", re.S)


def text_width_of(xml):
    """hwpx 구역 글(section xml)의 글자 영역 너비 = 용지 너비 − 왼쪽·오른쪽·제본 여백 (한글 단위). 못 찾으면 None."""
    p, m = _PAGE.search(xml), _MARGIN.search(xml)
    if not p or not m:
        return None
    a = dict(re.findall(r'(\w+)="(\d+)"', m.group(1)))
    try:
        w = int(p.group(1)) - int(a["left"]) - int(a["right"]) - int(a.get("gutter", 0))
    except KeyError:
        return None
    return w if w > 0 else None


_TABLE = re.compile(r"<hp:tbl\b.*?</hp:tbl>", re.S)
_OUT_MARGIN = re.compile(r'<hp:outMargin left="(\d+)" right="(\d+)"')
_ROW0_W = re.compile(r'rowAddr="0"/><hp:cellSpan[^>]*/><hp:cellSz width="(\d+)"')


def fit_tables(xml, text_width):
    """표마다 칸 너비를 비율로 바꿔 text_width(지금 문서의 글자 영역 너비)에 맞춘다.
    - 틀에서 글자 영역보다 좁은 표는 같은 비율로 (예: 반쪽 표는 계속 반쪽)
    - 글자 영역을 넘는 표는 딱 글자 영역 너비로
    - 표 바깥 여백(보통 좌우 0.5mm)도 계산에 넣어 오른쪽 끝이 쪽 여백 선을 넘지 않게
    거의 같으면(0.1mm 안쪽) 그 표는 그대로 둔다."""
    tpl_w = text_width_of(xml)
    if not tpl_w or not text_width:
        return xml
    changed = False

    def fix_table(tm):
        nonlocal changed
        t = tm.group(0)
        row0 = sum(int(w) for w in _ROW0_W.findall(t))
        if not row0:
            return t
        # 표 바깥 여백(outMargin, 보통 0.5mm)만큼 표가 오른쪽으로 밀려 들어가므로 그만큼 빼야
        # 오른쪽 끝이 쪽 여백 선을 넘지 않는다 (2026-12-07 사용자 화면: '매우 좁게'에서 오른쪽이 삐져나옴)
        om = _OUT_MARGIN.search(t)
        outs = int(om.group(1)) + int(om.group(2)) if om else 0
        avail_tpl, avail = tpl_w - outs, text_width - outs
        if avail_tpl <= 0 or avail <= 0:
            return t
        target = min(row0 * avail / avail_tpl, avail)
        if abs(target - row0) < 30:        # 0.1mm 안쪽 차이면 그대로
            return t
        f = target / row0
        scale = lambda m: f"{m.group(1)}{max(1, round(int(m.group(2)) * f))}{m.group(3)}"  # noqa: E731
        changed = True
        return _TBL_W.sub(scale, _CELL_W.sub(scale, t))

    xml = _TABLE.sub(fix_table, xml)
    # 줄 배치 정보(예전 너비 기준)는 지워서 한글이 새 너비로 다시 배치하게 함
    return _LINESEG.sub("", xml) if changed else xml


def prepare(tpl, today=None, out_dir=COPY_DIR, text_width=None):
    """넣을 복사본을 임시 폴더에 만들어 경로를 돌려준다. .hwpx 면 {올해}·{학년도} 를 그해 연도로 바꾸고,
    text_width(지금 문서의 글자 영역 너비, 한글 단위)를 주면 표 너비도 거기에 맞춘다."""
    os.makedirs(out_dir, exist_ok=True)
    dst = os.path.join(out_dir, os.path.basename(tpl.path))
    if not tpl.path.lower().endswith(".hwpx"):
        with open(tpl.path, "rb") as fi, open(dst, "wb") as fo:
            fo.write(fi.read())
        return dst
    with zipfile.ZipFile(tpl.path) as zin, zipfile.ZipFile(dst, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if _SECTION.match(item.filename):
                data = fit_tables(fill_years(data.decode("utf-8"), today), text_width).encode("utf-8")
            zout.writestr(item, data)     # item 정보 그대로 → mimetype 은 압축 안 한 채 유지
    return dst


@dataclass
class DocTemplate:
    name: str
    path: str
    tip: str = ""


def load(path=DEFAULT_PATH, folder=TEMPLATE_DIR):
    """(틀 목록, 문제 목록). 망가진 줄이나 파일이 없는 틀은 빼고 나머지만 돌려준다."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except FileNotFoundError:
        return [], [f"틀 목록 파일이 없음: {path}"]
    except (OSError, ValueError) as e:
        log.exception("templates.json 읽기 실패")
        return [], [f"틀 목록 파일을 못 읽음: {e}"]
    if not isinstance(data, dict) or not isinstance(data.get("틀", []), list):
        return [], ["틀 목록 파일 모양이 이상함 ('틀' 목록을 찾지 못함)"]
    out, problems = [], []
    for raw in data.get("틀", []):
        if not isinstance(raw, dict):
            problems.append(f"틀 건너뜀: '{raw}' 모양이 이상함")
            continue
        name = str(raw.get("이름", "")).strip()
        file = str(raw.get("파일", "")).strip()
        if not name or not file:
            problems.append(f"틀 건너뜀: '이름'과 '파일'이 모두 있어야 함 ({raw})")
            continue
        if os.path.basename(file) != file:
            problems.append(f"틀 건너뜀: '{name}' 파일은 templates 폴더 안의 이름만 적어야 함")
            continue
        full = os.path.join(folder, file)
        if not os.path.isfile(full):
            problems.append(f"틀 건너뜀: '{name}' 파일이 없음 (templates\\{file})")
            continue
        out.append(DocTemplate(name, full, str(raw.get("설명", ""))))
    for p in problems:
        log.warning(p)
    return out, problems
