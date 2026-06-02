"""Giao diện PySide6 cho SoundTool."""
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from downloader import DownloadWorker, ListWorker

SORT_OPTIONS = [
    ("Mới nhất", "newest"),
    ("Phổ biến (nhiều view)", "popular"),
    ("Cũ nhất", "oldest"),
]
# Cookie trình duyệt: vượt qua chặn bot "Sign in to confirm you're not a bot".
# Chọn trình duyệt mà bạn ĐÃ đăng nhập YouTube.
COOKIE_OPTIONS = [
    ("Chrome", "chrome"),
    ("Firefox", "firefox"),
    ("Edge", "edge"),
    ("Brave", "brave"),
    ("Chromium", "chromium"),
    ("Không dùng cookie", ""),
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
    ("1 bài", 1),
    ("2 bài", 2),
    ("3 bài", 3),
    ("4 bài", 4),
    ("5 bài", 5),
]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SoundTool - Tải audio từ kênh YouTube")
        self.resize(720, 620)
        self.worker = None
        self.list_worker = None
        self.sort_mode = SORT_OPTIONS[0][1]
        self.out_dir = os.path.join(os.getcwd(), "downloads")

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

        # --- Sắp xếp + nút lấy danh sách ---
        opts = QHBoxLayout()
        opts.addWidget(QLabel("Sắp xếp:"))
        self.sort_combo = QComboBox()
        for label, _ in SORT_OPTIONS:
            self.sort_combo.addItem(label)
        opts.addWidget(self.sort_combo)
        opts.addSpacing(12)
        opts.addWidget(QLabel("Cookie trình duyệt:"))
        self.cookie_combo = QComboBox()
        for label, _ in COOKIE_OPTIONS:
            self.cookie_combo.addItem(label)
        self.cookie_combo.setToolTip(
            "Chọn trình duyệt mà bạn ĐÃ đăng nhập YouTube để vượt qua chặn bot.")
        opts.addWidget(self.cookie_combo)
        opts.addSpacing(12)
        self.fetch_btn = QPushButton("🔎  Lấy danh sách video")
        self.fetch_btn.clicked.connect(self.fetch_list)
        opts.addWidget(self.fetch_btn)
        opts.addStretch(1)
        root.addLayout(opts)

        # --- Danh sách video (checkbox) để tự chọn video tải ---
        sel_row = QHBoxLayout()
        self.select_label = QLabel("Chọn video để tải:")
        sel_row.addWidget(self.select_label)
        sel_row.addStretch(1)
        self.check_all_btn = QPushButton("Chọn tất cả")
        self.check_all_btn.clicked.connect(lambda: self._set_all_checks(True))
        self.uncheck_all_btn = QPushButton("Bỏ chọn")
        self.uncheck_all_btn.clicked.connect(lambda: self._set_all_checks(False))
        for b in (self.check_all_btn, self.uncheck_all_btn):
            b.setEnabled(False)
            sel_row.addWidget(b)
        root.addLayout(sel_row)

        self.video_list = QListWidget()
        self.video_list.setSelectionMode(QAbstractItemView.NoSelection)
        # Vùng cố định, danh sách dài sẽ tự cuộn bên trong (không kéo dài cửa sổ).
        self.video_list.setMinimumHeight(150)
        self.video_list.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.video_list.itemChanged.connect(self._update_selected_count)
        root.addWidget(self.video_list, 3)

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
        self.download_btn = QPushButton("⬇  Tải video đã chọn")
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

    def set_progress(self, current, total):
        self.progress.setMaximum(max(total, 1))
        self.progress.setValue(current)

    # ------------------------------------------------------------------ #
    def fetch_list(self):
        """Bước 1: lấy TOÀN BỘ video của kênh (đã sắp xếp) để hiển thị cho user chọn."""
        url = self.url_input.text().strip()
        if not url:
            self.append_log("⚠ Vui lòng nhập URL kênh YouTube.")
            return
        sort_mode = SORT_OPTIONS[self.sort_combo.currentIndex()][1]
        cookies = COOKIE_OPTIONS[self.cookie_combo.currentIndex()][1]

        self.log_view.clear()
        self.video_list.clear()
        self._set_listing(True)
        self.append_log("Đang lấy danh sách video...")

        self.list_worker = ListWorker(url, sort_mode, cookies_browser=cookies)
        self.list_worker.log.connect(self.append_log)
        self.list_worker.listed.connect(self.populate_list)
        self.list_worker.failed.connect(self.on_list_failed)
        self.list_worker.start()

    def populate_list(self, entries):
        """Đổ danh sách video vào QListWidget, mỗi dòng có checkbox (mặc định chọn)."""
        self.sort_mode = SORT_OPTIONS[self.sort_combo.currentIndex()][1]
        self.video_list.blockSignals(True)
        self.video_list.clear()
        for i, e in enumerate(entries, 1):
            title = e.get("title") or e.get("id") or "video"
            views = e.get("view_count")
            label = f"{i:>3}. {title}"
            if self.sort_mode == "popular" and views:
                label += f"   ({views:,} view)"
            item = QListWidgetItem(label)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            item.setData(Qt.UserRole, e)
            self.video_list.addItem(item)
        self.video_list.blockSignals(False)
        self._set_listing(False)
        self.check_all_btn.setEnabled(True)
        self.uncheck_all_btn.setEnabled(True)
        self.append_log(f"✓ Đã liệt kê {len(entries)} video. Bỏ tích những video không muốn tải.")
        self._update_selected_count()

    def on_list_failed(self, message):
        self.append_log("❌ " + message)
        self._set_listing(False)

    def _set_all_checks(self, checked):
        state = Qt.Checked if checked else Qt.Unchecked
        self.video_list.blockSignals(True)
        for i in range(self.video_list.count()):
            self.video_list.item(i).setCheckState(state)
        self.video_list.blockSignals(False)
        self._update_selected_count()

    def _checked_entries(self):
        out = []
        for i in range(self.video_list.count()):
            item = self.video_list.item(i)
            if item.checkState() == Qt.Checked:
                out.append(item.data(Qt.UserRole))
        return out

    def _update_selected_count(self, *args):
        n = len(self._checked_entries())
        total = self.video_list.count()
        if total:
            self.select_label.setText(f"Chọn video để tải:  {n}/{total} đã chọn")
        else:
            self.select_label.setText("Chọn video để tải:")

    def start_download(self):
        entries = self._checked_entries()
        if not entries:
            self.append_log("⚠ Hãy bấm “Lấy danh sách video” rồi tích chọn video cần tải.")
            return

        self.progress.setValue(0)
        self._set_running(True)

        make_video = self.video_check.isChecked()
        bg_style = BG_OPTIONS[self.bg_combo.currentIndex()][1]
        text_color = COLOR_OPTIONS[self.color_combo.currentIndex()][1]
        effects = [k for k, _ in EFFECT_OPTIONS if self.fx_checks[k].isChecked()]
        n_songs = SONG_OPTIONS[self.song_combo.currentIndex()][1]

        self.worker = DownloadWorker(
            entries, self.out_dir,
            download_thumbnail=self.thumb_check.isChecked(),
            make_video=make_video,
            bg_style=bg_style,
            text_color=text_color,
            keep_tracklist=self.tracklist_check.isChecked(),
            effects=effects,
            music_dir=self.music_dir,
            n_songs=n_songs,
            cookies_browser=COOKIE_OPTIONS[self.cookie_combo.currentIndex()][1],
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
        self._set_running(False)

    def _set_listing(self, listing):
        """Khoá UI khi đang lấy danh sách (bước 1)."""
        for w in (self.fetch_btn, self.url_input, self.sort_combo,
                  self.cookie_combo, self.download_btn, self.check_all_btn,
                  self.uncheck_all_btn):
            w.setEnabled(not listing)
        self.fetch_btn.setText("⏳ Đang lấy..." if listing else "🔎  Lấy danh sách video")

    def _set_running(self, running):
        self.download_btn.setEnabled(not running)
        self.cancel_btn.setEnabled(running)
        self.url_input.setEnabled(not running)
        self.sort_combo.setEnabled(not running)
        self.cookie_combo.setEnabled(not running)
        self.fetch_btn.setEnabled(not running)
        self.video_list.setEnabled(not running)
        self.check_all_btn.setEnabled(not running)
        self.uncheck_all_btn.setEnabled(not running)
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
