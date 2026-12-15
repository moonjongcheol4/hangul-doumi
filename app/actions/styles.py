"""7단계: 학교 기본 서식 목록 읽기 (data/styles.json). 한글 없이 돈다.

처음 값은 data/styles.json, [설정] 창에서 바꾼 값은 %APPDATA%\\한글도우미\\styles.json 에 둔다.
(샘 도구함은 업데이트할 때 예전 프로그램 폴더를 지우므로, 프로그램 폴더에 저장하면 바꾼 값이 사라진다. 2026-12-15)

실제 적용은 app/hwp_link.py 가 한다. 여기서는 값 검사와 단위 바꾸기만 한다.
"""
import json
import os
from dataclasses import dataclass

from app.logger import get_logger
from app.settings import SETTINGS_DIR

log = get_logger()

from app.paths import ROOT  # noqa: E402  (.exe 일 때는 .exe 옆 폴더)
DEFAULT_PATH = os.path.join(ROOT, "data", "styles.json")
USER_PATH = os.path.join(SETTINGS_DIR, "styles.json")      # [설정] 창에서 저장한 값 (업데이트해도 남음)


def _current_path():
    """(읽을 파일, 문제). 저장한 값이 있으면 그 파일, 없거나 망가졌으면 처음 값 파일."""
    try:
        with open(USER_PATH, encoding="utf-8-sig") as f:
            if isinstance(json.load(f), dict):
                return USER_PATH, None
        why = "파일 모양이 이상함"
    except FileNotFoundError:
        return DEFAULT_PATH, None
    except (OSError, ValueError) as e:
        why = str(e)
    log.warning("저장한 서식 설정을 못 읽어 처음 값을 씀: %s (%s)", USER_PATH, why)
    return DEFAULT_PATH, "저장한 서식 설정을 못 읽어 처음 값을 씀 ([설정]에서 다시 저장하세요)"


@dataclass
class TextStyle:
    name: str
    font: str = None          # 글꼴 이름 (None 이면 그대로)
    size_pt: float = None     # 글자 크기 pt
    bold: bool = None
    line_spacing: int = None  # 줄 간격 %
    indent_pt: float = None   # 첫 줄 들여쓰기(+)/내어쓰기(-) pt
    left_pt: float = None     # 왼쪽 여백 pt


@dataclass
class CleanupRule:
    prev_pt: float = 0          # 문단 위 간격
    next_pt: float = 0          # 문단 아래 간격
    line_spacing: int = 160     # 한글 기본 160%
    no_indent: bool = True      # 들여쓰기·왼쪽 여백 0
    drop_blank: bool = True     # 빈 줄(빈 문단) 없애기
    black_text: bool = True     # 글자색 검정
    no_background: bool = True  # 글자 음영(배경색) 없애기


def _num(raw, key, lo, hi, label):
    if key not in raw:
        return None
    v = raw[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"'{label}': {key} '{v}' 는 숫자가 아님")
    if not lo <= v <= hi:
        raise ValueError(f"'{label}': {key} {v} 는 {lo}~{hi} 사이여야 함")
    return v


def _parse_style(raw):
    if not isinstance(raw, dict):
        raise ValueError(f"서식 '{raw}' 모양이 이상함")
    name = str(raw.get("이름", "")).strip()
    if not name:
        raise ValueError("서식에 '이름'이 없음")
    font = raw.get("글꼴")
    if font is not None and not str(font).strip():
        raise ValueError(f"'{name}': 글꼴 이름이 비어 있음")
    bold = raw.get("굵게")
    if bold is not None and not isinstance(bold, bool):
        raise ValueError(f"'{name}': 굵게는 true/false")
    spacing = _num(raw, "줄간격", 50, 500, name)
    return TextStyle(name, str(font).strip() if font else None, _num(raw, "크기", 1, 300, name),
                     bold, int(spacing) if spacing is not None else None,
                     _num(raw, "들여쓰기", -200, 200, name), _num(raw, "왼쪽여백", 0, 200, name))


def _parse_cleanup(raw):
    r = CleanupRule()
    if not isinstance(raw, dict):
        return r
    label = "붙여넣은 글 정리"
    for key, attr, lo, hi in (("문단 위 간격", "prev_pt", 0, 200), ("문단 아래 간격", "next_pt", 0, 200),
                              ("줄간격", "line_spacing", 50, 500)):
        v = _num(raw, key, lo, hi, label)
        if v is not None:
            setattr(r, attr, int(v) if attr == "line_spacing" else v)
    for key, attr in (("들여쓰기 없애기", "no_indent"), ("빈 줄 없애기", "drop_blank"),
                      ("글자색 검정으로", "black_text"), ("배경색 없애기", "no_background")):
        if key in raw:
            if not isinstance(raw[key], bool):
                raise ValueError(f"'{label}': {key} 는 true/false")
            setattr(r, attr, raw[key])
    return r


def load(path=None):
    """(서식 목록, 정리 규칙, 문제 목록). 망가진 서식은 빼고, 정리 규칙이 이상하면 기본값."""
    problems = []
    if path is None:
        path, problem = _current_path()
        if problem:
            problems.append(problem)
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except FileNotFoundError:
        return [], CleanupRule(), [f"서식 파일이 없음: {path}"]
    except (OSError, ValueError) as e:
        log.exception("styles.json 읽기 실패")
        return [], CleanupRule(), [f"서식 파일을 못 읽음: {e}"]
    # 메모장으로 고치다 모양이 틀어져도 패널은 켜지도록
    if not isinstance(data, dict):
        return [], CleanupRule(), ["서식 파일 모양이 이상함 (맨 바깥은 { } 이어야 함)"]
    if not isinstance(data.get("서식", []), list):
        problems.append("'서식'이 목록([ ])이 아니라 서식 버튼을 건너뜀")
        data = dict(data, 서식=[])
    styles = []
    for raw in data.get("서식", []):
        try:
            styles.append(_parse_style(raw))
        except ValueError as e:
            problems.append(f"서식 건너뜀: {e}")
            log.warning("서식 건너뜀: %s", e)
    try:
        rule = _parse_cleanup(data.get("붙여넣은 글 정리"))
    except ValueError as e:
        problems.append(f"정리 규칙 기본값 사용: {e}")
        log.warning("정리 규칙 기본값 사용: %s", e)
        rule = CleanupRule()
    return styles, rule, problems


# ── 문서 서식 통일 (2026-12-07 사용자 요청: 여러 선생님 글을 모은 문서를 한 서식으로) ──
@dataclass
class UnifyRule:
    font: str = "한컴산뜻돋움"
    ratio: int = 100            # 장평 %
    spacing: int = 0            # 자간 %
    body_pt: float = 10         # 본문 보통 글
    sub_pt: float = 12          # 본문에서 문단 전체가 굵은 글 (소제목)
    table_pt: float = 10        # 표 안 글
    title_pt: float = 14        # 이 크기 이상은 제목으로 보고 크기를 그대로 둠
    line_spacing: int = 160     # 본문 줄 간격 %
    black_text: bool = True
    no_background: bool = True


def decide_size(rule, in_body, size_pt, bold):
    """문단 하나의 새 글자 크기(pt). None 이면 크기는 그대로 둔다 (글꼴 등만 바꿈).
    size_pt·bold 가 None 이면 그 문단 안에서 섞여 있다는 뜻 (한글이 '여러 값'을 None 으로 줌)."""
    if size_pt is None:          # 크기가 섞인 문단 (예: 큰 글 + 작은 글) → 함부로 바꾸지 않음
        return None
    if size_pt >= rule.title_pt:
        return None
    if not in_body:
        return rule.table_pt
    return rule.sub_pt if bold is True else rule.body_pt


def load_unify(path=None):
    """(통일 규칙, 문제 목록). 값이 이상하면 그 값만 기본값을 쓴다."""
    r, problems = UnifyRule(), []
    if path is None:
        path, _ = _current_path()        # 못 읽은 이유는 load() 가 알려 줌
    try:
        with open(path, encoding="utf-8-sig") as f:
            raw = json.load(f).get("문서 서식 통일", {})
    except (OSError, ValueError, AttributeError) as e:
        return r, [f"서식 파일을 못 읽어 문서 서식 통일은 기본값 사용: {e}"]
    if not isinstance(raw, dict):
        return r, ["'문서 서식 통일' 모양이 이상해 기본값 사용"]
    label = "문서 서식 통일"
    font = raw.get("글꼴")
    if font is not None:
        if str(font).strip():
            r.font = str(font).strip()
        else:
            problems.append(f"'{label}': 글꼴 이름이 비어 있어 기본값 사용")
    for key, attr, lo, hi in (("장평", "ratio", 50, 200), ("자간", "spacing", -50, 50),
                              ("본문 크기", "body_pt", 1, 300), ("소제목 크기", "sub_pt", 1, 300),
                              ("표 안 크기", "table_pt", 1, 300), ("제목 기준 크기", "title_pt", 1, 300),
                              ("줄간격", "line_spacing", 50, 500)):
        try:
            v = _num(raw, key, lo, hi, label)
        except ValueError as e:
            problems.append(f"{e} → 기본값 사용")
            continue
        if v is not None:
            setattr(r, attr, int(v) if attr in ("ratio", "spacing", "line_spacing") else v)
    for key, attr in (("글자색 검정으로", "black_text"), ("배경색 없애기", "no_background")):
        if key in raw:
            if isinstance(raw[key], bool):
                setattr(r, attr, raw[key])
            else:
                problems.append(f"'{label}': {key} 는 true/false → 기본값 사용")
    for p in problems:
        log.warning(p)
    return r, problems


# ── 설정 창에서 고친 값 저장 (2026-12-07: 다른 학교도 메모장 없이 서식을 바꾸게) ──
def _style_json(s):
    out = {"이름": s.name}
    for key, v in (("글꼴", s.font), ("크기", s.size_pt), ("굵게", s.bold), ("줄간격", s.line_spacing),
                   ("들여쓰기", s.indent_pt), ("왼쪽여백", s.left_pt)):
        if v is not None:
            out[key] = v
    return out


def _cleanup_json(r):
    return {"문단 위 간격": r.prev_pt, "문단 아래 간격": r.next_pt, "줄간격": r.line_spacing,
            "들여쓰기 없애기": r.no_indent, "빈 줄 없애기": r.drop_blank,
            "글자색 검정으로": r.black_text, "배경색 없애기": r.no_background}


def _unify_json(u):
    return {"글꼴": u.font, "장평": u.ratio, "자간": u.spacing, "본문 크기": u.body_pt, "소제목 크기": u.sub_pt,
            "표 안 크기": u.table_pt, "제목 기준 크기": u.title_pt, "줄간격": u.line_spacing,
            "글자색 검정으로": u.black_text, "배경색 없애기": u.no_background}


def _tidy(v):
    """10.0 → 10 처럼 메모장으로 볼 때 읽기 쉽게."""
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, dict):
        return {k: _tidy(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_tidy(x) for x in v]
    return v


def merge_settings(data, styles, cleanup, unify):
    """원래 파일 내용(data)에 새 값을 넣은 dict. 설명 글(설명·_설명)과 모르는 항목은 그대로 둔다."""
    out = dict(data) if isinstance(data, dict) else {}
    out["서식"] = [_style_json(s) for s in styles]
    old_c = out.get("붙여넣은 글 정리")
    out["붙여넣은 글 정리"] = dict(old_c if isinstance(old_c, dict) else {}, **_cleanup_json(cleanup))
    old_u = out.get("문서 서식 통일")
    out["문서 서식 통일"] = dict(old_u if isinstance(old_u, dict) else {}, **_unify_json(unify))
    return _tidy(out)


def save_settings(styles, cleanup, unify, path=None):
    """서식 설정 저장 (path 를 안 주면 USER_PATH). 저장 전 원래 파일을 .bak 으로 남긴다. 실패하면 예외."""
    source = path
    if path is None:
        path, (source, _) = USER_PATH, _current_path()     # 처음 저장할 때는 처음 값 파일의 설명 글을 이어받음
        os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        with open(source, encoding="utf-8-sig") as f:
            text = f.read()
        data = json.loads(text)
    except (OSError, ValueError):
        text, data = None, {}
    out = json.dumps(merge_settings(data, styles, cleanup, unify), ensure_ascii=False, indent=2) + "\n"
    if text is not None and source == path:
        with open(path + ".bak", "w", encoding="utf-8") as f:
            f.write(text)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(out)
    os.replace(tmp, path)       # 쓰다가 꺼져도 원래 파일이 반쯤 지워지지 않게
    log.info("서식 설정 저장: %s", path)
