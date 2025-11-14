import os
import sys
import subprocess
import shutil
from typing import Optional
from PyQt5 import QtCore, QtGui, QtWidgets

from db import add_employee, list_employees, delete_employee, update_employee, add_registration, get_recent_registrations, init_db
from utils import path_dataset, sanitize_name


class SlidePanel(QtWidgets.QFrame):
    """A right-side slide-in panel for forms with fade."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setFixedWidth(420)
        self.setStyleSheet("#Card { background:#ffffff; border-radius:16px; }")
        effect = QtWidgets.QGraphicsDropShadowEffect(self)
        effect.setBlurRadius(30)
        effect.setOffset(0, 10)
        effect.setColor(QtGui.QColor(0, 0, 0, 60))
        self.setGraphicsEffect(effect)
        self.hide()

        self.anim_pos = QtCore.QPropertyAnimation(self, b"pos")
        self.anim_pos.setDuration(250)
        self.anim_pos.setEasingCurve(QtCore.QEasingCurve.InOutCubic)
        self.anim_op = QtCore.QPropertyAnimation()

    def keyPressEvent(self, e: QtGui.QKeyEvent):
        # Bỏ qua phím ESC để tránh việc vô tình đóng panel bởi sự kiện còn sót
        if e.key() == QtCore.Qt.Key_Escape:
            e.ignore()
            return
        super().keyPressEvent(e)

    def open(self):
        parent_rect = self.parentWidget().rect()
        self.setGeometry(parent_rect.right(), 0, self.width(), parent_rect.height())
        self.show()
        end_pos = QtCore.QPoint(parent_rect.right() - self.width(), 0)
        self.anim_pos.stop()
        # Ngắt kết nối cũ để tránh gọi hide khi mở xong
        try:
            self.anim_pos.finished.disconnect()
        except Exception:
            pass
        self.anim_pos.setTargetObject(self)
        self.anim_pos.setStartValue(QtCore.QPoint(parent_rect.right(), 0))
        self.anim_pos.setEndValue(end_pos)
        self.anim_pos.start()

    def close_with_anim(self):
        parent_rect = self.parentWidget().rect()
        self.anim_pos.stop()
        self.anim_pos.setTargetObject(self)
        self.anim_pos.setStartValue(self.pos())
        self.anim_pos.setEndValue(QtCore.QPoint(parent_rect.right(), 0))
        # Tránh nhân đôi kết nối
        try:
            self.anim_pos.finished.disconnect()
        except Exception:
            pass
        self.anim_pos.finished.connect(self.hide)
        self.anim_pos.start()


class EmployeesPage(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        # Đảm bảo DB đã có đầy đủ bảng (bao gồm registrations)
        try:
            init_db()
        except Exception:
            pass
        self._build_ui()
        self.reload()
        # Debounce cờ cho việc Lưu ngay khi vừa mở form
        self._allow_submit: bool = True

    def _build_ui(self):
        root = QtWidgets.QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(16)

        # Left side: table and toolbar
        left = QtWidgets.QVBoxLayout()
        toolbar = QtWidgets.QHBoxLayout()
        self.btn_add = QtWidgets.QPushButton("Đăng ký nhân viên")
        self.btn_edit = QtWidgets.QPushButton("Sửa")
        self.btn_delete = QtWidgets.QPushButton("Xóa")
        self.btn_train = QtWidgets.QPushButton("Huấn luyện (Train)")
        self.btn_add.setProperty("secondary", True)
        self.btn_edit.setProperty("secondary", True)
        self.btn_delete.setProperty("secondary", True)
        self.btn_train.setProperty("secondary", True)
        self.btn_add.clicked.connect(self.open_form)
        self.btn_edit.clicked.connect(self.edit_row)
        self.btn_delete.clicked.connect(self.delete_row)
        self.btn_train.clicked.connect(self.run_train_model)
        toolbar.addWidget(self.btn_add)
        toolbar.addWidget(self.btn_edit)
        toolbar.addWidget(self.btn_delete)
        toolbar.addWidget(self.btn_train)
        toolbar.addStretch(1)

        self.table = QtWidgets.QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Mã NV", "Họ tên", "Bộ phận", "Tạo lúc"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)

        left.addLayout(toolbar)
        left.addWidget(self.table, 1)

        # Recent registrations section
        recent_card = QtWidgets.QFrame()
        recent_card.setObjectName("Card")
        recent_l = QtWidgets.QVBoxLayout(recent_card)
        recent_l.setContentsMargins(12, 12, 12, 12)
        recent_l.addWidget(QtWidgets.QLabel("Đăng ký gần đây"))
        self.reg_table = QtWidgets.QTableWidget(0, 4)
        self.reg_table.setHorizontalHeaderLabels(["Thời gian", "Mã NV", "Họ tên", "Số ảnh"])
        self.reg_table.horizontalHeader().setStretchLastSection(True)
        self.reg_table.setAlternatingRowColors(True)
        self.reg_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        recent_l.addWidget(self.reg_table)

        left.addWidget(recent_card)

        # Right slide panel: form
        self.panel = SlidePanel(self)
        panel_layout = QtWidgets.QVBoxLayout(self.panel)
        panel_layout.setContentsMargins(16, 16, 16, 16)
        panel_layout.setSpacing(10)
        title = QtWidgets.QLabel("Đăng ký nhân viên")
        title.setStyleSheet("font-size:18px;font-weight:600;")
        self.e_id = QtWidgets.QLineEdit()
        self.e_name = QtWidgets.QLineEdit()
        self.e_dept = QtWidgets.QLineEdit()
        panel_layout.addWidget(title)
        form = QtWidgets.QFormLayout()
        form.addRow("Mã NV", self.e_id)
        form.addRow("Họ tên", self.e_name)
        form.addRow("Bộ phận", self.e_dept)
        panel_layout.addLayout(form)
        btns = QtWidgets.QHBoxLayout()
        self.btn_save = QtWidgets.QPushButton("Lưu")
        self.btn_cancel = QtWidgets.QPushButton("Hủy")
        self.btn_cancel.setProperty("secondary", True)
        # Vô hiệu hóa default để tránh Enter vô tình kích hoạt ngay khi mở form
        self.btn_save.setDefault(False)
        self.btn_save.setAutoDefault(False)
        # Bắt sự kiện Enter thủ công và có kiểm soát
        self.e_id.returnPressed.connect(self._on_return_pressed)
        self.e_name.returnPressed.connect(self._on_return_pressed)
        self.e_dept.returnPressed.connect(self._on_return_pressed)
        btns.addWidget(self.btn_save)
        btns.addWidget(self.btn_cancel)
        panel_layout.addLayout(btns)
        panel_layout.addStretch(1)
        self.btn_save.clicked.connect(self.save_form)
        self.btn_cancel.clicked.connect(self.cancel_form)

        root.addLayout(left, 1)
        root.addWidget(self.panel)
        # QProcess & dialog cho huấn luyện
        self._train_proc: Optional[QtCore.QProcess] = None
        self._train_progress: Optional[QtWidgets.QProgressDialog] = None
        # QProcess cho đăng ký khuôn mặt (để auto-train sau khi chụp xong)
        self._register_proc: Optional[QtCore.QProcess] = None
        self._register_out: str = ""

    def resizeEvent(self, e: QtGui.QResizeEvent):
        super().resizeEvent(e)
        if self.panel.isVisible():
            # Keep panel aligned to right
            parent_rect = self.rect()
            self.panel.setGeometry(parent_rect.right() - self.panel.width(), 0, self.panel.width(), parent_rect.height())

    def reload(self):
        rows = list_employees()
        self.table.setRowCount(0)
        for r in rows:
            row = self.table.rowCount()
            self.table.insertRow(row)
            self.table.setItem(row, 0, QtWidgets.QTableWidgetItem(r["employee_id"]))
            self.table.setItem(row, 1, QtWidgets.QTableWidgetItem(r["name"]))
            self.table.setItem(row, 2, QtWidgets.QTableWidgetItem(r["department"]))
            self.table.setItem(row, 3, QtWidgets.QTableWidgetItem(r["created_at"]))

        # Reload recent registrations
        self.reload_registrations()

    def reload_registrations(self):
        try:
            recs = get_recent_registrations(10)
        except Exception:
            # Nếu bảng chưa có (sau cập nhật), hãy khởi tạo DB rồi thử lại
            try:
                init_db()
                recs = get_recent_registrations(10)
            except Exception:
                recs = []
        self.reg_table.setRowCount(0)
        for rec in recs:
            row = self.reg_table.rowCount()
            self.reg_table.insertRow(row)
            self.reg_table.setItem(row, 0, QtWidgets.QTableWidgetItem(rec["captured_at"]))
            self.reg_table.setItem(row, 1, QtWidgets.QTableWidgetItem(rec["employee_id"]))
            self.reg_table.setItem(row, 2, QtWidgets.QTableWidgetItem(rec["name"] or ""))
            self.reg_table.setItem(row, 3, QtWidgets.QTableWidgetItem(str(rec["samples"])))

    def open_form(self):
        self.e_id.clear()
        self.e_name.clear()
        self.e_dept.clear()
        # Đảm bảo ô Mã NV có thể nhập lại sau khi từng ở chế độ sửa
        self.e_id.setReadOnly(False)
        # Đảm bảo nút Lưu ở chế độ thêm mới
        try:
            self.btn_save.clicked.disconnect()
        except Exception:
            pass
        self.btn_save.clicked.connect(self.save_form)
        self.panel.open()
        self.panel.raise_()
        # Tạm thời vô hiệu hóa nút trong 600ms để tránh sự kiện lạc gây đóng ngay
        self.btn_save.setEnabled(False)
        self.btn_cancel.setEnabled(False)
        # Focus vào ô đầu tiên để người dùng nhập và nhấn Enter là lưu
        self.e_id.setFocus(QtCore.Qt.OtherFocusReason)
        # Debounce 600ms để tránh Enter/trigger ngẫu nhiên từ các dialog trước đó
        self._allow_submit = False
        def _enable_controls():
            setattr(self, "_allow_submit", True)
            self.btn_save.setEnabled(True)
            self.btn_cancel.setEnabled(True)
        QtCore.QTimer.singleShot(600, _enable_controls)

    def save_form(self):
        if not self._allow_submit:
            return
        emp_id = self.e_id.text().strip()
        name = self.e_name.text().strip()
        dept = self.e_dept.text().strip()
        if not emp_id or not name:
            QtWidgets.QMessageBox.warning(self, "Face Attendance", "Vui lòng nhập Mã NV và Họ tên")
            return
        try:
            add_employee(emp_id, name, dept)
            # Hỏi có mở camera để chụp khuôn mặt ngay không
            resp = QtWidgets.QMessageBox.question(
                self,
                "Đăng ký khuôn mặt",
                "Lưu thông tin thành công. Bạn có muốn mở camera để chụp khuôn mặt ngay?",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                QtWidgets.QMessageBox.Yes,
            )
            if resp == QtWidgets.QMessageBox.Yes:
                # Khởi chạy đăng ký qua QProcess để biết khi nào chụp xong và auto-train
                self._start_register(emp_id, name, dept)
            self.reload()
            self.panel.close_with_anim()
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Face Attendance", f"Không thể lưu: {e}")

    def _on_return_pressed(self):
        # Chỉ cho phép xử lý Enter sau debounce và khi đủ dữ liệu
        if not self._allow_submit:
            return
        if self.e_id.text().strip() and self.e_name.text().strip():
            self.save_form()

    def current_emp_id(self) -> Optional[str]:
        items = self.table.selectedItems()
        if not items:
            return None
        return self.table.item(items[0].row(), 0).text()

    def edit_row(self):
        emp_id = self.current_emp_id()
        if not emp_id:
            QtWidgets.QMessageBox.information(self, "Face Attendance", "Chọn một dòng để sửa")
            return
        row = self.table.currentRow()
        self.e_id.setText(emp_id)
        self.e_id.setReadOnly(True)
        self.e_name.setText(self.table.item(row, 1).text())
        self.e_dept.setText(self.table.item(row, 2).text())
        self.panel.open()
        self.btn_save.clicked.disconnect()
        self.btn_save.clicked.connect(lambda: self._save_edit(emp_id))

    def _save_edit(self, emp_id: str):
        try:
            update_employee(emp_id, self.e_name.text().strip(), self.e_dept.text().strip())
            self.reload()
            self.panel.close_with_anim()
            self.e_id.setReadOnly(False)
            self.btn_save.clicked.disconnect()
            self.btn_save.clicked.connect(self.save_form)
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Face Attendance", f"Không thể cập nhật: {e}")

    def delete_row(self):
        emp_id = self.current_emp_id()
        if not emp_id:
            QtWidgets.QMessageBox.information(self, "Face Attendance", "Chọn một dòng để xóa")
            return
        if QtWidgets.QMessageBox.question(self, "Face Attendance", f"Xóa nhân viên {emp_id}?") == QtWidgets.QMessageBox.Yes:
            try:
                delete_employee(emp_id)
                # Xóa thư mục dataset tương ứng: dataset/<empid>_*
                deleted_folders = []
                ds_root = path_dataset()
                emp_prefix = f"{sanitize_name(emp_id)}_"
                if os.path.isdir(ds_root):
                    for name in os.listdir(ds_root):
                        full = os.path.join(ds_root, name)
                        if os.path.isdir(full) and name.startswith(emp_prefix):
                            try:
                                shutil.rmtree(full)
                                deleted_folders.append(name)
                            except Exception:
                                pass
                self.reload()
                # Thông báo kết quả và gợi ý huấn luyện lại
                if deleted_folders:
                    QtWidgets.QMessageBox.information(
                        self,
                        "Face Attendance",
                        f"Đã xóa nhân viên {emp_id} và thư mục dữ liệu: {', '.join(deleted_folders)}.\nVui lòng bấm Huấn luyện (Train) để cập nhật mô hình.",
                    )
                else:
                    QtWidgets.QMessageBox.information(
                        self,
                        "Face Attendance",
                        f"Đã xóa nhân viên {emp_id}. Không tìm thấy thư mục dữ liệu tương ứng trong dataset.",
                    )
            except Exception as e:
                QtWidgets.QMessageBox.critical(self, "Face Attendance", f"Không thể xóa: {e}")

    def cancel_form(self):
        """Hủy và đưa form về trạng thái mặc định thêm mới."""
        self.panel.close_with_anim()
        # Khôi phục trạng thái để lần sau mở đăng ký là mới hoàn toàn
        self.e_id.setReadOnly(False)
        try:
            self.btn_save.clicked.disconnect()
        except Exception:
            pass
        self.btn_save.clicked.connect(self.save_form)

    def run_train_model(self):
        # Xác nhận trước khi chạy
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

        # Hiển thị dialog chờ không thể hủy
        self._train_progress = QtWidgets.QProgressDialog("Đang huấn luyện mô hình...", None, 0, 0, self)
        self._train_progress.setWindowTitle("Vui lòng đợi")
        self._train_progress.setWindowModality(QtCore.Qt.ApplicationModal)
        self._train_progress.setCancelButton(None)
        self._train_progress.setMinimumDuration(0)
        self._train_progress.show()

        # Bắt đầu process train_model.py
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        script_path = os.path.join(project_root, "train_model.py")
        self._train_proc.start(sys.executable, [script_path])

    def _start_register(self, emp_id: str, name: str, dept: str):
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        script_path = os.path.join(project_root, "face_register.py")
        if self._register_proc is None:
            self._register_proc = QtCore.QProcess(self)
            self._register_proc.finished.connect(self._on_register_finished)
            self._register_proc.readyReadStandardOutput.connect(self._on_register_out)
            self._register_proc.readyReadStandardError.connect(self._on_register_out)
        # Chạy capture
        args = [script_path, "--id", emp_id, "--name", name, "--dept", dept]
        # Kế thừa PYTHONIOENCODING cho Unicode
        env = QtCore.QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONIOENCODING", "utf-8")
        self._register_proc.setProcessEnvironment(env)
        self._register_proc.setProgram(sys.executable)
        self._register_proc.setWorkingDirectory(project_root)
        self._register_out = ""
        self._register_proc.start(sys.executable, args)

    def _on_register_finished(self):
        # Ghi nhận lịch sử đăng ký dựa trên output: "Đã lưu X ảnh cho <id> - <name>"
        try:
            text = self._register_out
            samples = None
            emp_id = None
            # Đơn giản: tìm số đầu tiên và Mã NV trong chuỗi
            # Ví dụ: "Đã lưu 100 ảnh cho 03 - Duy"
            for line in text.splitlines():
                line = line.strip()
                if line.startswith("Đã lưu") and "ảnh cho" in line:
                    parts = line.split()
                    # parts: ["Đã", "lưu", "100", "ảnh", "cho", "03", "-", "Duy"]
                    for p in parts:
                        if p.isdigit():
                            samples = int(p)
                            break
                    # Lấy Mã NV sau từ "cho"
                    try:
                        idx = parts.index("cho")
                        if idx + 1 < len(parts):
                            emp_id = parts[idx+1]
                    except Exception:
                        pass
                    break
            if samples and emp_id:
                add_registration(emp_id, samples)
        except Exception:
            pass

        # Tự động huấn luyện sau khi chụp xong
        try:
            self.run_train_model()
        except Exception as ex:
            QtWidgets.QMessageBox.warning(self, "Face Attendance", f"Không thể tự huấn luyện sau khi đăng ký: {ex}")
        # Cập nhật bảng đăng ký gần đây
        self.reload_registrations()

    def _on_train_finished(self):
        if self._train_progress is not None:
            self._train_progress.hide()
            self._train_progress.deleteLater()
            self._train_progress = None
        QtWidgets.QMessageBox.information(self, "Huấn luyện", "Đã huấn luyện xong mô hình.")

    def _on_register_out(self):
        if not self._register_proc:
            return
        out = str(self._register_proc.readAllStandardOutput(), encoding="utf-8", errors="ignore")
        err = str(self._register_proc.readAllStandardError(), encoding="utf-8", errors="ignore")
        if out:
            self._register_out += out
        if err:
            self._register_out += err

    def _on_train_error(self, err: QtCore.QProcess.ProcessError):
        if self._train_progress is not None:
            self._train_progress.hide()
            self._train_progress.deleteLater()
            self._train_progress = None
        QtWidgets.QMessageBox.critical(self, "Huấn luyện", f"Lỗi khi huấn luyện: {err}")
