import os
import sys
from datetime import datetime
from typing import Optional

from PyQt5 import QtCore, QtGui, QtWidgets

from db import get_setting
from utils import path_trainer_file, path_dataset, path_database


class Card(QtWidgets.QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)


class DashboardPage(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.proc: Optional[QtCore.QProcess] = None
        self.proc_prewarm: Optional[QtCore.QProcess] = None
        self._buf_out: str = ""
        self._buf_err: str = ""
        self._build_ui()
        # Single clock timer
        self._clock_timer = QtCore.QTimer(self)
        self._clock_timer.timeout.connect(lambda: self.lbl_clock.setText(QtCore.QDateTime.currentDateTime().toString("HH:mm:ss")))
        self._clock_timer.start(1000)
        # Live status refresh timer
        self._status_timer = QtCore.QTimer(self)
        self._status_timer.timeout.connect(self.refresh_camera_status)
        self._status_timer.start(5000)
        # First populate immediately
        self.refresh_camera_status()
        # Pre-warm model để lần bấm đầu nhanh hơn
        QtCore.QTimer.singleShot(10, self._prewarm_model)

    def _build_ui(self):
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(16)

        # Top status bar with clock
        top = Card()
        top_l = QtWidgets.QHBoxLayout()
        self.lbl_status = QtWidgets.QLabel("Camera: Unknown")
        self.lbl_status.setStyleSheet("font-size:16px;font-weight:600;")
        self.lbl_clock = QtWidgets.QLabel("")
        self.lbl_clock.setStyleSheet("font-size:16px;font-weight:600;")
        self.spin_duration = QtWidgets.QSpinBox()
        self.spin_duration.setRange(2, 15)
        self.spin_duration.setValue(4)
        # Status chips container
        chips = QtWidgets.QHBoxLayout()
        chips.setSpacing(8)
        def make_chip(text: str) -> QtWidgets.QLabel:
            lab = QtWidgets.QLabel(text)
            lab.setObjectName("Chip")
            lab.setStyleSheet("QLabel#Chip { background:#1f2937; color:#e5e7eb; border-radius:12px; padding:6px 10px; }")
            return lab
        self.chip_model = make_chip("Model: -")
        self.chip_cam = make_chip("Cam: -")
        self.chip_db = make_chip("DB: -")
        self.chip_ds = make_chip("Dataset: -")
        chips.addWidget(self.chip_model)
        chips.addWidget(self.chip_cam)
        chips.addWidget(self.chip_db)
        chips.addWidget(self.chip_ds)
        top_l.addLayout(chips)
        top_l.addStretch(1)
        top_l.addWidget(self.lbl_status)
        top_l.addStretch(1)
        top_l.addWidget(QtWidgets.QLabel("Thời lượng (s)"))
        top_l.addWidget(self.spin_duration)
        # Manual refresh button
        self.btn_refresh = QtWidgets.QPushButton("Refresh")
        self.btn_refresh.setMinimumHeight(28)
        self.btn_refresh.clicked.connect(self.refresh_camera_status)
        top_l.addWidget(self.btn_refresh)
        top_l.addWidget(self.lbl_clock)
        top.layout().addLayout(top_l)

        # Modern action cards
        cards = Card()
        cards_l = QtWidgets.QHBoxLayout()
        def make_card(title: str, subtitle: str, icon: str, on_click):
            w = QtWidgets.QFrame()
            w.setObjectName("Card")
            lay = QtWidgets.QVBoxLayout(w)
            lay.setContentsMargins(18, 18, 18, 18)
            lay.setSpacing(10)
            icon_lbl = QtWidgets.QLabel(icon)
            icon_lbl.setStyleSheet("font-size:28px;")
            t = QtWidgets.QLabel(title)
            t.setStyleSheet("font-size:18px;font-weight:700;")
            s = QtWidgets.QLabel(subtitle)
            s.setStyleSheet("color:#94a3b8;")
            btn = QtWidgets.QPushButton(title)
            btn.setMinimumHeight(40)
            btn.clicked.connect(on_click)
            lay.addWidget(icon_lbl)
            lay.addWidget(t)
            lay.addWidget(s)
            lay.addStretch(1)
            lay.addWidget(btn)
            return w
        self.card_in = make_card("Check-in", "Bắt đầu chấm công", "🕒", lambda: self.start_attendance("CHECKIN"))
        self.card_out = make_card("Check-out", "Kết thúc ca", "✅", lambda: self.start_attendance("CHECKOUT"))
        cards_l.addWidget(self.card_in, 1)
        cards_l.addWidget(self.card_out, 1)
        cards.layout().addLayout(cards_l)

        # Recent logs
        recent = Card()
        recent.layout().addWidget(QtWidgets.QLabel("Nhật ký gần đây"))
        self.table = QtWidgets.QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Thời gian", "Mã NV", "Họ tên", "Sự kiện"])
        self.table.horizontalHeader().setStretchLastSection(True)
        recent.layout().addWidget(self.table)

        # Live logs (stdout/stderr) area
        live = Card()
        live.layout().addWidget(QtWidgets.QLabel("Live logs"))
        self.logs = QtWidgets.QPlainTextEdit()
        self.logs.setReadOnly(True)
        self.logs.setMaximumBlockCount(500)
        live.layout().addWidget(self.logs)

        root.addWidget(top)
        root.addWidget(cards)
        root.addWidget(recent, 1)
        root.addWidget(live)

    def refresh_camera_status(self):
        idx_str = get_setting("camera_index", "0") or "0"
        self.lbl_status.setText(f"Camera: Index {idx_str}")
        # Update tooltips on cards
        tip = f"Sử dụng camera index {idx_str}"
        self.card_in.setToolTip(tip)
        self.card_out.setToolTip(tip)
        # Update chips
        self.chip_cam.setText(f"Cam: {idx_str}")
        # Model chip: size if exists
        try:
            tf = path_trainer_file()
            if os.path.isfile(tf):
                sz = os.path.getsize(tf)
                self.chip_model.setText(f"Model: {sz/1024/1024:.1f} MB")
            else:
                self.chip_model.setText("Model: none")
        except Exception:
            self.chip_model.setText("Model: ?")
        # DB chip
        try:
            dbp = path_database()
            self.chip_db.setText("DB: OK" if os.path.isfile(dbp) else "DB: missing")
        except Exception:
            self.chip_db.setText("DB: ?")
        # Dataset chip: count images
        try:
            ds = path_dataset()
            files = 0
            for r,_,fs in os.walk(ds):
                for f in fs:
                    if f.lower().endswith((".jpg",".jpeg",".png",".bmp")):
                        files += 1
            self.chip_ds.setText(f"Dataset: {files}")
        except Exception:
            self.chip_ds.setText("Dataset: ?")


    def _prewarm_model(self):
        if self.proc_prewarm is not None:
            return
        exe = sys.executable
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        script_path = os.path.join(project_root, "face_recognition.py")
        self.proc_prewarm = QtCore.QProcess(self)
        self.proc_prewarm.setProgram(exe)
        self.proc_prewarm.setArguments([script_path, "--init-only", "--no-window"])
        self.proc_prewarm.setWorkingDirectory(project_root)
        env = QtCore.QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONIOENCODING", "utf-8")
        self.proc_prewarm.setProcessEnvironment(env)
        self.proc_prewarm.finished.connect(self._on_prewarm_finished)
        self.proc_prewarm.start()

    def _on_prewarm_finished(self, exitCode: int, exitStatus: QtCore.QProcess.ExitStatus):
        if exitStatus == QtCore.QProcess.NormalExit and exitCode == 0:
            # Gợi ý trong label để biết đã sẵn sàng
            self.lbl_status.setText(self.lbl_status.text() + "  | Model: Ready")
        else:
            self.lbl_status.setText(self.lbl_status.text() + "  | Model: Init failed")

    def _append_row(self, t: str, emp_id: str, name: str, event: str):
        row = self.table.rowCount()
        self.table.insertRow(row)
        for c, v in enumerate([t, emp_id, name, event]):
            self.table.setItem(row, c, QtWidgets.QTableWidgetItem(v))
        self.table.scrollToBottom()

    def start_attendance(self, mode: str):
        if self.proc and self.proc.state() == QtCore.QProcess.Running:
            QtWidgets.QMessageBox.information(self, "Face Attendance", "Đang chạy…")
            return
        dur = int(self.spin_duration.value())
        exe = sys.executable
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        script_path = os.path.join(project_root, "face_recognition.py")
        self.proc = QtCore.QProcess(self)
        self.proc.setProgram(exe)
        # Hiển thị cửa sổ camera (không dùng headless)
        self.proc.setArguments([script_path, "--mode", mode, "--duration", str(dur)])
        self.proc.setWorkingDirectory(project_root)
        # Đặt biến môi trường để buộc stdout/stderr UTF-8, tránh lỗi cp1252
        env = QtCore.QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONIOENCODING", "utf-8")
        self.proc.setProcessEnvironment(env)
        self.proc.readyReadStandardOutput.connect(self._on_out)
        self.proc.readyReadStandardError.connect(self._on_out)
        self.proc.finished.connect(self._on_finished)
        # reset buffers
        self._buf_out = ""
        self._buf_err = ""
        self.proc.start()

    def _on_out(self):
        if not self.proc:
            return
        out = str(self.proc.readAllStandardOutput(), encoding="utf-8", errors="ignore")
        if out:
            self._buf_out += out
            # Append to live logs
            self.logs.appendPlainText(out.rstrip())
        for line in out.splitlines():
            self._handle_line(line.strip())
        err = str(self.proc.readAllStandardError(), encoding="utf-8", errors="ignore")
        if err:
            self._buf_err += err
            self.logs.appendPlainText(err.rstrip())
        for line in err.splitlines():
            self._handle_line(line.strip())

    def _on_finished(self, exitCode: int, exitStatus: QtCore.QProcess.ExitStatus):
        # Nếu thất bại, hiển thị thông tin lỗi để người dùng biết tại sao không thấy camera
        if exitStatus != QtCore.QProcess.NormalExit or exitCode != 0:
            msg = self._buf_err.strip() or self._buf_out.strip() or "Quá trình nhận diện đã dừng với lỗi không xác định."
            # Cắt ngắn thông báo nếu quá dài
            if len(msg) > 1200:
                msg = msg[-1200:]
            QtWidgets.QMessageBox.critical(self, "Không thể mở camera", msg)

    def _handle_line(self, line: str):
        if not line.startswith("ATTENDANCE "):
            return
        parts = line.split()
        if len(parts) < 5:
            return
        emp_id = parts[1]
        name = parts[2]
        the_date = parts[3]
        event_flag = ""
        for p in parts[4:]:
            if p.startswith("EVENT="):
                event_flag = p.split("=", 1)[1]
                break
        event = "Check-in" if event_flag == "CHECKIN" else ("Check-out" if event_flag == "CHECKOUT" else "Ghi nhận")
        self._append_row(f"{the_date} {datetime.now().strftime('%H:%M:%S')}", emp_id, name, event)
