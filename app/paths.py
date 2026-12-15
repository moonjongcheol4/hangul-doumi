"""프로그램 폴더 위치 (data·templates 폴더가 있는 곳).

- 개발할 때(python main.py): 이 프로젝트 폴더
- .exe 로 만들었을 때(PyInstaller): 한글도우미.exe 가 있는 폴더
  → data·templates 를 .exe 옆에 두어 메모장이나 [설정] 창으로 고칠 수 있게 한다.
"""
import os
import sys

if getattr(sys, "frozen", False):
    ROOT = os.path.dirname(os.path.abspath(sys.executable))
else:
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
