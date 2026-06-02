"""Giao diện PySide6 cho SoundTool."""
import datetime
import os

from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from downloader import DownloadWorker

SORT_OPTIONS = [
    ("Mới nhất", "newest"),
    ("Phổ biến (nhiều view)", "popular"),
    ("Cũ nhất", "oldest"),
]
COUNT_OPTIONS = [
    ("5 video", 5),
    ("10 video", 10),
    ("20 video", 20),
    ("Toàn bộ", 0),
]
BG_OPTIONS = [
    ("Tự động (đổi theo video)", "grad_auto"),
    ("Gradient: Cam → Hồng", "grad_orange_pink"),
    ("Gradient: Xanh dương → Tím", "grad_blue_purple"),
    ("Gradient: Xanh ngọc", "grad_teal"),
    ("Gradient: Đỏ → Đen (drama)", "grad_red_black"),
    ("Gradient: Vàng → Cam", "grad_gold"),
    ("Gradient: Xanh lá", "grad_green"),
    ("Nền mờ từ ảnh gốc", "blur"),
]
COLOR_OPTIONS = [
    ("Vàng", "#FFD400"),
    ("Trắng", "#FFFFFF"),
    ("Đỏ", "#FF2D2D"),
    ("Cam", "#FF7A00"),
    ("Xanh lá nõn", "#00E676"),
    ("Xanh dương", "#29B6FF"),
    ("Hồng", "#FF4FA3"),
    ("Đen", "#111111"),
]
EFFECT_OPTIONS = [
    ("snow", "Tuyết"),
    ("sakura", "Hoa anh đào"),
    ("leaves", "Lá rơi"),
    ("bokeh", "Đốm sáng"),
]
SONG_OPTIONS = [
    ("Không chèn", 0),
    ("2 bài", 2),
    ("3 bài", 3),
    ("4 bài", 4),
    ("5 bài", 5),
]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SoundTool - Tải audio từ kênh YouTube")
        self.resize(720, 560)
        self.worker = None
        self.out_dir = os.path.join(os.getcwd(), "downloads")
        self._logfile = None
        self._logpath = None

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)

        # --- URL kênh ---
        root.addWidget(QLabel("URL kênh YouTube:"))
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("https://www.youtube.com/@channelABC")
        root.addWidget(self.url_input)

        # --- Tuỳ chọn sắp xếp + số lượng ---
        opts = QHBoxLayout()
        opts.addWidget(QLabel("Sắp xếp:"))
        self.sort_combo = QComboBox()
        for label, _ in SORT_OPTIONS:
            self.sort_combo.addItem(label)
        opts.addWidget(self.sort_combo)

        opts.addSpacing(16)
        opts.addWidget(QLabel("Số lượng:"))
        self.count_combo = QComboBox()
        for label, _ in COUNT_OPTIONS:
            self.count_combo.addItem(label)
        opts.addWidget(self.count_combo)
        opts.addStretch(1)
        root.addLayout(opts)

        # --- Tuỳ chọn thêm ---
        self.thumb_check = QCheckBox("Tải kèm thumbnail (ảnh bìa .jpg)")
        root.addWidget(self.thumb_check)

        self.video_check = QCheckBox(
            "Tạo video YouTube: làm mới thumbnail (tách nền + vẽ lại chữ) rồi ghép với MP3"
        )
        self.video_check.toggled.connect(self._on_video_toggled)
        root.addWidget(self.video_check)

        # --- Kiểu nền + màu chữ thumbnail ---
        style_row = QHBoxLayout()
        style_row.addWidget(QLabel("Kiểu nền:"))
        self.bg_combo = QComboBox()
        for label, _ in BG_OPTIONS:
            self.bg_combo.addItem(label)
        style_row.addWidget(self.bg_combo)
        style_row.addSpacing(16)
        style_row.addWidget(QLabel("Màu chữ:"))
        self.color_combo = QComboBox()
        for label, _ in COLOR_OPTIONS:
            self.color_combo.addItem(label)
        style_row.addWidget(self.color_combo)
        style_row.addStretch(1)
        root.addLayout(style_row)

        # --- Giữ tracklist + hiệu ứng ---
        self.tracklist_check = QCheckBox(
            "Giữ tracklist (timeline) & xếp lại 3 cột")
        root.addWidget(self.tracklist_check)

        fx_row = QHBoxLayout()
        fx_row.addWidget(QLabel("Hiệu ứng động (trong video):"))
        self.fx_checks = {}
        for key, label in EFFECT_OPTIONS:
            cb = QCheckBox(label)
            self.fx_checks[key] = cb
            fx_row.addWidget(cb)
        fx_row.addStretch(1)
        root.addLayout(fx_row)

        # --- Chèn nhạc của mình vào ~70-80% video ---
        music_row = QHBoxLayout()
        music_row.addWidget(QLabel("Thư mục nhạc:"))
        self.music_label = QLineEdit()
        self.music_label.setReadOnly(True)
        self.music_label.setPlaceholderText("(tuỳ chọn) thư mục chứa mp3 của bạn")
        music_row.addWidget(self.music_label, 1)
        self.music_btn = QPushButton("Chọn...")
        self.music_btn.clicked.connect(self.choose_music_dir)
        music_row.addWidget(self.music_btn)
        music_row.addWidget(QLabel("Số bài chèn:"))
        self.song_combo = QComboBox()
        for label, _ in SONG_OPTIONS:
            self.song_combo.addItem(label)
        music_row.addWidget(self.song_combo)
        root.addLayout(music_row)

        self.music_dir = ""
        self._on_video_toggled(False)

        # --- Thư mục lưu ---
        out_row = QHBoxLayout()
        out_row.addWidget(QLabel("Lưu vào:"))
        self.out_label = QLineEdit(self.out_dir)
        self.out_label.setReadOnly(True)
        out_row.addWidget(self.out_label, 1)
        self.browse_btn = QPushButton("Chọn...")
        self.browse_btn.clicked.connect(self.choose_dir)
        out_row.addWidget(self.browse_btn)
        root.addLayout(out_row)

        # --- Nút tải / hủy ---
        btn_row = QHBoxLayout()
        self.download_btn = QPushButton("⬇  Tải audio")
        self.download_btn.clicked.connect(self.start_download)
        self.download_btn.setMinimumHeight(38)
        btn_row.addWidget(self.download_btn, 2)
        self.cancel_btn = QPushButton("Hủy")
        self.cancel_btn.clicked.connect(self.cancel_download)
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setMinimumHeight(38)
        btn_row.addWidget(self.cancel_btn, 1)
        root.addLayout(btn_row)

        # --- Thanh tiến trình ---
        self.progress = QProgressBar()
        self.progress.setValue(0)
        self.progress.setFormat("%v / %m video")
        root.addWidget(self.progress)

        # --- Vùng log terminal ---
        root.addWidget(QLabel("Log:"))
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setFont(QFont("monospace", 10))
        self.log_view.setStyleSheet(
            "QPlainTextEdit { background:#111; color:#d6d6d6;"
            " border:1px solid #333; }"
        )
        root.addWidget(self.log_view, 1)

    # ------------------------------------------------------------------ #
    def _on_video_toggled(self, checked):
        for w in (self.bg_combo, self.color_combo, self.tracklist_check,
                  self.music_label, self.music_btn, self.song_combo):
            w.setEnabled(checked)
        for cb in self.fx_checks.values():
            cb.setEnabled(checked)

    def choose_music_dir(self):
        path = QFileDialog.getExistingDirectory(self, "Chọn thư mục nhạc")
        if path:
            self.music_dir = path
            self.music_label.setText(path)

    def choose_dir(self):
        path = QFileDialog.getExistingDirectory(self, "Chọn thư mục lưu", self.out_dir)
        if path:
            self.out_dir = path
            self.out_label.setText(path)

    def append_log(self, text):
        self.log_view.appendPlainText(text)
        self.log_view.verticalScrollBar().setValue(
            self.log_view.verticalScrollBar().maximum()
        )
        if self._logfile:
            try:
                self._logfile.write(text + "\n")
                self._logfile.flush()
            except Exception:  # noqa: BLE001
                pass

    def _open_logfile(self):
        """Mở file log mới trong <thư mục lưu>/logs/ cho lần chạy này."""
        try:
            logdir = os.path.join(self.out_dir, "logs")
            os.makedirs(logdir, exist_ok=True)
            stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            self._logpath = os.path.join(logdir, f"log_{stamp}.txt")
            self._logfile = open(self._logpath, "w", encoding="utf-8")
        except Exception:  # noqa: BLE001
            self._logfile, self._logpath = None, None

    def _close_logfile(self):
        if self._logfile:
            try:
                self._logfile.close()
            except Exception:  # noqa: BLE001
                pass
            self._logfile = None

    def set_progress(self, current, total):
        self.progress.setMaximum(max(total, 1))
        self.progress.setValue(current)

    # ------------------------------------------------------------------ #
    def start_download(self):
        url = self.url_input.text().strip()
        if not url:
            self.append_log("⚠ Vui lòng nhập URL kênh YouTube.")
            return

        sort_mode = SORT_OPTIONS[self.sort_combo.currentIndex()][1]
        count = COUNT_OPTIONS[self.count_combo.currentIndex()][1]

        self.log_view.clear()
        self.progress.setValue(0)
        self._set_running(True)
        self._open_logfile()

        make_video = self.video_check.isChecked()
        bg_style = BG_OPTIONS[self.bg_combo.currentIndex()][1]
        text_color = COLOR_OPTIONS[self.color_combo.currentIndex()][1]
        effects = [k for k, _ in EFFECT_OPTIONS if self.fx_checks[k].isChecked()]
        n_songs = SONG_OPTIONS[self.song_combo.currentIndex()][1]

        self.worker = DownloadWorker(
            url, sort_mode, count, self.out_dir,
            download_thumbnail=self.thumb_check.isChecked(),
            make_video=make_video,
            bg_style=bg_style,
            text_color=text_color,
            keep_tracklist=self.tracklist_check.isChecked(),
            effects=effects,
            music_dir=self.music_dir,
            n_songs=n_songs,
        )
        self.worker.log.connect(self.append_log)
        self.worker.progress.connect(self.set_progress)
        self.worker.finished_signal.connect(self.on_finished)
        self.worker.start()

    def cancel_download(self):
        if self.worker and self.worker.isRunning():
            self.append_log("\n⏹ Đang hủy...")
            self.worker.cancel()
            self.cancel_btn.setEnabled(False)

    def on_finished(self, success, message):
        self.append_log(("\n✅ " if success else "\n❌ ") + message)
        if self._logpath:
            self.append_log(f"📝 Log đã lưu: {self._logpath}")
        self._close_logfile()
        self._set_running(False)

    def _set_running(self, running):
        self.download_btn.setEnabled(not running)
        self.cancel_btn.setEnabled(running)
        self.url_input.setEnabled(not running)
        self.sort_combo.setEnabled(not running)
        self.count_combo.setEnabled(not running)
        self.browse_btn.setEnabled(not running)
        self.thumb_check.setEnabled(not running)
        self.video_check.setEnabled(not running)
        if running:
            for w in ([self.bg_combo, self.color_combo, self.tracklist_check,
                       self.music_label, self.music_btn, self.song_combo]
                      + list(self.fx_checks.values())):
                w.setEnabled(False)
        else:
            self._on_video_toggled(self.video_check.isChecked())
