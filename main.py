"""한글 서식(예전 이름: 한글 도우미) 실행 시작점.  실행: python main.py"""
import sys

from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from app import theme
from app.logger import get_logger
from app.panel import Panel

# 같은 컴퓨터 안에서만 쓰는 '연락 통로' 이름 (중복 실행 확인용)
INSTANCE_KEY = "HangulDoumi_SingleInstance"

# 패널은 'Tool' 창이라 Qt 가 창으로 세지 않는다. True 로 두면 설정 창·알림 창을 닫는 순간
# '마지막 창이 닫혔다'고 보고 프로그램 전체가 꺼진다 (2026-12-09 사용자 발견).
# 끝내기는 패널 ✕(closeEvent → quit)로만 한다.
QUIT_ON_LAST = False


def tell_existing_instance() -> bool:
    """이미 켜진 패널이 있으면 '앞으로 나와' 신호를 보내고 True."""
    sock = QLocalSocket()
    sock.connectToServer(INSTANCE_KEY)
    if sock.waitForConnected(500):
        sock.write(b"show")
        sock.waitForBytesWritten(500)
        sock.disconnectFromServer()
        return True
    return False


def main():
    log = get_logger()
    app = QApplication(sys.argv)

    if tell_existing_instance():
        log.info("이미 실행 중 → 기존 패널을 앞으로 부르고 종료")
        return 0

    server = QLocalServer()
    QLocalServer.removeServer(INSTANCE_KEY)  # 비정상 종료로 남은 통로 정리
    if not server.listen(INSTANCE_KEY):
        log.error("중복 실행 확인 통로를 열지 못함: %s", server.errorString())

    log.info("한글 서식 시작")
    app.setQuitOnLastWindowClosed(QUIT_ON_LAST)
    theme.apply(app)
    panel = Panel()
    panel.show()

    def on_new_connection():
        conn = server.nextPendingConnection()
        if conn:
            conn.waitForReadyRead(300)
            conn.readAll()
            conn.disconnectFromServer()
            panel.bring_forward()
    server.newConnection.connect(on_new_connection)

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
