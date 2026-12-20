"""겉모습: 한결(선생님 업무 도구)과 같은 밝은 바탕에 파란색. 글꼴과 아이콘은 한결에서 고른 것을 따라간다."""
import os
import re
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase, QIcon

from app import samtheme
from app.paths import ROOT

borrowed = set()      # 한결에서 빌려 화면에만 쓰는 글꼴 이름. 한글에는 없을 수 있어 [설정]의 글꼴 목록에서는 뺀다

STYLE = """
QWidget { color: #2B302E; }
Panel, QDialog { background: #F3F4F1; }
Panel { border: 1px solid #B9BFB8; }
QScrollArea, QScrollArea > QWidget > QWidget, QStackedWidget { background: transparent; }
QToolTip { background: #FFFFFF; color: #2B302E; border: 1px solid #D9DCD5; padding: 4px; }
#titleBar { background: #FFFFFF; border-bottom: 1px solid #E1E3DD; }
#titleText { font-weight: bold; }
#titleButton { color: #5C6360; background: transparent; border: none; padding: 0; }
#titleButton:hover { background: #E6EDFA; color: #2B302E; }
#status, #hint { color: #5F6865; }
QPushButton { background: #FFFFFF; border: 1px solid #D9DCD5; border-radius: 5px; padding: 4px 6px; }
QPushButton:hover { background: #E6EDFA; border-color: #9DB7E6; }
QPushButton:pressed { background: #D3E0F7; }
QPushButton:disabled { color: #9AA19E; background: #F3F4F1; }
#primary { background: #2B63C4; color: #FFFFFF; border-color: #2B63C4; padding: 5px 18px; }
#primary:hover { background: #2453A6; }
#primary:pressed { background: #1D4489; }
#symbolButton { padding: 2px 6px; font-size: 13px; }
#symbolButton:checked { background: #FFE9A8; border: 1px solid #C79A00; font-weight: bold; }
#groupTab { padding: 4px 0; }
#groupTab:pressed { background: #D3E0F7; }
#groupTab:checked { background: #2B63C4; color: #FFFFFF; border: 1px solid #2B63C4; }
#gongmunNote { color: #4A524F; background: #E6EDFA; padding: 5px 6px; border-radius: 5px; }
#tableGroupTitle { color: #2453A6; font-weight: bold; margin-top: 2px; }
QGroupBox { background: #FFFFFF; border: 1px solid #E1E3DD; border-radius: 8px; margin-top: 22px; padding: 8px; }
QGroupBox::title { subcontrol-origin: margin; left: 4px; top: 2px; color: #2453A6; font-weight: bold; }
"""


def _resource(name):
    return os.path.join(getattr(sys, "_MEIPASS", ROOT), name)


def apply(app):
    """프로그램을 켤 때 한 번. 한결이 없으면 원래 글꼴과 원래 아이콘으로 나온다."""
    hints = app.styleHints()
    if hasattr(hints, "setColorScheme"):      # 윈도우가 어두운 모드여도 밝은 화면으로 (글자가 안 보이는 일 막기)
        hints.setColorScheme(Qt.ColorScheme.Light)
    before = set(QFontDatabase.families())
    family, has_bold = samtheme.load_font()
    borrowed.update(set(QFontDatabase.families()) - before)
    style = STYLE
    if family:
        font = QFont(family)
        font.setPointSizeF(app.font().pointSizeF())
        app.setFont(font)
        if not has_bold:      # 굵은 글꼴이 따로 없는 글꼴은 억지로 굵게 하면 뭉개져 보인다
            style = re.sub(r"font-weight:\s*bold;", "", style)
    app.setStyleSheet(style)
    app.setWindowIcon(QIcon(samtheme.icon_path("hangul", _resource("icon.ico"))))
