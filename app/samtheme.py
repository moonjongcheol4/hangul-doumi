"""'한결'(선생님 업무 도구)에서 고른 글꼴과 아이콘을 따라간다.

켤 때 %LOCALAPPDATA%\\SamDoguham\\theme.json 을 한 번 읽는다. 한결을 안 쓰거나 파일에 문제가 있으면
아무것도 하지 않아서, 프로그램은 원래 글꼴과 원래 아이콘으로 나온다. 읽기만 하고 고치지 않는다.
"""
import json
import os

ROOT = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share"),
                    "SamDoguham")


def read_json(name):
    """한결 폴더의 JSON 파일을 읽는다. 없거나 깨졌으면 빈 값."""
    try:
        with open(os.path.join(ROOT, name), encoding="utf-8-sig") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _inside(path):
    """한결 폴더 안에 실제로 있는 경로만 믿는다. 아니면 빈 글자."""
    if not isinstance(path, str) or not path:
        return ""
    full = os.path.normcase(os.path.abspath(path))
    root = os.path.normcase(os.path.abspath(ROOT)) + os.sep
    return os.path.abspath(path) if full.startswith(root) and os.path.exists(full) else ""


def load_font():
    """고른 글꼴을 올린다 → (글꼴 이름, 굵은 글꼴이 따로 있는지). 못 쓰면 ("", False)."""
    from PySide6.QtGui import QFontDatabase

    def add(path):
        number = QFontDatabase.addApplicationFont(path) if path else -1
        names = QFontDatabase.applicationFontFamilies(number) if number >= 0 else []
        return names[0] if names else ""

    theme = read_json("theme.json")
    name = add(_inside(theme.get("fontFile")))
    if not name:
        return "", False
    return name, add(_inside(theme.get("fontFileBold"))) == name


def icon_path(tool_id, default):
    """고른 아이콘 세트의 그림 위치. 없으면 default."""
    folder = _inside(read_json("theme.json").get("iconFolder"))
    path = os.path.join(folder, tool_id + ".ico") if folder else ""
    return path if path and os.path.isfile(path) else default
