"""특수문자·문구 버튼 목록 불러오기 (한글 없이 테스트 가능).

목록은 data/symbols.json 에 있다 (코드에 박지 않음).
"""
import json
import os
from dataclasses import dataclass

from app.logger import get_logger
from app.paths import ROOT

log = get_logger()

SYMBOLS_PATH = os.path.join(ROOT,
                            "data", "symbols.json")


@dataclass
class SymbolButton:
    label: str               # 버튼에 보이는 글자
    text: str = ""           # 넣을 글자
    underline_blank: int = 0  # 0이 아니면 밑줄 빈칸(칸 수)
    tip: str = ""            # 마우스를 올리면 보이는 설명


@dataclass
class SymbolGroup:
    name: str
    buttons: list
    tab: str = ""            # 들어갈 탭 이름 (비어 있으면 묶음 이름이 곧 탭 이름)


def tab_layout(groups):
    """묶음들을 탭별로 모은다 → [(탭 이름, [묶음, ...]), ...] (처음 나온 순서대로)."""
    order, by_tab = [], {}
    for g in groups:
        key = g.tab or g.name
        if key not in by_tab:
            order.append(key)
            by_tab[key] = []
        by_tab[key].append(g)
    return [(k, by_tab[k]) for k in order]


def _parse_button(item):
    """버튼 하나를 읽는다. 잘못된 항목이면 None."""
    if isinstance(item, str):
        return SymbolButton(label=item, text=item) if item else None
    if isinstance(item, dict):
        label = str(item.get("이름", "")).strip()
        if not label:
            return None
        tip = str(item.get("설명", ""))
        if "밑줄칸" in item:
            try:
                n = int(item["밑줄칸"])
            except (TypeError, ValueError):
                return None
            return SymbolButton(label=label, underline_blank=max(1, min(n, 60)), tip=tip) if n > 0 else None
        text = item.get("글자", label)
        if not isinstance(text, str) or not text:
            return None
        return SymbolButton(label=label, text=text, tip=tip)
    return None


def load_groups(path=SYMBOLS_PATH):
    """(묶음 목록, 문제 메시지 목록) 을 돌려준다. 파일을 못 읽으면 빈 목록."""
    problems = []
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except Exception as e:  # noqa: BLE001
        log.exception("버튼 목록 파일을 읽지 못함: %s", path)
        return [], [f"버튼 목록 파일 오류: {e}"]

    groups = []
    raw_groups = data.get("묶음", []) if isinstance(data, dict) else []
    if not isinstance(raw_groups, list):        # 메모장으로 고치다 모양이 틀어져도 패널은 켜지도록
        problems.append("'묶음'이 목록([ ])이 아님")
        raw_groups = []
    for g in raw_groups:
        if not isinstance(g, dict) or not g.get("이름"):
            problems.append("이름 없는 묶음을 건너뜀")
            continue
        if not isinstance(g.get("버튼", []), list):
            problems.append(f"'{g['이름']}' 묶음의 '버튼'이 목록([ ])이 아님")
            continue
        buttons = []
        for item in g.get("버튼", []):
            b = _parse_button(item)
            if b is None:
                problems.append(f"'{g['이름']}' 묶음의 잘못된 버튼을 건너뜀: {item!r}")
            else:
                buttons.append(b)
        tab = g.get("탭", "")
        groups.append(SymbolGroup(name=str(g["이름"]), buttons=buttons,
                                  tab=str(tab).strip() if isinstance(tab, str) else ""))
    for p in problems:
        log.warning(p)
    return groups, problems
