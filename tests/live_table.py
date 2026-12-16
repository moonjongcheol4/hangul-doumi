"""한글을 실제로 켜서 표 테두리가 제대로 바뀌는지 확인한다 (한글이 깔린 PC에서만).

실행:  python tests/live_table.py
새 한글 창을 따로 열어 빈 문서에 표를 만들었다가 저장하지 않고 닫는다. 열려 있던 문서는 건드리지 않는다.
결과는 화면과 표_시험결과.txt 에 나온다. 1.0.1 방식과 고친 방식을 똑같은 순서로 돌려, 나와야 할 모양과 비교한다.
"""
import os
import re
import sys
import traceback
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import win32com.client  # noqa: E402

from app.actions.table import LINE_WIDTHS_MM, border_change  # noqa: E402
from app.hwp_link import HwpLink  # noqa: E402

OUT = os.path.join(ROOT, "표_시험결과.txt")
lines = []
SOLID, DOT, DOUBLE, NONE = 1, 3, 8, 0


def say(text=""):
    print(text)
    lines.append(str(text))


class OldLink(HwpLink):
    """1.0.1의 테두리 코드 그대로"""

    def table_border(self, outer=None, inner=None, line=None, edges=None):
        chosen = [e for e in (edges or []) if e in self.EDGES]

        def run():
            act = self.hwp.CreateAction("CellBorderFill")
            pset = act.CreateSet()
            act.GetDefault(pset)
            todo = [(self.EDGES[n][0], self.EDGES[n][1], outer if self.EDGES[n][2] == "outer" else inner)
                    for n in (chosen or list(self.EDGES))]
            for type_key, width_key, width in todo:
                if not pset.ItemExist(type_key):
                    continue
                if line is not None:
                    pset.SetItem(type_key, line)
                if width is not None:
                    pset.SetItem(width_key, width)
                    if line is None and pset.Item(type_key) == 0:
                        pset.SetItem(type_key, 1)
            return bool(act.Execute(pset))
        return self._table_do("테두리", run, "cell" if chosen else "table")


def new_table(h):
    h.Run("Cancel")
    h.Clear(1)          # 저장하지 않고 빈 문서로 (표 안에 표가 또 생기지 않게)
    if h.ParentCtrl is not None:
        raise RuntimeError("빈 문서가 되지 않음")
    act = h.CreateAction("TableCreate")
    p = act.CreateSet()
    act.GetDefault(p)
    p.SetItem("Rows", 3)
    p.SetItem("Cols", 3)
    act.Execute(p)
    if not (h.ParentCtrl and h.ParentCtrl.CtrlID == "tbl"):
        raise RuntimeError("표를 만들지 못함")


def go(h, row, col, rows=1, cols=1):
    """(row, col) 칸부터 rows×cols 칸을 선택한다. 1×1이면 커서만 둔다."""
    h.Run("Cancel")
    h.Run("TableColBegin")
    h.Run("TableColPageUp")
    for _ in range(row):
        h.Run("TableLowerCell")
    for _ in range(col):
        h.Run("TableRightCell")
    if rows * cols > 1:
        h.Run("TableCellBlock")
        h.Run("TableCellBlockExtend")
        for _ in range(rows - 1):
            h.Run("TableLowerCell")
        for _ in range(cols - 1):
            h.Run("TableRightCell")


def read(h):
    """{(줄, 칸): {쪽: "종류 굵기"}}"""
    root = ET.fromstring(re.sub(r"^\s*<\?xml[^>]*\?>", "", h.GetTextFile("HWPML2X", "")))
    if len(list(root.iter("TABLE"))) != 1:
        raise RuntimeError(f"표가 {len(list(root.iter('TABLE')))}개 있음")
    fills = {}
    for b in root.iter("BORDERFILL"):
        fills[b.get("Id")] = {k: f"{e.get('Type', '?')} {e.get('Width', '?')}" for k, e in
                              ((k, b.find(t)) for k, t in (("왼", "LEFTBORDER"), ("오", "RIGHTBORDER"),
                                                           ("위", "TOPBORDER"), ("아래", "BOTTOMBORDER"))) if e is not None}
    return {(int(c.get("RowAddr")), int(c.get("ColAddr"))): fills.get(c.get("BorderFill"), {}) for c in root.iter("CELL")}


def show(cells):
    for (r, c), e in sorted(cells.items()):
        say(f"      {r + 1}줄 {c + 1}칸  " + "  ".join(f"{k}:{v}" for k, v in e.items()))


def keys(h, title):
    """한글이 알려 주는 지금 값 (섞인 선택일 때 항목이 비는지 보려고)"""
    act = h.CreateAction("CellBorderFill")
    p = act.CreateSet()
    act.GetDefault(p)
    say(f"    [{title}] 선택 상태 {h.SelectionMode}: " + ", ".join(
        f"{k}={p.Item(k) if p.ItemExist(k) else '비어 있음'}"
        for t, w, _ in HwpLink.EDGES.values() for k in (t, w)))


class OnlyChanged(HwpLink):
    """고친 방식과 같지만, 바꾸지 않는 선은 한글에 아예 보내지 않는다 (섞인 값 65535가 문제를 일으키는지 비교용)"""

    def table_border(self, **kw):
        real = self.hwp

        class Set:
            def __init__(self, p):
                self.p, self.done = p, set()

            def __getattr__(self, k):
                return getattr(self.p, k)

            def SetItem(self, k, v):
                self.done.add(k)
                self.p.SetItem(k, v)

        class Act:
            def __init__(self, a):
                self.a = a

            def CreateSet(self):
                return Set(self.a.CreateSet())

            def GetDefault(self, p):
                return self.a.GetDefault(p.p)

            def Execute(self, p):
                for t, w, _ in HwpLink.EDGES.values():
                    for k in (t, w):
                        if k not in p.done and p.p.ItemExist(k):
                            p.p.RemoveItem(k)
                return self.a.Execute(p.p)

        class Hwp:
            def __getattr__(self, k):
                return getattr(real, k)

            def CreateAction(self, n):
                return Act(real.CreateAction(n))
        self.hwp = Hwp()
        try:
            return super().table_border(**kw)
        finally:
            self.hwp = real


class Model:
    """종이에 그린 3×3 표. 선 하나는 이웃한 두 칸이 같이 쓴다. 명령대로 했을 때 나와야 할 모양을 계산한다."""

    def __init__(self):
        self.h = {(r, c): (SOLID, 1) for r in range(4) for c in range(3)}
        self.v = {(r, c): (SOLID, 1) for r in range(3) for c in range(4)}

    def do(self, sel, outer=None, inner=None, line=None, edges=None):
        r0, c0, rs, cs = sel
        if rs * cs == 1 and not edges:
            r0, c0, rs, cs = 0, 0, 3, 3
        R, C = range(r0, r0 + rs), range(c0, c0 + cs)
        parts = {"위": (self.h, [(r0, c) for c in C]), "아래": (self.h, [(r0 + rs, c) for c in C]),
                 "왼쪽": (self.v, [(r, c0) for r in R]), "오른쪽": (self.v, [(r, c0 + cs) for r in R]),
                 "안쪽가로": (self.h, [(r, c) for r in R[1:] for c in C]),
                 "안쪽세로": (self.v, [(r, c) for r in R for c in C[1:]])}
        for name in edges or parts:
            where, spots = parts[name]
            if not spots:
                continue
            kinds, widths = {where[s][0] for s in spots}, {where[s][1] for s in spots}
            k, w = border_change(kinds.pop() if len(kinds) == 1 else None, widths.pop() if len(widths) == 1 else None,
                                 line, inner if name.startswith("안쪽") else outer)
            for s in spots:
                where[s] = (where[s][0] if k is None else k, where[s][1] if w is None else w)

    def cells(self):
        return {(r, c): {"왼": self.v[r, c], "오": self.v[r, c + 1], "위": self.h[r, c], "아래": self.h[r + 1, c]}
                for r in range(3) for c in range(3)}


NAMES = {"None": NONE, "Solid": SOLID, "Dot": DOT, "DoubleSlim": DOUBLE}


def parse(v):
    kind, width = v.split()
    return NAMES.get(kind, kind), LINE_WIDTHS_MM.index(float(width.replace("mm", "")))


def wrong(cells, want):
    bad = []
    for at, sides in want.items():
        for side, w in sides.items():
            got = parse(cells[at][side])
            if got != w and not (got[0] == w[0] == NONE):
                bad.append(f"{at[0] + 1}줄{at[1] + 1}칸 {side}: {cells[at][side]} (맞는 값 {w[0]}번 선 {LINE_WIDTHS_MM[w[1]]}mm)")
    return bad


# (이름, [(선택: 줄, 칸, 줄 수, 칸 수 / 테두리 명령)])
ALL = (0, 0, 1, 1)
SIDES = ["위", "아래", "왼쪽", "오른쪽"]
CASES = [
    ("표 전체 이중선", [(ALL, dict(line=DOUBLE))]),
    ("이중선 → 실선", [(ALL, dict(line=DOUBLE)), (ALL, dict(line=SOLID))]),
    ("이중선 → 0.4 굵기", [(ALL, dict(line=DOUBLE)), (ALL, dict(outer=6, inner=6))]),
    ("이중선 → 바깥 굵게", [(ALL, dict(line=DOUBLE)), (ALL, dict(outer=6, inner=1))]),
    ("가운데 칸만 이중선", [((1, 1, 1, 1), dict(line=DOUBLE, edges=SIDES))]),
    ("가운데 칸만 이중선 → 표 전체 실선", [((1, 1, 1, 1), dict(line=DOUBLE, edges=SIDES)), (ALL, dict(line=SOLID))]),
    ("가운데 칸만 이중선 → 0.4 굵기", [((1, 1, 1, 1), dict(line=DOUBLE, edges=SIDES)), (ALL, dict(outer=6, inner=6))]),
    ("첫 줄 아래만 이중선", [((0, 0, 1, 3), dict(line=DOUBLE, edges=["아래"]))]),
    ("첫 줄 아래만 이중선 → 표 전체 이중선", [((0, 0, 1, 3), dict(line=DOUBLE, edges=["아래"])), (ALL, dict(line=DOUBLE))]),
    ("바깥 굵게 → 첫 줄 아래 이중선", [(ALL, dict(outer=6, inner=1)), ((0, 0, 1, 3), dict(line=DOUBLE, edges=["아래"]))]),
    ("가운데 이중선이 있는 표에서 위 선만 0.5", [((1, 1, 1, 1), dict(line=DOUBLE, edges=SIDES)),
                                     ((0, 0, 3, 3), dict(outer=7, inner=7, edges=["위"]))]),
    ("위 2줄×2칸 이중선", [((0, 0, 2, 2), dict(line=DOUBLE))]),
    ("위 2줄×2칸 이중선 → 안쪽만 점선", [((0, 0, 2, 2), dict(line=DOUBLE)),
                                  ((0, 0, 2, 2), dict(line=DOT, edges=["안쪽가로", "안쪽세로"]))]),
    ("가운데 줄 선 없애기 → 0.12 굵기", [((1, 0, 1, 3), dict(line=NONE)), (ALL, dict(outer=1, inner=1))]),
]


def run(h, link, name):
    link.hwp = h
    link.commit_composition = lambda: None
    ok_count = 0
    for title, steps in CASES:
        say(f"  ▶ {title}")
        try:
            new_table(h)
            model = Model()
            for sel, kw in steps:
                model.do(sel, **kw)
                go(h, *sel)
                say(f"    {kw} → {link.table_border(**kw)}")
            cells = read(h)
            bad = wrong(cells, model.cells())
            ok_count += not bad
            say("    정상" if not bad else f"    이상: 틀린 곳 {len(bad)}")
            for x in bad[:12]:
                say("      " + x)
        except Exception:  # noqa: BLE001
            say("    오류: " + traceback.format_exc().strip().splitlines()[-1])
    say(f"  === {name}: {len(CASES)}개 중 {ok_count}개 정상 ===")


def main():
    h = win32com.client.DispatchEx("HWPFrame.HwpObject")
    try:
        h.XHwpWindows.Item(0).Visible = True
        say(f"한글 {h.Version}")
        new_table(h)
        say("기본 표")
        show(read(h))
        go(h, 0, 0, 2, 2)
        keys(h, "2×2 선택, 모두 실선")
        go(h, 1, 1)
        OldLink.table_border(_with(OldLink(), h), line=DOUBLE, edges=["아래"])
        for pick, t in (((0, 0, 3, 3), "3×3 선택, 가운데 칸 아래만 이중선"), ((1, 0, 1, 2), "한 줄 2칸 선택"), ((1, 1), "칸 하나")):
            go(h, *pick)
            keys(h, t)
        say("\n[1.0.1 방식]")
        run(h, OldLink(), "1.0.1 방식")
        say("\n[고친 방식]")
        run(h, HwpLink(), "고친 방식")
        say("\n[고친 방식 + 안 바꾸는 선은 보내지 않기]")
        run(h, OnlyChanged(), "안 바꾸는 선은 보내지 않기")
    finally:
        with open(OUT, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        try:
            h.Clear(1)      # 저장하지 않고 비움
            h.Quit()
        except Exception:  # noqa: BLE001
            pass
    print("\n끝났어요. 결과:", OUT)


def _with(link, h):
    link.hwp = h
    link.commit_composition = lambda: None
    return link


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        with open(OUT, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n" + traceback.format_exc())
