import os
import sys
from datetime import datetime
from typing import Optional

from PyQt5 import QtCore, QtGui, QtWidgets

from db import get_setting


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
        self.refresh_camera_status()
        # Pre-warm model để lần bấm đầu nhanh hơn
        QtCore.QTimer.singleShot(10, self._prewarm_model)

    def _build_ui(self):
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(16)

        # Status + controls
        top = Card()
        hl = QtWidgets.QHBoxLayout()
        self.lbl_status = QtWidgets.QLabel("Camera: Unknown")
        self.lbl_status.setStyleSheet("font-size:16px;font-weight:600;color:#333;")
        self.spin_duration = QtWidgets.QSpinBox()
        self.spin_duration.setRange(2, 15)
        self.spin_duration.setValue(4)
        self.btn_in = QtWidgets.QPushButton("Bắt đầu chấm công (Check-in)")
        self.btn_out = QtWidgets.QPushButton("Check-out")
        self.btn_in.clicked.connect(lambda: self.start_attendance("CHECKIN"))
        self.btn_out.clicked.connect(lambda: self.start_attendance("CHECKOUT"))
        hl.addWidget(self.lbl_status)
        hl.addStretch(1)
        hl.addWidget(QtWidgets.QLabel("Thời lượng (s)"))
        hl.addWidget(self.spin_duration)
        hl.addWidget(self.btn_in)
        hl.addWidget(self.btn_out)
        top.layout().addLayout(hl)

        # Recent logs
        recent = Card()
        recent.layout().addWidget(QtWidgets.QLabel("Nhật ký gần đây"))
        self.table = QtWidgets.QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Thời gian", "Mã NV", "Họ tên", "Sự kiện"])
        self.table.horizontalHeader().setStretchLastSection(True)
        recent.layout().addWidget(self.table)

        root.addWidget(top)
        root.addWidget(recent, 1)

    def refresh_camera_status(self):
        idx_str = get_setting("camera_index", "0") or "0"
        self.lbl_status.setText(f"Camera: Index {idx_str}")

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
        for line in out.splitlines():
            self._handle_line(line.strip())
        err = str(self.proc.readAllStandardError(), encoding="utf-8", errors="ignore")
        if err:
            self._buf_err += err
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
