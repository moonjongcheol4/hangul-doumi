"""설정 창 (2026-12-07 사용자 요청: 다른 학교 선생님도 메모장 없이 글꼴·크기를 바꾸게).

저장 버튼은 스크롤 밖 아래에 고정 (작은 노트북 화면에서 잘려 [저장]이 안 보이던 품의 도우미 경험).
[AI] 탭(API 키)은 2026-12-15 공문 도우미로 옮기면서 뺐다.

서식 설정(처음 값 data/styles.json)의 세 부분을 화면에서 고친다. 바꾼 값은 %APPDATA%\\한글도우미\\styles.json 에 저장.
  - 학교 기본 서식 (큰 제목·소제목·본문 버튼)
  - 붙여넣은 글 정리
  - 문서 서식 통일
한글은 건드리지 않는다. 서식 저장은 app.actions.styles.save_settings 가 한다.
"""
import copy

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QDoubleSpinBox, QFontComboBox, QFormLayout,
                               QGridLayout, QGroupBox, QHBoxLayout, QLabel, QMessageBox, QPushButton, QScrollArea,
                               QSpinBox, QVBoxLayout, QWidget)

from app import theme
from app.actions.styles import save_settings
from app.logger import get_logger

log = get_logger()


def _font_box(name):
    box = QFontComboBox()
    box.setEditable(True)          # 이 PC에 없는 글꼴 이름도 그대로 보이고 고칠 수 있게
    names = box.model()            # 한결에서 빌린 화면 글꼴은 한글에 없을 수 있으니 고르지 못하게 뺀다
    for row in reversed(range(names.rowCount())):
        if names.index(row, 0).data() in theme.borrowed:
            names.removeRow(row)
    box.setCurrentFont(QFont(name or ""))
    box.setEditText(name or "")
    box.setMinimumWidth(150)
    return box


def _pt_box(value, lo=1, hi=100):
    box = QDoubleSpinBox()
    box.setRange(lo, hi)
    box.setDecimals(1)
    box.setSingleStep(1)
    box.setSuffix(" pt")
    box.setValue(value if value is not None else 10)
    return box


def _int_box(value, lo, hi, suffix):
    box = QSpinBox()
    box.setRange(lo, hi)
    box.setSuffix(suffix)
    box.setValue(int(value))
    return box


class SettingsDialog(QDialog):
    """저장에 성공하면 accept() 로 닫힌다. 새 값은 self.styles / self.cleanup / self.unify."""

    def __init__(self, styles, cleanup, unify, path=None, parent=None):
        super().__init__(parent)
        # 패널은 한글에서 포커스를 뺏지 않는 창이지만, 이 창은 글자를 입력해야 하므로 보통 창으로 띄움
        self.setWindowFlags(Qt.Dialog | Qt.WindowStaysOnTopHint | Qt.WindowCloseButtonHint)
        self.setWindowTitle("한글 서식 · 설정")
        self.path = path
        self.styles = copy.deepcopy(styles)
        self.cleanup = copy.deepcopy(cleanup)
        self.unify = copy.deepcopy(unify)
        self.font_boxes = []

        outer = QVBoxLayout(self)
        tip = QLabel("학교마다 다른 글꼴·크기를 여기서 바꿉니다. 저장하면 패널 버튼에 바로 적용돼요.")
        tip.setWordWrap(True)
        outer.addWidget(tip)

        # 모든 글꼴 한꺼번에
        row = QHBoxLayout()
        row.addWidget(QLabel("모든 글꼴을 한꺼번에:"))
        self.all_font = _font_box(self.unify.font)
        row.addWidget(self.all_font, 1)
        btn_all = QPushButton("모두 이 글꼴로")
        btn_all.clicked.connect(self._set_all_fonts)
        row.addWidget(btn_all)
        outer.addLayout(row)

        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._style_group())
        lay.addWidget(self._unify_group())
        lay.addWidget(self._cleanup_group())
        lay.addStretch()
        scroll = QScrollArea()
        scroll.setWidget(inner)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(scroll, 1)

        # ── 저장 버튼 (스크롤 밖, 항상 아래에 보이게) ──
        btns = QHBoxLayout()
        btns.addStretch()
        save = QPushButton("저장")
        save.setObjectName("primary")
        save.setDefault(True)
        save.clicked.connect(self._save)
        cancel = QPushButton("취소")
        cancel.clicked.connect(self.reject)
        btns.addWidget(save)
        btns.addWidget(cancel)
        outer.addLayout(btns)
        # 작은 노트북 화면에서도 저장 버튼이 보이게 화면 높이에 맞춤
        scr = QApplication.primaryScreen()
        h = min(660, scr.availableGeometry().height() - 80) if scr else 660
        self.resize(600, max(h, 420))

    # ── 화면 만들기 ──
    def _style_group(self):
        g = QGroupBox("학교 기본 서식 ([서식] 탭의 큰 제목·소제목·본문 버튼)")
        grid = QGridLayout(g)
        for c, text in enumerate(("", "글꼴", "크기", "굵게", "줄 간격")):
            grid.addWidget(QLabel(text), 0, c)
        self.style_rows = []
        for r, s in enumerate(self.styles, start=1):
            font = _font_box(s.font)
            size = _pt_box(s.size_pt)
            bold = QCheckBox()
            bold.setChecked(bool(s.bold))
            spacing = _int_box(s.line_spacing or 160, 50, 500, " %")
            for c, w in enumerate((QLabel(s.name), font, size, bold, spacing)):
                grid.addWidget(w, r, c)
            self.font_boxes.append(font)
            self.style_rows.append((font, size, bold, spacing))
        return g

    def _unify_group(self):
        u = self.unify
        g = QGroupBox("문서 서식 통일 (여러 사람 글을 모은 문서 · 표 안까지)")
        form = QFormLayout(g)
        self.u_font = _font_box(u.font)
        self.font_boxes.append(self.u_font)
        self.u_ratio = _int_box(u.ratio, 50, 200, " %")
        self.u_spacing = _int_box(u.spacing, -50, 50, " %")
        self.u_body = _pt_box(u.body_pt)
        self.u_sub = _pt_box(u.sub_pt)
        self.u_table = _pt_box(u.table_pt)
        self.u_title = _pt_box(u.title_pt)
        self.u_line = _int_box(u.line_spacing, 50, 500, " %")
        self.u_black = QCheckBox("글자색을 검정으로")
        self.u_black.setChecked(u.black_text)
        self.u_bg = QCheckBox("형광펜·배경색 없애기")
        self.u_bg.setChecked(u.no_background)
        for label, w in (("글꼴", self.u_font), ("장평", self.u_ratio), ("자간", self.u_spacing),
                         ("본문 크기", self.u_body), ("소제목 크기 (문단 전체가 굵은 글)", self.u_sub),
                         ("표 안 크기", self.u_table), ("이 크기 이상은 제목 (크기 그대로)", self.u_title),
                         ("본문 줄 간격", self.u_line), ("", self.u_black), ("", self.u_bg)):
            form.addRow(label, w)
        return g

    def _cleanup_group(self):
        c = self.cleanup
        g = QGroupBox("붙여넣은 글 정리 (워드·웹에서 가져온 글)")
        form = QFormLayout(g)
        self.c_prev = _pt_box(c.prev_pt, 0, 200)
        self.c_next = _pt_box(c.next_pt, 0, 200)
        self.c_line = _int_box(c.line_spacing, 50, 500, " %")
        self.c_indent = QCheckBox("들여쓰기 없애기")
        self.c_indent.setChecked(c.no_indent)
        self.c_blank = QCheckBox("빈 줄 없애기")
        self.c_blank.setChecked(c.drop_blank)
        self.c_black = QCheckBox("글자색을 검정으로")
        self.c_black.setChecked(c.black_text)
        self.c_bg = QCheckBox("형광펜·배경색 없애기")
        self.c_bg.setChecked(c.no_background)
        for label, w in (("문단 위 간격", self.c_prev), ("문단 아래 간격", self.c_next), ("줄 간격", self.c_line),
                         ("", self.c_indent), ("", self.c_blank), ("", self.c_black), ("", self.c_bg)):
            form.addRow(label, w)
        return g

    # ── 동작 ──
    def _set_all_fonts(self):
        name = self.all_font.currentText().strip()
        if not name:
            return
        for box in self.font_boxes:
            box.setCurrentFont(QFont(name))
            box.setEditText(name)

    def collect(self):
        """화면 값 → self.styles / cleanup / unify. 글꼴 이름이 비어 있으면 ValueError."""
        for s, (font, size, bold, spacing) in zip(self.styles, self.style_rows):
            name = font.currentText().strip()
            if not name:
                raise ValueError(f"'{s.name}' 글꼴 이름이 비어 있어요")
            s.font, s.size_pt, s.bold, s.line_spacing = name, size.value(), bold.isChecked(), spacing.value()
        u = self.unify
        u.font = self.u_font.currentText().strip()
        if not u.font:
            raise ValueError("'문서 서식 통일' 글꼴 이름이 비어 있어요")
        u.ratio, u.spacing, u.line_spacing = self.u_ratio.value(), self.u_spacing.value(), self.u_line.value()
        u.body_pt, u.sub_pt, u.table_pt, u.title_pt = (self.u_body.value(), self.u_sub.value(),
                                                       self.u_table.value(), self.u_title.value())
        u.black_text, u.no_background = self.u_black.isChecked(), self.u_bg.isChecked()
        c = self.cleanup
        c.prev_pt, c.next_pt, c.line_spacing = self.c_prev.value(), self.c_next.value(), self.c_line.value()
        c.no_indent, c.drop_blank = self.c_indent.isChecked(), self.c_blank.isChecked()
        c.black_text, c.no_background = self.c_black.isChecked(), self.c_bg.isChecked()

    def _save(self):
        try:
            self.collect()
            kwargs = {"path": self.path} if self.path else {}
            save_settings(self.styles, self.cleanup, self.unify, **kwargs)
        except ValueError as e:
            QMessageBox.warning(self, "저장 못 함", str(e))
            return
        except OSError as e:
            log.exception("서식 설정 저장 실패")
            QMessageBox.warning(self, "저장 못 함",
                                f"설정 파일에 쓰지 못했어요.\n({e})\n잠시 뒤에 다시 저장해 보세요.")
            return
        self.accept()
