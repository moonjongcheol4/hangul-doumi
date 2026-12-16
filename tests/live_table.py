"""한글을 실제로 켜서 표 테두리가 제대로 바뀌는지 확인한다 (한글이 깔린 PC에서만).

실행:  python tests/live_table.py
새 한글 창을 따로 열어 빈 문서에 표를 만들었다가 저장하지 않고 닫는다. 열려 있던 문서는 건드리지 않는다.
결과는 화면과 표_시험결과.txt 에 나온다. 1.0.1 방식과 고친 방식을 똑같은 순서로 돌려 비교한다.
"""
import os
import re
import sys
import traceback
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import win32com.client  # noqa: E402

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
    h.Run("SelectAll")
    h.Run("Delete")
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
    fills = {}
    for b in root.iter("BORDERFILL"):
        fills[b.get("Id")] = {k: f"{e.get('Type', '?')} {e.get('Width', '?')}" for k, e in
                              ((k, b.find(t)) for k, t in (("왼", "LEFTBORDER"), ("오", "RIGHTBORDER"),
                                                           ("위", "TOPBORDER"), ("아래", "BOTTOMBORDER"))) if e is not None}
    return {(int(c.get("RowAddr")), int(c.get("ColAddr"))): fills.get(c.get("BorderFill"), {}) for c in root.iter("CELL")}


def show(cells):
    for (r, c), e in sorted(cells.items()):
        say(f"      {r + 1}줄 {c + 1}칸  " + "  ".join(f"{k}:{v}" for k, v in e.items()))


def clashes(cells):
    """이웃한 두 칸이 같이 쓰는 선인데 서로 다르게 적힌 곳"""
    bad = []
    for (r, c), e in cells.items():
        for near, mine, its in (((r, c + 1), "오", "왼"), ((r + 1, c), "아래", "위")):
            if near in cells and e.get(mine) != cells[near].get(its):
                bad.append(f"{r + 1}줄{c + 1}칸 {mine}({e.get(mine)}) ≠ {near[0] + 1}줄{near[1] + 1}칸 {its}({cells[near].get(its)})")
    return bad


def keys(h, title):
    """한글이 알려 주는 지금 값 (섞인 선택일 때 항목이 비는지 보려고)"""
    act = h.CreateAction("CellBorderFill")
    p = act.CreateSet()
    act.GetDefault(p)
    say(f"    [{title}] 선택 상태 {h.SelectionMode}: " + ", ".join(
        f"{k}={p.Item(k) if p.ItemExist(k) else '비어 있음'}"
        for t, w, _ in HwpLink.EDGES.values() for k in (t, w)))


# (이름, [(선택, 테두리 명령)], 마지막에 표 전체가 이 모양이어야 함)
ALL = (0, 0, 1, 1)
CASES = [
    ("표 전체 이중선", [(ALL, dict(line=DOUBLE))], "이중선"),
    ("이중선 → 실선", [(ALL, dict(line=DOUBLE)), (ALL, dict(line=SOLID))], "실선"),
    ("이중선 → 0.4 굵기", [(ALL, dict(line=DOUBLE)), (ALL, dict(outer=6, inner=6))], "실선"),
    ("이중선 → 바깥 굵게", [(ALL, dict(line=DOUBLE)), (ALL, dict(outer=6, inner=1))], "실선"),
    ("가운데 칸만 이중선 → 표 전체 실선", [((1, 1, 1, 1), dict(line=DOUBLE, edges=["위", "아래", "왼쪽", "오른쪽"])),
                                  (ALL, dict(line=SOLID))], "실선"),
    ("첫 줄 아래만 이중선 → 표 전체 이중선", [((0, 0, 1, 3), dict(line=DOUBLE, edges=["아래"])), (ALL, dict(line=DOUBLE))], "이중선"),
    ("바깥 굵게 → 첫 줄 아래 이중선", [(ALL, dict(outer=6, inner=1)), ((0, 0, 1, 3), dict(line=DOUBLE, edges=["아래"]))], ""),
    ("위 2줄×2칸 이중선", [((0, 0, 2, 2), dict(line=DOUBLE))], ""),
    ("위 2줄×2칸 이중선 → 안쪽만 점선", [((0, 0, 2, 2), dict(line=DOUBLE)),
                                  ((0, 0, 2, 2), dict(line=DOT, edges=["안쪽가로", "안쪽세로"]))], ""),
]
WANT = {"이중선": "Double", "실선": "Solid"}


def run(h, link, name):
    link.hwp = h
    link.commit_composition = lambda: None
    ok_count = 0
    for title, steps, want in CASES:
        say(f"  ▶ {title}")
        try:
            new_table(h)
            for sel, kw in steps:
                go(h, *sel)
                say(f"    {kw} → {link.table_border(**kw)}")
            cells = read(h)
            kinds = {v.split()[0] for e in cells.values() for v in e.values()}
            bad = clashes(cells)
            good = not bad and (not want or (len(kinds) == 1 and all(k.startswith(WANT[want]) for k in kinds)))
            ok_count += good
            say(f"    {'정상' if good else '이상'}  선 종류: {sorted(kinds)}" + (f"  어긋난 곳 {len(bad)}: " + " / ".join(bad[:6]) if bad else ""))
            show(cells)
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
