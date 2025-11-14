import os
from datetime import date
from typing import Optional

from PyQt5 import QtCore, QtGui, QtWidgets

from report import export_attendance_excel
from db import get_attendance_range, get_setting

# Optional: Matplotlib chart embed
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure


class ChartCanvas(FigureCanvas):
    def __init__(self, parent=None, width=4, height=2.2, dpi=100):
        fig = Figure(figsize=(width, height), dpi=dpi)
        self.axes = fig.add_subplot(111)
        super().__init__(fig)
        self.setParent(parent)

    def plot_bars(self, labels, values, title="Attendance"):
        ax = self.axes
        ax.clear()
        ax.bar(labels, values, color="#2f80ed")
        ax.set_title(title)
        ax.set_ylabel("Records")
        for tick in ax.get_xticklabels():
            tick.set_rotation(45)
        self.draw()


class ReportsPage(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._build_ui()

    def _build_ui(self):
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(16)

        # Filters
        top = QtWidgets.QFrame()
        top.setObjectName("Card")
        top_l = QtWidgets.QGridLayout(top)
        self.date_from = QtWidgets.QDateEdit()
        self.date_from.setCalendarPopup(True)
        self.date_from.setDate(QtCore.QDate.currentDate())
        self.date_to = QtWidgets.QDateEdit()
        self.date_to.setCalendarPopup(True)
        self.date_to.setDate(QtCore.QDate.currentDate())
        self.cb_period = QtWidgets.QComboBox()
        self.cb_period.addItems(["Theo ngày", "Theo tuần", "Theo tháng"]) 
        self.btn_refresh = QtWidgets.QPushButton("Làm mới")
        self.btn_export = QtWidgets.QPushButton("Xuất Excel")
        self.btn_refresh.clicked.connect(self.refresh)
        self.btn_export.clicked.connect(self.export_excel)
        top_l.addWidget(QtWidgets.QLabel("Từ"), 0, 0)
        top_l.addWidget(self.date_from, 0, 1)
        top_l.addWidget(QtWidgets.QLabel("Đến"), 0, 2)
        top_l.addWidget(self.date_to, 0, 3)
        top_l.addWidget(QtWidgets.QLabel("Kỳ"), 0, 4)
        top_l.addWidget(self.cb_period, 0, 5)
        top_l.addWidget(self.btn_refresh, 0, 6)
        top_l.addWidget(self.btn_export, 0, 7)

        # Chart + table
        mid = QtWidgets.QFrame()
        mid.setObjectName("Card")
        mid_l = QtWidgets.QVBoxLayout(mid)
        self.chart = ChartCanvas(self)
        self.table = QtWidgets.QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(["Date", "Employee ID", "Name", "Department", "Check In", "Status In", "Check Out", "Status Out"])
        self.table.horizontalHeader().setStretchLastSection(True)
        mid_l.addWidget(self.chart, 1)
        mid_l.addWidget(self.table, 2)

        root.addWidget(top)
        root.addWidget(mid, 1)

        self.refresh()

    def refresh(self):
        start = self.date_from.date().toString("yyyy-MM-dd")
        end = self.date_to.date().toString("yyyy-MM-dd")
        rows = get_attendance_range(start, end)
        # Lấy giờ làm việc chuẩn
        ws = (get_setting("work_start", "08:00") or "08:00").strip()
        we = (get_setting("work_end", "17:00") or "17:00").strip()
        # Hàm so sánh HH:MM:SS (hoặc HH:MM)
        def to_tuple(t: str):
            try:
                parts = [int(x) for x in t.split(":")]
                if len(parts) == 2:
                    parts.append(0)
                return tuple(parts[:3])
            except Exception:
                return (0, 0, 0)
        ws_t = to_tuple(ws)
        we_t = to_tuple(we)
        # Fill table
        self.table.setRowCount(0)
        day_count = {}
        for r in rows:
            row = self.table.rowCount()
            self.table.insertRow(row)
            cin = (r["check_in"] or "").strip()
            cout = (r["check_out"] or "").strip()
            # Tính trạng thái vào
            status_in = ""
            if cin:
                cin_t = to_tuple(cin)
                if cin_t <= ws_t:
                    status_in = "Đúng giờ/Đi sớm"
                else:
                    status_in = "Vào trễ"
            # Tính trạng thái ra
            status_out = ""
            if cout:
                cout_t = to_tuple(cout)
                if cout_t < we_t:
                    status_out = "Về sớm"
                elif cout_t == we_t:
                    status_out = "Đúng giờ"
                else:
                    status_out = "Quá giờ"

            vals = [r["date"], r["employee_id"], r["name"], r["department"], cin, status_in, cout, status_out]
            for c, v in enumerate(vals):
                item = QtWidgets.QTableWidgetItem(str(v))
                self.table.setItem(row, c, item)

            # Tô màu theo trạng thái
            def set_bg(col, color):
                it = self.table.item(row, col)
                if it:
                    it.setBackground(QtGui.QBrush(QtGui.QColor(*color)))

            def set_fg(col, color):
                it = self.table.item(row, col)
                if it:
                    it.setForeground(QtGui.QBrush(QtGui.QColor(*color)))
            # In: xanh nếu đúng giờ/đi sớm, đỏ nếu trễ
            if status_in:
                if status_in.startswith("Vào trễ"):
                    set_bg(5, (255, 220, 220))  # đỏ nhạt
                    set_bg(4, (255, 235, 235))
                    # chữ đậm màu đỏ đậm để tương phản
                    set_fg(5, (127, 29, 29))
                    set_fg(4, (127, 29, 29))
                else:
                    set_bg(5, (220, 255, 220))  # xanh nhạt
                    set_bg(4, (235, 255, 235))
                    # chữ xanh đậm dễ đọc trên nền sáng
                    set_fg(5, (20, 83, 45))
                    set_fg(4, (20, 83, 45))
            # Out: xanh nếu đúng giờ, cam nếu về sớm, xanh dương nếu quá giờ
            if status_out:
                if status_out.startswith("Về sớm"):
                    set_bg(7, (255, 240, 210))  # cam nhạt
                    set_bg(6, (255, 245, 225))
                    set_fg(7, (146, 64, 14))  # cam đậm
                    set_fg(6, (146, 64, 14))
                elif status_out.startswith("Đúng giờ"):
                    set_bg(7, (220, 255, 220))
                    set_bg(6, (235, 255, 235))
                    set_fg(7, (20, 83, 45))
                    set_fg(6, (20, 83, 45))
                else:  # Quá giờ
                    set_bg(7, (220, 235, 255))
                    set_bg(6, (235, 245, 255))
                    set_fg(7, (30, 58, 138))  # xanh dương đậm
                    set_fg(6, (30, 58, 138))
            day_count[r["date"]] = day_count.get(r["date"], 0) + 1
        # Plot chart by date
        labels = list(day_count.keys())
        labels.sort()
        values = [day_count[d] for d in labels]
        self.chart.plot_bars(labels, values, title="Records per day")

    def export_excel(self):
        start = self.date_from.date().toString("yyyy-MM-dd")
        end = self.date_to.date().toString("yyyy-MM-dd")
        try:
            path = export_attendance_excel(start, end)
            QtWidgets.QMessageBox.information(self, "Face Attendance", f"Đã xuất: {path}")
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Face Attendance", f"Lỗi: {e}")
