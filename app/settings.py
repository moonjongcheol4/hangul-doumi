"""설정 저장·불러오기. 파일: %APPDATA%\\한글도우미\\settings.json

사람이 메모장으로 열어 고칠 수 있게 JSON으로 저장한다.
파일이 없거나 망가져 있으면 기본값을 쓴다.
"""
import copy
import json
import os

from app.logger import get_logger

log = get_logger()

SETTINGS_DIR = os.path.join(os.environ.get("APPDATA", "."), "한글도우미")
SETTINGS_PATH = os.path.join(SETTINGS_DIR, "settings.json")

DEFAULTS = {
    "panel_x": None,        # None이면 화면 오른쪽 위에 놓음
    "panel_y": None,
    "panel_width": 240,
    "panel_height": 360,
    "opacity": 85,          # 30~100 (%)
    "collapsed": False,
    "auto_hide": True,      # 한글을 안 쓸 때 패널 숨기기
    "symbol_group": "",     # 마지막으로 고른 특수문자 묶음 이름 (빈 값이면 첫 묶음)
    "money_il_before_cheon": True,   # 금액 한글: 1000 → '일천'(True) / '천'(False)
    "money_jeong": False,            # 금액 한글 끝에 '정' 붙이기 (…원정)
    "markpen_color": "#FFFF00",      # 형광펜 색 (기본 노랑)
    "border_edges": [],              # 이제 쓰지 않는다 (1.1.0부터 '선 고르기'는 켤 때마다 꺼진 채로 시작)
    # 아래 둘은 이제 쓰지 않는다 (2026-12-15 공문 도우미로 옮김). 예전에 저장한 암호화 키가 지워지지 않게 이름만 남긴다
    "ai": {},
    "ai_writer": {},
}


def _fix_types(data: dict) -> None:
    """메모장으로 고치다 값 모양이 틀린 항목(예: 너비에 글자)은 기본값으로 되돌린다.
    그대로 두면 패널이 켜지다 멈출 수 있다."""
    for key, default in DEFAULTS.items():
        v = data[key]
        if key in ("panel_x", "panel_y"):                     # 숫자 또는 null(자동 위치)
            ok = v is None or (isinstance(v, (int, float)) and not isinstance(v, bool))
        elif isinstance(default, bool):
            ok = isinstance(v, bool)
        elif isinstance(default, int):
            ok = isinstance(v, (int, float)) and not isinstance(v, bool)
        elif isinstance(default, list):
            ok = isinstance(v, list)
        elif isinstance(default, dict):
            ok = isinstance(v, dict)
        elif isinstance(default, str):
            ok = isinstance(v, str)
        else:
            ok = True
        if not ok:
            log.warning("설정 '%s' 값 %r 이 이상해 기본값 %r 을 씀", key, v, default)
            data[key] = copy.deepcopy(default)
        elif isinstance(v, float) and key != "opacity":
            data[key] = int(v)


def load() -> dict:
    data = copy.deepcopy(DEFAULTS)   # 안의 dict·list 를 고쳐도 기본값이 바뀌지 않게
    try:
        # utf-8-sig: 메모장·파워셸이 파일 앞에 붙이는 BOM 표시가 있어도 읽음
        with open(SETTINGS_PATH, encoding="utf-8-sig") as f:
            saved = json.load(f)
        if isinstance(saved, dict):
            data.update({k: v for k, v in saved.items() if k in DEFAULTS})
    except FileNotFoundError:
        pass
    except Exception:  # noqa: BLE001
        log.exception("설정 파일을 읽지 못해 기본값을 씀: %s", SETTINGS_PATH)
    _fix_types(data)
    # 투명도 범위 보정
    try:
        data["opacity"] = max(30, min(100, int(data["opacity"])))
    except (TypeError, ValueError):
        data["opacity"] = DEFAULTS["opacity"]
    return data


def save(data: dict) -> None:
    try:
        os.makedirs(SETTINGS_DIR, exist_ok=True)
        tmp = SETTINGS_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, SETTINGS_PATH)  # 저장 도중 꺼져도 파일이 깨지지 않게
    except Exception:  # noqa: BLE001
        log.exception("설정 저장 실패")
