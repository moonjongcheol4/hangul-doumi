"""0단계 환경 점검. 한글을 먼저 켜 둔 뒤 실행한다.

실행:  python check_env.py
"""
import importlib
import platform
import sys

from app.hwp_link import HwpLink
from app.logger import LOG_DIR


def ok(msg):  print(f"  [통과] {msg}")
def bad(msg): print(f"  [문제] {msg}")


print("1) 파이썬")
v = sys.version_info
(ok if v >= (3, 11) else bad)(f"Python {platform.python_version()} (3.11 이상 필요)")

print("2) 라이브러리")
all_libs = True
for mod, pip_name in [("win32com.client", "pywin32"), ("PySide6", "PySide6"), ("psutil", "psutil")]:
    try:
        importlib.import_module(mod)
        ok(pip_name)
    except ImportError:
        bad(f"{pip_name} 없음 → python -m pip install -r requirements.txt")
        all_libs = False

print("3) 한글 연결")
link = HwpLink()
connected, msg = link.connect()
(ok if connected else bad)(msg)

if connected:
    print("4) 진단")
    print("  ", link.diagnose()[1])
    print("5) 커서 위치에 '안녕' 입력")
    done, msg = link.insert_text("안녕")
    (ok if done else bad)(msg)
    if done:
        _, text = link.get_all_text()
        (ok if "안녕" in text else bad)(f"문서에서 '안녕' 확인: {'있음' if '안녕' in text else '없음'}")

print(f"\n로그 위치: {LOG_DIR}")
