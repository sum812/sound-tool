"""SoundTool - Tải audio (MP3) từ các video của một kênh YouTube.

Điểm khởi động ứng dụng GUI (PySide6).
"""
import sys

from PySide6.QtWidgets import QApplication

from ui import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("SoundTool")
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
