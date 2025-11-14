import os
import sys
from typing import Optional
from PyQt5 import QtCore, QtGui, QtWidgets
from db import get_setting, set_setting


class SettingsPage(QtWidgets.QWidget):
    themeChanged = QtCore.pyqtSignal()
    def __init__(self, parent=None):
        super().__init__(parent)
        self._build_ui()
        # QProcess cho huấn luyện
        self._train_proc: Optional[QtCore.QProcess] = None
        self._train_progress: Optional[QtWidgets.QProgressDialog] = None

    def _build_ui(self):
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(16)

        card = QtWidgets.QFrame()
        card.setObjectName("Card")
        form = QtWidgets.QFormLayout(card)
        self.spin_cam = QtWidgets.QSpinBox()
        self.spin_cam.setRange(0, 10)
        self.spin_cam.setValue(int(get_setting("camera_index", "0") or 0))
        self.cb_mirror = QtWidgets.QCheckBox("Lật camera (mirror)")
        try:
            self.cb_mirror.setChecked((get_setting("camera_mirror", "0") or "0") == "1")
        except Exception:
            self.cb_mirror.setChecked(False)
        # Low-light flash toggle
        self.cb_flash = QtWidgets.QCheckBox("Bật flash màn hình khi ánh sáng yếu (Low-light flash)")
        try:
            self.cb_flash.setChecked((get_setting("low_light_flash", "1") or "1") == "1")
        except Exception:
            self.cb_flash.setChecked(True)
        # Ngưỡng LBPH (conf càng nhỏ càng tốt) và số khung liên tiếp
        self.spin_thr = QtWidgets.QSpinBox()
        self.spin_thr.setRange(30, 120)
        try:
            self.spin_thr.setValue(int(get_setting("lbph_threshold", "55") or 55))
        except Exception:
            self.spin_thr.setValue(55)
        self.spin_hits = QtWidgets.QSpinBox()
        self.spin_hits.setRange(1, 10)
        try:
            self.spin_hits.setValue(int(get_setting("min_consecutive_hits", "4") or 4))
        except Exception:
            self.spin_hits.setValue(4)
        # Giờ làm việc: vào làm, tan làm
        self.time_start = QtWidgets.QTimeEdit()
        self.time_end = QtWidgets.QTimeEdit()
        self.time_start.setDisplayFormat("HH:mm")
        self.time_end.setDisplayFormat("HH:mm")
        try:
            t_start = (get_setting("work_start", "08:00") or "08:00")
            hh, mm = map(int, t_start.split(":"))
            self.time_start.setTime(QtCore.QTime(hh, mm))
        except Exception:
            self.time_start.setTime(QtCore.QTime(8, 0))
        try:
            t_end = (get_setting("work_end", "17:00") or "17:00")
            hh, mm = map(int, t_end.split(":"))
            self.time_end.setTime(QtCore.QTime(hh, mm))
        except Exception:
            self.time_end.setTime(QtCore.QTime(17, 0))

        btn_save = QtWidgets.QPushButton("Lưu")
        btn_save.clicked.connect(self.save)
        form.addRow("Chỉ số camera", self.spin_cam)
        form.addRow("Giờ vào làm", self.time_start)
        form.addRow("Giờ tan làm", self.time_end)
        form.addRow("Ngưỡng LBPH (nhỏ = chặt)", self.spin_thr)
        form.addRow("Số khung liên tiếp", self.spin_hits)
        form.addRow("", self.cb_mirror)
        form.addRow("", self.cb_flash)
        form.addRow("", btn_save)

        # Theme toggle (placeholder)
        theme_card = QtWidgets.QFrame()
        theme_card.setObjectName("Card")
        theme_l = QtWidgets.QHBoxLayout(theme_card)
        theme_l.addWidget(QtWidgets.QLabel("Theme"))
        self.cb_theme = QtWidgets.QComboBox()
        self.cb_theme.addItems(["Light", "Dark"])  # Theme options
        try:
            cur_theme = get_setting("theme", "Light") or "Light"
            idx = self.cb_theme.findText(cur_theme, QtCore.Qt.MatchFixedString)
            if idx >= 0:
                self.cb_theme.setCurrentIndex(idx)
        except Exception:
            pass
        self.cb_theme.currentTextChanged.connect(self._on_theme_changed)
        theme_l.addWidget(self.cb_theme)
        theme_l.addStretch(1)

        # Train model card
        train_card = QtWidgets.QFrame()
        train_card.setObjectName("Card")
        train_l = QtWidgets.QHBoxLayout(train_card)
        train_l.addWidget(QtWidgets.QLabel("Huấn luyện mô hình nhận diện"))
        self.btn_train = QtWidgets.QPushButton("Huấn luyện (Train)")
        self.btn_train.setProperty("secondary", True)
        self.btn_train.clicked.connect(self.run_train_model)
        train_l.addStretch(1)
        train_l.addWidget(self.btn_train)

        root.addWidget(card)
        root.addWidget(theme_card)
        root.addWidget(train_card)
        root.addStretch(1)

    def save(self):
        set_setting("camera_index", str(int(self.spin_cam.value())))
        set_setting("camera_mirror", "1" if self.cb_mirror.isChecked() else "0")
        set_setting("low_light_flash", "1" if self.cb_flash.isChecked() else "0")
        set_setting("work_start", self.time_start.time().toString("HH:mm"))
        set_setting("work_end", self.time_end.time().toString("HH:mm"))
        set_setting("lbph_threshold", str(int(self.spin_thr.value())))
        set_setting("min_consecutive_hits", str(int(self.spin_hits.value())))
        QtWidgets.QMessageBox.information(self, "Face Attendance", "Đã lưu cấu hình")

    def _on_theme_changed(self, text: str):
        try:
            set_setting("theme", text)
        except Exception:
            pass
        self.themeChanged.emit()

    def run_train_model(self):
        if QtWidgets.QMessageBox.question(
            self,
            "Huấn luyện mô hình",
            "Bạn có muốn huấn luyện lại mô hình ngay bây giờ?",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
            QtWidgets.QMessageBox.Yes,
        ) != QtWidgets.QMessageBox.Yes:
            return

        if self._train_proc is None:
            self._train_proc = QtCore.QProcess(self)
            self._train_proc.finished.connect(self._on_train_finished)
            self._train_proc.errorOccurred.connect(self._on_train_error)

        self._train_progress = QtWidgets.QProgressDialog("Đang huấn luyện mô hình...", None, 0, 0, self)
        self._train_progress.setWindowTitle("Vui lòng đợi")
        self._train_progress.setWindowModality(QtCore.Qt.ApplicationModal)
        self._train_progress.setCancelButton(None)
        self._train_progress.setMinimumDuration(0)
        self._train_progress.show()

        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        script_path = os.path.join(project_root, "train_model.py")
        self._train_proc.start(sys.executable, [script_path])

    def _on_train_finished(self):
        if self._train_progress is not None:
            self._train_progress.hide()
            self._train_progress.deleteLater()
            self._train_progress = None
        QtWidgets.QMessageBox.information(self, "Huấn luyện", "Đã huấn luyện xong mô hình.")

    def _on_train_error(self, err: QtCore.QProcess.ProcessError):
        if self._train_progress is not None:
            self._train_progress.hide()
            self._train_progress.deleteLater()
            self._train_progress = None
        QtWidgets.QMessageBox.critical(self, "Huấn luyện", f"Lỗi khi huấn luyện: {err}")
