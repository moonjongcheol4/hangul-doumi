"""로그 설정. 로그 파일은 %APPDATA%\\한글도우미\\logs\\ 에 날짜별로 쌓인다."""
import logging
import os
from datetime import date

LOG_DIR = os.path.join(os.environ.get("APPDATA", "."), "한글도우미", "logs")


def get_logger(name: str = "hwp_helper") -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:  # 이미 설정됨
        return logger
    os.makedirs(LOG_DIR, exist_ok=True)
    path = os.path.join(LOG_DIR, f"{date.today():%Y-%m-%d}.log")
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    return logger
