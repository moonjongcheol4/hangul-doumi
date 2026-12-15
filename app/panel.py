"""패널 화면 (1단계: 뼈대).

- 항상 위, 제목줄 드래그로 이동, 오른쪽 아래 모서리로 크기 조절(최소 크기 있음)
- 접기·펼치기: ▲/▼ 버튼 또는 제목줄 더블클릭. 접어도 "한글 도우미" 글씨는 보임
- 투명도 슬라이더 30~100%
- 위치·크기·투명도·접힘 상태 저장/복원, 화면 밖으로 나가지 않게 보정
- ★ 가장 중요: 패널을 클릭해도 한글의 포커스·커서를 빼앗지 않음
  (Qt WindowDoesNotAcceptFocus + 윈도우 WS_EX_NOACTIVATE + WM_MOUSEACTIVATE 거절)
"""
import ctypes
import os
import re
import time
from ctypes import wintypes

from PySide6.QtCore import QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QFrame, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QSizeGrip, QSlider, QStackedWidget,
                               QVBoxLayout, QWidget)

from app import settings
from app.actions import convert
from app.actions.symbols import load_groups as load_symbol_groups, tab_layout
from app.actions.table import load_groups as load_table_groups
from app.actions.styles import decide_size, load as load_styles, load_unify
from app.actions.templates import load as load_doc_templates, prepare as prepare_doc_template
from app.flow_layout import FlowLayout
from app import window_watch as watch_mod
from app.hwp_link import HwpLink
from app.settings_dialog import SettingsDialog
from app.window_watch import WindowWatch
from app.logger import get_logger

log = get_logger()

# 윈도우 상수
GWL_EXSTYLE = -20
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080
WM_MOUSEACTIVATE = 0x0021
MA_NOACTIVATE = 3
SW_SHOWNOACTIVATE = 4

MIN_W, MIN_H = 200, 160
TITLE_H = 28
GONGMUN_NOTE = "공문은 '공문 도우미'에서 써요"


class TitleBar(QWidget):
    """제목줄: 드래그로 패널 이동, 더블클릭으로 접기·펼치기."""

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self._drag_offset = None
        self.setFixedHeight(TITLE_H)
        self.setObjectName("titleBar")
        self.setAttribute(Qt.WA_StyledBackground, True)  # 배경색이 칠해지도록

        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 0, 2, 0)
        lay.setSpacing(2)
        self.label = QLabel("한글 도우미")
        self.label.setObjectName("titleText")
        self.btn_fold = QPushButton("▲")
        self.btn_fold.setToolTip("접기 / 펼치기")
        self.btn_close = QPushButton("✕")
        self.btn_close.setToolTip("끝내기")
        for b in (self.btn_fold, self.btn_close):
            b.setFixedSize(24, 22)
            b.setObjectName("titleButton")
            b.setFocusPolicy(Qt.NoFocus)
        lay.addWidget(self.label)
        lay.addStretch()
        lay.addWidget(self.btn_fold)
        lay.addWidget(self.btn_close)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag_offset = e.globalPosition().toPoint() - self.panel.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag_offset is not None and e.buttons() & Qt.LeftButton:
            self.panel.move(e.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, e):
        if self._drag_offset is not None:
            self._drag_offset = None
            self.panel.keep_on_screen()
            self.panel.save_later()

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.panel.toggle_collapsed()


class Panel(QWidget):
    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint
                         | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        # 패널은 활성 창이 되지 않으므로(포커스 안 뺏기) Qt 기본값으로는 말풍선 설명이 안 뜬다 → 항상 보이게
        self.setAttribute(Qt.WA_AlwaysShowToolTips)
        self.setFocusPolicy(Qt.NoFocus)
        self.setWindowTitle("한글 도우미")
        self.setMinimumSize(MIN_W, TITLE_H)

        self.cfg = settings.load()
        self.hwp = HwpLink()
        self._expanded_height = max(MIN_H, int(self.cfg["panel_height"]))

        # 저장은 움직임이 멈춘 뒤 0.5초 후에 한 번만 (계속 쓰지 않게)
        self._save_timer = QTimer(self, singleShot=True, interval=500)
        self._save_timer.timeout.connect(self.save_now)

        self._build_ui()
        self._apply_style()
        self._restore_geometry()

        # 2단계: 활성 창 감지(0.4초마다), 한글 연결 확인(2초마다)
        self.watch = WindowWatch()
        self._connected = None
        self._status_hold_until = 0.0   # "완료!" 같은 알림을 잠깐 보여 줄 시간
        self._no_hide_until = 0.0       # 이 시각까지는 자동 숨김 안 함
        self._watch_timer = QTimer(self, interval=400)
        self._watch_timer.timeout.connect(self._on_watch)
        self._watch_timer.start()
        self._conn_timer = QTimer(self, interval=2000)
        self._conn_timer.timeout.connect(self._on_conn_check)
        self._conn_timer.start()
        QTimer.singleShot(0, self._on_conn_check)

    # ── 화면 구성 ─────────────────────────────────────────
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(1, 1, 1, 1)
        root.setSpacing(0)

        self.title = TitleBar(self)
        self.title.btn_fold.clicked.connect(self.toggle_collapsed)
        self.title.btn_close.clicked.connect(self.close)
        root.addWidget(self.title)

        self.body = QWidget()
        body = QVBoxLayout(self.body)
        body.setContentsMargins(8, 6, 8, 4)
        body.setSpacing(6)

        # 3단계: 특수문자·문구 버튼 (목록은 data/symbols.json)
        self._build_symbols(body)

        # 4단계: 선택한 글자 바꾸기
        conv = QHBoxLayout()
        conv.setSpacing(3)
        self.btn_money = QPushButton("금액 변환")
        self.btn_money.setToolTip("선택한 숫자 → 금416,690원(금사십일만육천육백구십원)")
        self.btn_money.clicked.connect(lambda: self._convert_selection(self._money))
        self.btn_date = QPushButton("날짜 변환")
        self.btn_date.setToolTip("선택한 6/10, 6.10, 2026-6-10 → 2026. 6. 10.(수)")
        self.btn_date.clicked.connect(lambda: self._convert_selection(convert.convert_date))
        for b in (self.btn_money, self.btn_date):
            b.setFocusPolicy(Qt.NoFocus)
            conv.addWidget(b)
        body.addLayout(conv)

        # 5단계: 형광펜
        mark = QHBoxLayout()
        mark.setSpacing(3)
        self.btn_mark_on = QPushButton("형광펜 넣기")
        self.btn_mark_on.setToolTip("선택한 글자에 노란 형광펜")
        self.btn_mark_on.clicked.connect(lambda: self._markpen(True))
        self.btn_mark_off = QPushButton("형광펜 빼기")
        self.btn_mark_off.setToolTip("선택한 글자의 형광펜 지우기")
        self.btn_mark_off.clicked.connect(lambda: self._markpen(False))
        for b in (self.btn_mark_on, self.btn_mark_off):
            b.setFocusPolicy(Qt.NoFocus)
            mark.addWidget(b)
        body.addLayout(mark)

        self.btn_diag = QPushButton("연결 진단")
        self.btn_diag.setFocusPolicy(Qt.NoFocus)
        self.btn_diag.clicked.connect(self._diagnose)
        self.btn_settings = QPushButton("설정")
        self.btn_settings.setFocusPolicy(Qt.NoFocus)
        self.btn_settings.setToolTip("학교 기본 서식·문서 서식 통일·붙여넣은 글 정리의 글꼴·크기")
        self.btn_settings.clicked.connect(lambda: self._open_settings())
        diag_row = QHBoxLayout()
        diag_row.addWidget(self.btn_diag)
        diag_row.addWidget(self.btn_settings)
        body.addLayout(diag_row)

        self.chk_autohide = QCheckBox("한글을 안 쓸 때 숨기기")
        self.chk_autohide.setFocusPolicy(Qt.NoFocus)
        self.chk_autohide.setChecked(bool(self.cfg["auto_hide"]))
        self.chk_autohide.toggled.connect(self._on_autohide)
        body.addWidget(self.chk_autohide)

        # 투명도
        row = QHBoxLayout()
        row.addWidget(QLabel("투명도"))
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(30, 100)
        self.slider.setFocusPolicy(Qt.NoFocus)
        self.slider.setValue(self.cfg["opacity"])
        self.slider.valueChanged.connect(self._on_opacity)
        self.lbl_opacity = QLabel(f"{self.cfg['opacity']}%")
        self.lbl_opacity.setFixedWidth(36)
        row.addWidget(self.slider)
        row.addWidget(self.lbl_opacity)
        body.addLayout(row)
        root.addWidget(self.body)

        # 상태 표시줄 + 크기 조절 손잡이
        bottom = QHBoxLayout()
        bottom.setContentsMargins(8, 0, 0, 0)
        self.status = QLabel("준비")
        self.status.setObjectName("status")
        self.grip = QSizeGrip(self)
        self.grip.setToolTip("끌어서 크기 조절")
        bottom.addWidget(self.status, 1)
        bottom.addWidget(self.grip, 0, Qt.AlignBottom | Qt.AlignRight)
        self.bottom = QWidget()
        self.bottom.setLayout(bottom)
        root.addWidget(self.bottom)

        self.setWindowOpacity(self.cfg["opacity"] / 100)

    def _build_symbols(self, body):
        groups, problems = load_symbol_groups()
        if problems:
            QTimer.singleShot(500, lambda: self.flash_status(f"실패: {problems[0]}", seconds=10))

        # 묶음 고르기 (공문 / 과학 / 학습지 / 문구)
        tabs = QHBoxLayout()
        tabs.setSpacing(2)
        self.group_buttons = QButtonGroup(self)
        self.group_buttons.setExclusive(True)
        self.symbol_pages = QStackedWidget()
        self.symbol_pages.setFocusPolicy(Qt.NoFocus)

        # 정리(2026-12-07): "탭"이 같은 묶음은 탭 하나에 제목을 달고 모은다 (공문·과학·학습지 → '기호')
        layout = tab_layout(groups)
        for i, (tab_name, members) in enumerate(layout):
            tab = QPushButton(tab_name)
            tab.setCheckable(True)
            tab.setFocusPolicy(Qt.NoFocus)
            tab.setObjectName("groupTab")
            self.group_buttons.addButton(tab, i)
            tabs.addWidget(tab)

            inner = QWidget()
            lay = QVBoxLayout(inner)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(3)
            for g in members:
                if len(members) > 1:
                    head = QLabel(g.name)
                    head.setObjectName("tableGroupTitle")
                    lay.addWidget(head)
                box = QWidget()
                flow = FlowLayout(box, spacing=3)
                for b in g.buttons:
                    btn = QPushButton(b.label)
                    btn.setFocusPolicy(Qt.NoFocus)
                    btn.setObjectName("symbolButton")
                    if len(b.label) == 1:
                        btn.setFixedSize(30, 28)          # 글자 하나짜리는 작은 네모 버튼
                    else:
                        btn.setFixedHeight(28)
                    btn.setToolTip(b.tip or f"커서 위치에 '{b.text}' 넣기")
                    btn.clicked.connect(lambda _=False, sb=b: self._insert_symbol(sb))
                    flow.addWidget(btn)
                lay.addWidget(box)
            lay.addStretch()
            scroll = QScrollArea()
            scroll.setWidget(inner)
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            scroll.setFocusPolicy(Qt.NoFocus)
            self.symbol_pages.addWidget(scroll)

        names = [name for name, _ in layout]
        # 6단계: 표 버튼은 같은 줄의 '표' 탭으로 (목록은 data/table.json)
        if self._add_table_tab(tabs, len(names)):
            names.append("표")
        # 7단계: 서식 맞추기 탭 (data/styles.json)
        if self._add_style_tab(tabs, len(names)):
            names.append("서식")
        # 9단계: '틀' 탭에 계획서·보고서 틀 (공문 본문 틀은 2026-12-15 공문 도우미로 옮김)
        if self._add_template_tab(tabs, len(names)):
            names.append("틀")

        body.addLayout(tabs)
        body.addWidget(self.symbol_pages, 1)

        if not names:
            self.symbol_pages.addWidget(QLabel("버튼 목록이 없습니다\n(data/symbols.json 확인)"))
            return
        last = self.cfg["symbol_group"]
        old = {g.name: (g.tab or g.name) for g in groups}   # 예전 탭 이름(공문 등) → 지금 탭(기호)
        old["기안"] = "틀"
        last = last if last in names else old.get(last, last)
        start = names.index(last) if last in names else 0
        self.group_buttons.button(start).setChecked(True)
        self.symbol_pages.setCurrentIndex(start)
        self._group_names = names
        self.group_buttons.idClicked.connect(self._on_group)

    def _add_table_tab(self, tabs, index):
        """'표' 탭과 그 안의 버튼(칸 / 테두리 / 꾸미기 묶음)을 만든다. 만들었으면 True."""
        groups, problems = load_table_groups()
        if problems:
            QTimer.singleShot(800, lambda: self.flash_status(f"실패: {problems[0]}", seconds=10))
        if not groups:
            return False
        tab = QPushButton("표")
        tab.setCheckable(True)
        tab.setFocusPolicy(Qt.NoFocus)
        tab.setObjectName("groupTab")
        self.group_buttons.addButton(tab, index)
        tabs.addWidget(tab)

        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.edge_buttons = {}     # 선 고르기: 선 이름 → 켜고 끄는 버튼
        saved_edges = self.cfg.get("border_edges") or []
        for g in groups:
            title = QLabel(g.name)
            title.setObjectName("tableGroupTitle")
            title.setWordWrap(True)
            lay.addWidget(title)
            box = QWidget()
            flow = FlowLayout(box, spacing=3)
            for b in g.buttons:
                btn = QPushButton(b.label)
                btn.setFocusPolicy(Qt.NoFocus)
                btn.setObjectName("symbolButton")
                btn.setFixedHeight(26)
                btn.setToolTip(b.tip or b.label)
                if b.action == "선고르기" and b.params["edge"] != "전체":
                    btn.setCheckable(True)
                    btn.setChecked(b.params["edge"] in saved_edges)
                    self.edge_buttons[b.params["edge"]] = btn
                    btn.toggled.connect(self._on_edges_changed)
                else:
                    btn.clicked.connect(lambda _=False, tb=b: self._table_action(tb))
                flow.addWidget(btn)
            lay.addWidget(box)
        lay.addStretch()
        scroll = QScrollArea()
        scroll.setWidget(inner)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFocusPolicy(Qt.NoFocus)
        self.symbol_pages.addWidget(scroll)
        return True

    def _add_style_tab(self, tabs, index):
        """'서식' 탭: 학교 기본 서식 버튼들 + 붙여넣은 글 정리. 만들었으면 True."""
        self.text_styles, self.cleanup_rule, problems = load_styles()
        if problems:
            QTimer.singleShot(1100, lambda: self.flash_status(f"실패: {problems[0]}", seconds=10))
        tab = QPushButton("서식")
        tab.setCheckable(True)
        tab.setFocusPolicy(Qt.NoFocus)
        tab.setObjectName("groupTab")
        self.group_buttons.addButton(tab, index)
        tabs.addWidget(tab)

        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)
        title = QLabel("학교 기본 서식 (선택한 글, 선택 없으면 커서 문단)")
        title.setObjectName("tableGroupTitle")
        title.setWordWrap(True)
        lay.addWidget(title)
        box = QWidget()
        self.style_flow = FlowLayout(box, spacing=3)
        self._fill_style_buttons()
        lay.addWidget(box)
        title2 = QLabel("붙여넣은 글 정리 (워드·웹에서 가져온 글을 선택하고)")
        title2.setObjectName("tableGroupTitle")
        title2.setWordWrap(True)
        lay.addWidget(title2)
        self.clean_btn = QPushButton("붙여넣은 글 정리")
        self.clean_btn.setFocusPolicy(Qt.NoFocus)
        self.clean_btn.clicked.connect(self._cleanup_pasted)
        lay.addWidget(self.clean_btn)
        # 문서 서식 통일 (2026-12-07): 여러 선생님 글을 모은 문서를 한 서식으로
        self.unify_rule, unify_problems = load_unify()
        if unify_problems:
            QTimer.singleShot(1300, lambda: self.flash_status(f"실패: {unify_problems[0]}", seconds=10))
        title3 = QLabel("문서 서식 통일 (여러 사람 글을 모은 문서 · 표 안까지)")
        title3.setObjectName("tableGroupTitle")
        title3.setWordWrap(True)
        lay.addWidget(title3)
        self.unify_btn = QPushButton(self.UNIFY_TEXT)
        self.unify_btn.setFocusPolicy(Qt.NoFocus)
        self.unify_btn.clicked.connect(self._unify_document)
        self._unify_armed = False
        self._unify_timer = QTimer(self)
        self._unify_timer.setSingleShot(True)
        self._unify_timer.timeout.connect(self._unify_disarm)
        lay.addWidget(self.unify_btn)
        self._refresh_style_tips()
        lay.addStretch()
        scroll = QScrollArea()
        scroll.setWidget(inner)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFocusPolicy(Qt.NoFocus)
        self.symbol_pages.addWidget(scroll)
        return True

    def _template_section(self, lay, title_text, items, tip_of, on_click):
        """'틀' 탭 안에 제목 + 버튼 묶음 하나를 붙인다."""
        title = QLabel(title_text)
        title.setObjectName("tableGroupTitle")
        title.setWordWrap(True)
        lay.addWidget(title)
        box = QWidget()
        flow = FlowLayout(box, spacing=3)
        for t in items:
            btn = QPushButton(t.name)
            btn.setFocusPolicy(Qt.NoFocus)
            btn.setObjectName("symbolButton")
            btn.setFixedHeight(26)
            btn.setToolTip(tip_of(t))
            btn.clicked.connect(lambda _=False, tp=t: on_click(tp))
            flow.addWidget(btn)
        lay.addWidget(box)

    def _add_template_tab(self, tabs, index):
        """'틀' 탭: 공문 도우미 안내 한 줄 + 계획서·보고서 틀(9단계). 만들었으면 True."""
        docs, problems = load_doc_templates()
        if problems:
            QTimer.singleShot(1400, lambda: self.flash_status(f"실패: {problems[0]}", seconds=10))
        if not docs:
            return False
        tab = QPushButton("틀")
        tab.setCheckable(True)
        tab.setFocusPolicy(Qt.NoFocus)
        tab.setObjectName("groupTab")
        self.group_buttons.addButton(tab, index)
        tabs.addWidget(tab)

        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)
        note = QLabel(GONGMUN_NOTE)
        note.setObjectName("gongmunNote")
        note.setWordWrap(True)
        lay.addWidget(note)
        self._template_section(
            lay, "계획서·보고서 (한글 빈 줄에 서식·표 그대로 넣기)", docs,
            lambda t: (t.tip + "\n\n" if t.tip else "") + f"파일: templates\\{os.path.basename(t.path)}",
            self._insert_doc_template)
        lay.addStretch()
        scroll = QScrollArea()
        scroll.setWidget(inner)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFocusPolicy(Qt.NoFocus)
        self.symbol_pages.addWidget(scroll)
        return True

    def _insert_doc_template(self, tpl):
        ok, msg = self.hwp.connect()
        if ok:
            try:
                # {올해}·{학년도} 를 그해 연도로 바꾸고, 표 너비를 지금 문서의 쪽 여백에 맞춘 복사본
                path = prepare_doc_template(tpl, text_width=self.hwp.text_width())
            except Exception as e:  # noqa: BLE001
                log.exception("틀 복사본 만들기 실패: %s", tpl.path)
                self.flash_status(f"실패: 틀 파일을 준비하지 못함 ({e})", seconds=8)
                return
            ok, msg = self.hwp.insert_file(path)
            if ok:
                msg = f"완료! '{tpl.name}' 틀을 넣음 · ○○ 자리를 채우세요"
        self.flash_status(msg, seconds=6)

    def _apply_style_button(self, style):
        ok, msg = self.hwp.connect()
        if ok:
            ok, msg = self.hwp.apply_text_style(style)
        self.flash_status(msg, seconds=5)

    def _cleanup_pasted(self):
        ok, msg = self.hwp.connect()
        if ok:
            ok, msg = self.hwp.cleanup_pasted(self.cleanup_rule)
        self.flash_status(msg, seconds=8)

    def _fill_style_buttons(self):
        """학교 기본 서식 버튼을 (다시) 만든다. 설정 창에서 저장한 뒤에도 불림."""
        while self.style_flow.count():
            item = self.style_flow.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for s in self.text_styles:
            btn = QPushButton(s.name)
            btn.setFocusPolicy(Qt.NoFocus)
            btn.setObjectName("symbolButton")
            btn.setFixedHeight(26)
            parts = [p for p in (s.font, f"{s.size_pt:g}pt" if s.size_pt else "",
                                 "굵게" if s.bold else "", f"줄 간격 {s.line_spacing}%" if s.line_spacing else "") if p]
            btn.setToolTip(" / ".join(parts))
            btn.clicked.connect(lambda _=False, st=s: self._apply_style_button(st))
            self.style_flow.addWidget(btn)

    def _refresh_style_tips(self):
        c, u = self.cleanup_rule, self.unify_rule
        parts = [f"문단 위·아래 간격 {c.prev_pt:g}·{c.next_pt:g}pt", f"줄 간격 {c.line_spacing}%"]
        parts += [t for on, t in ((c.no_indent, "들여쓰기 없애기"), (c.drop_blank, "빈 줄 없애기"),
                                  (c.no_background, "배경색 없애기"), (c.black_text, "글자색 검정")) if on]
        self.clean_btn.setToolTip(", ".join(parts) + "\n(값은 아래 [설정]에서 바꿈)")
        self.unify_btn.setToolTip(
            f"{u.font} · 장평 {u.ratio}% · 자간 {u.spacing}%\n"
            f"본문 {u.body_pt:g}pt (문단 전체가 굵은 소제목 {u.sub_pt:g}pt) · 표 안 {u.table_pt:g}pt\n"
            f"{u.title_pt:g}pt 이상 큰 제목은 크기 그대로 · 본문 줄 간격 {u.line_spacing}% · 들여쓰기는 그대로\n"
            "선택이 없으면 문서 전체, 선택하면 그 부분만 (값은 아래 [설정]에서 바꿈)")

    def _open_settings(self):
        dlg = SettingsDialog(self.text_styles, self.cleanup_rule, self.unify_rule, parent=self)
        dlg.move(max(0, self.x() - dlg.width() - 8), self.y())
        if dlg.exec():
            self.text_styles, self.cleanup_rule, self.unify_rule = dlg.styles, dlg.cleanup, dlg.unify
            self._fill_style_buttons()
            self._refresh_style_tips()
            self.flash_status("완료! 설정을 저장하고 바로 적용함", seconds=5)

    UNIFY_TEXT = "문서 서식 통일"

    def _unify_disarm(self):
        self._unify_armed = False
        self.unify_btn.setText(self.UNIFY_TEXT)

    def _unify_document(self):
        # 한 번에 많이 바꾸고 되돌리기도 여러 번이라, 실수로 누르지 않게 '한 번 더 누르기'로 확인
        # (패널은 한글에서 포커스를 뺏지 않는 창이라 확인 대화상자 대신 버튼 글자를 바꿈)
        if not self._unify_armed:
            self._unify_armed = True
            self.unify_btn.setText("한 번 더 누르면 통일 (먼저 Ctrl+S 저장 권장)")
            self._unify_timer.start(5000)
            self.flash_status("문서 글꼴·크기를 한꺼번에 바꿔요. 되돌리기가 여러 번이라 먼저 저장해 두세요", seconds=5)
            return
        self._unify_timer.stop()
        self._unify_disarm()
        ok, msg = self.hwp.connect()
        if ok:
            self.flash_status("통일하는 중… (문서가 길면 몇 초 걸려요)", seconds=30)
            QApplication.processEvents()
            ok, msg = self.hwp.unify_document(self.unify_rule, decide_size)
        self.flash_status(msg, seconds=10)

    def _chosen_edges(self):
        return [name for name, btn in self.edge_buttons.items() if btn.isChecked()]

    def _on_edges_changed(self, _=None):
        edges = self._chosen_edges()
        self.cfg["border_edges"] = edges
        self.save_later()
        self.flash_status(f"고른 선: {'·'.join(edges)}" if edges else "고른 선 없음 → 모든 선이 바뀜", seconds=4)

    def _table_action(self, tb):
        if tb.action == "선고르기":            # '전체' → 고른 선 모두 끄기 (한글 명령 아님)
            for btn in self.edge_buttons.values():
                btn.blockSignals(True)
                btn.setChecked(False)
                btn.blockSignals(False)
            self._on_edges_changed()
            return
        ok, msg = self.hwp.connect()
        if ok:
            p, a, h = tb.params, tb.action, self.hwp
            if a == "합치기":
                ok, msg = h.table_merge()
            elif a == "나누기":
                ok, msg = h.table_split(p["rows"], p["cols"])
            elif a in ("줄넣기", "칸넣기"):
                ok, msg = h.table_insert(p["where"])
            elif a in ("줄지우기", "칸지우기"):
                ok, msg = h.table_delete(a == "줄지우기")
            elif a in ("너비같게", "높이같게"):
                ok, msg = h.table_same_size(a == "너비같게")
            elif a == "테두리":
                ok, msg = h.table_border(p.get("outer"), p.get("inner"), p.get("line"),
                                         self._chosen_edges())
            elif a == "제목줄":
                ok, msg = h.table_header(p["rgb"], p["center"], p["bold"])
            elif a == "안여백":
                ok, msg = h.table_cell_margin(p["left"], p["right"], p["top"], p["bottom"])
        self.flash_status(msg, seconds=5)

    def _on_group(self, i):
        self.symbol_pages.setCurrentIndex(i)
        self.cfg["symbol_group"] = self._group_names[i]
        self.save_later()

    def _insert_symbol(self, sb):
        ok, msg = self.hwp.connect()
        if ok:
            if sb.underline_blank:
                ok, msg = self.hwp.insert_underline_blank(sb.underline_blank)
            else:
                ok, msg = self.hwp.insert_text(sb.text)
        self.flash_status(msg)

    def _money(self, text):
        return convert.convert_money(text, bool(self.cfg["money_il_before_cheon"]),
                                     bool(self.cfg["money_jeong"]))

    def _convert_selection(self, func):
        """선택한 글자를 읽어 func 로 바꾼 뒤, 선택 자리에 넣는다."""
        ok, msg = self.hwp.connect()
        if ok:
            ok, text = self.hwp.get_selected_text()
            if not ok:
                msg = text
            else:
                ok, result = func(text)
                if ok:
                    ok, msg = self.hwp.insert_text(result)   # 선택된 상태라 선택 글자가 바뀜
                else:
                    msg = f"실패: {result}"
                    log.info("변환 안 함: %r → %s", text, result)
        self.flash_status(msg, seconds=5)

    def _markpen(self, on):
        ok, msg = self.hwp.connect()
        if ok:
            color = str(self.cfg.get("markpen_color") or "#FFFF00")
            if on and not re.fullmatch(r"#?[0-9A-Fa-f]{6}", color):
                log.warning("형광펜 색 설정이 이상해 노랑 사용: %r", color)
                color = "#FFFF00"
            ok, msg = self.hwp.set_markpen(color if on else None)
        self.flash_status(msg, seconds=5)

    def _apply_style(self):
        self.setStyleSheet("""
            Panel { background: #f7f7f7; border: 1px solid #8a8a8a; }
            #titleBar { background: #2f5d8a; }
            #titleText { color: white; font-weight: bold; }
            #titleButton { color: white; background: transparent; border: none; }
            #titleButton:hover { background: rgba(255,255,255,0.25); }
            #status { color: #444; }
            QPushButton { padding: 4px; }
            #symbolButton { padding: 2px 6px; font-size: 13px; }
            #groupTab { padding: 3px 0; }
            #groupTab:checked { background: #2f5d8a; color: white; border: 1px solid #2f5d8a; }
            #gongmunNote { color: #555; background: #e8eef5; padding: 5px 6px; border-radius: 4px; }
            #tableGroupTitle { color: #2f5d8a; font-weight: bold; margin-top: 2px; }
            #symbolButton:checked { background: #ffd54f; border: 1px solid #c79a00; font-weight: bold; }
        """)
        self.setAttribute(Qt.WA_StyledBackground, True)

    # ── 포커스 빼앗지 않기 ───────────────────────────────
    def showEvent(self, e):
        super().showEvent(e)
        try:
            hwnd = int(self.winId())
            user32 = ctypes.windll.user32
            user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
            ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
            user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE,
                                     ctypes.c_ssize_t(ex | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW))
        except Exception:  # noqa: BLE001
            log.exception("WS_EX_NOACTIVATE 설정 실패")
            self.set_status("실패: 포커스 설정 오류(로그 확인)")

    def nativeEvent(self, event_type, message):
        # 마우스로 눌러도 '활성 창'이 되지 않도록 거절
        if event_type == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_MOUSEACTIVATE:
                return True, MA_NOACTIVATE
        return super().nativeEvent(event_type, message)

    # ── 기능 ─────────────────────────────────────────────
    def set_status(self, text):
        self.status.setText(text)
        self.status.setToolTip(text)

    def _on_opacity(self, v):
        self.setWindowOpacity(v / 100)
        self.lbl_opacity.setText(f"{v}%")
        self.cfg["opacity"] = v
        self.save_later()

    def _diagnose(self):
        ok, msg = self.hwp.diagnose()
        self.flash_status(msg, seconds=8)
        log.info("연결 진단: %s", msg)

    def flash_status(self, text, seconds=3):
        """알림 문구를 잠깐 보여 준 뒤 연결 상태 문구로 돌아간다."""
        self.set_status(text)
        self._status_hold_until = time.monotonic() + seconds

    # ── 2단계: 연결 확인 · 활성 창 감지 ──────────────────
    def _on_conn_check(self):
        connected, msg = self.hwp.check()
        changed = connected != self._connected
        self._connected = connected
        if changed or time.monotonic() >= self._status_hold_until:
            if self.status.text() != msg:
                self.set_status(msg)

    def _restore_if_minimized(self):
        """작업 표시줄 단추가 없는 창이라, 최소화되면(예: Win+D) 다시 꺼낼 방법이 없다.
        → 최소화돼 있으면 포커스를 빼앗지 않고(SW_SHOWNOACTIVATE) 원래 크기로 되돌린다."""
        if self.isMinimized():
            try:
                ctypes.windll.user32.ShowWindow(int(self.winId()), SW_SHOWNOACTIVATE)
                log.info("최소화된 패널을 되돌림")
            except Exception:  # noqa: BLE001
                log.exception("최소화 되돌리기 실패")

    def _on_watch(self):
        if not self.isHidden():
            self._restore_if_minimized()
        if not self.cfg["auto_hide"]:
            if self.isHidden():
                self.show()
            return
        if time.monotonic() < self._no_hide_until:   # 방금 불려 나왔으면 잠깐 숨기지 않음
            return
        kind, _ = self.watch.foreground_kind()
        if kind in (watch_mod.HWP, watch_mod.EDUFINE):
            if self.isHidden():
                self.show()
        elif kind == watch_mod.OTHER:
            if not self.isHidden():
                self.hide()
        # SELF(패널 자신)·NONE(잠깐 창이 없음)일 때는 그대로 둔다

    def _on_autohide(self, on):
        self.cfg["auto_hide"] = on
        self.save_later()

    def bring_forward(self):
        """두 번째 실행이 들어왔을 때: 숨겨져 있어도 보여 주고 펼친다."""
        self._no_hide_until = time.monotonic() + 3
        self.show()
        self._restore_if_minimized()
        self.raise_()
        if self.cfg["collapsed"]:
            self.set_collapsed(False)
        self.keep_on_screen()
        self.flash_status("이미 실행 중입니다")

    def toggle_collapsed(self):
        self.set_collapsed(not self.cfg["collapsed"])
        self.save_later()

    def set_collapsed(self, collapsed):
        if collapsed and not self.cfg["collapsed"]:
            self._expanded_height = self.height()
        self.cfg["collapsed"] = collapsed
        self.body.setVisible(not collapsed)
        self.bottom.setVisible(not collapsed)
        self.title.btn_fold.setText("▼" if collapsed else "▲")
        if collapsed:
            self.setMinimumHeight(TITLE_H + 2)
            self.setFixedHeight(TITLE_H + 2)
        else:
            self.setMinimumHeight(MIN_H)
            self.setMaximumHeight(16777215)
            self.resize(self.width(), max(MIN_H, self._expanded_height))
        self.keep_on_screen()

    # ── 위치 저장·복원 ───────────────────────────────────
    def _restore_geometry(self):
        w = max(MIN_W, int(self.cfg["panel_width"]))
        self.resize(w, self._expanded_height)
        x, y = self.cfg["panel_x"], self.cfg["panel_y"]
        if x is None or y is None:
            area = QGuiApplication.primaryScreen().availableGeometry()
            x, y = area.right() - w - 20, area.top() + 80
        self.move(int(x), int(y))
        self.set_collapsed(bool(self.cfg["collapsed"]))
        self.keep_on_screen()

    def keep_on_screen(self):
        """제목줄이 어느 화면 안에 다 들어오도록 위치를 보정한다."""
        geo = self.frameGeometry()
        title_rect = QRect(geo.topLeft(), QPoint(geo.right(), geo.top() + TITLE_H))
        screens = QGuiApplication.screens()
        if any(s.availableGeometry().contains(title_rect) for s in screens):
            return
        # 가장 가까운 화면 안으로 밀어 넣기
        screen = QGuiApplication.screenAt(geo.center()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        x = min(max(geo.x(), area.left()), area.right() - geo.width() + 1)
        y = min(max(geo.y(), area.top()), area.bottom() - TITLE_H)
        self.move(x, y)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.save_later()

    def save_later(self):
        self._save_timer.start()

    def save_now(self):
        geo = self.frameGeometry()
        self.cfg["panel_x"], self.cfg["panel_y"] = geo.x(), geo.y()
        self.cfg["panel_width"] = self.width()
        self.cfg["panel_height"] = self._expanded_height if self.cfg["collapsed"] else self.height()
        settings.save(self.cfg)

    def closeEvent(self, e):
        self.save_now()
        log.info("패널 종료")
        super().closeEvent(e)
        QApplication.instance().quit()  # Tool 창은 닫아도 저절로 안 끝나므로 직접 종료
