import os
import sys
from PyQt5 import QtCore, QtGui, QtWidgets
from db import get_setting

from .dashboard import DashboardPage
from .employees import EmployeesPage
from .reports import ReportsPage
from .settings import SettingsPage
from .training import TrainingPage
from .dataset_browser import DatasetBrowserPage

try:
    from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas  # type: ignore
except Exception:  # matplotlib optional
    FigureCanvas = None  # type: ignore


class Sidebar(QtWidgets.QFrame):
    navigate = QtCore.pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setFixedWidth(220)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(14, 18, 14, 18)
        lay.setSpacing(8)

        self.btn_dashboard = self._make_btn("Tổng quan", "dashboard")
        self.btn_employees = self._make_btn("Nhân viên", "employees")
        self.btn_training = self._make_btn("Training", "training")
        self.btn_reports = self._make_btn("Báo cáo", "reports")
        self.btn_settings = self._make_btn("Cài đặt", "settings")

        for b in [self.btn_dashboard, self.btn_employees, self.btn_training, self.btn_reports, self.btn_settings]:
            lay.addWidget(b)
        lay.addStretch(1)

        # set first checked
        self.btn_dashboard.setChecked(True)

    def _make_btn(self, text: str, key: str) -> QtWidgets.QPushButton:
        b = QtWidgets.QPushButton(text)
        b.setCheckable(True)
        b.setCursor(QtCore.Qt.PointingHandCursor)
        b.clicked.connect(lambda: self._on_click(key))
        return b

    def _on_click(self, key: str):
        # uncheck others
        for w in self.findChildren(QtWidgets.QPushButton):
            if w.isCheckable():
                w.setChecked(False)
        sender = self.sender()
        if isinstance(sender, QtWidgets.QPushButton):
            sender.setChecked(True)
        self.navigate.emit(key)


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Face Attendance System (Qt)")
        self.resize(1200, 800)
        self._load_styles()

        # Install global hover filter for buttons
        self._hover_filter = _HoverAnimFilter(self)
        QtWidgets.QApplication.instance().installEventFilter(self._hover_filter)

        central = QtWidgets.QWidget()
        root = QtWidgets.QHBoxLayout(central)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(16)

        # Sidebar
        self.sidebar = Sidebar()
        self.sidebar.navigate.connect(self.on_navigate)
        root.addWidget(self.sidebar)

        # Stacked content with fade animation
        self.stack = QtWidgets.QStackedWidget()
        root.addWidget(self.stack, 1)

        # Pages
        self.page_dashboard = DashboardPage()
        self.page_employees = EmployeesPage()
        self.page_training = TrainingPage()
        self.page_reports = ReportsPage()
        self.page_settings = SettingsPage()

        self.stack.addWidget(self.page_dashboard)
        self.stack.addWidget(self.page_employees)
        self.stack.addWidget(self.page_training)
        self.stack.addWidget(self.page_reports)
        self.stack.addWidget(self.page_settings)

        self.setCentralWidget(central)

        # Live apply theme changes from Settings
        try:
            self.page_settings.themeChanged.connect(self._load_styles)
        except Exception:
            pass

        # Default page
        self.on_navigate("dashboard")

    def _load_styles(self):
        theme = (get_setting("theme", "Light") or "Light").strip().lower()
        base_dir = os.path.dirname(__file__)
        if theme == "dark":
            qss_candidates = [
                os.path.join(base_dir, "styles_dark.qss"),
                os.path.join(base_dir, "styles.qss"),
            ]
        else:
            qss_candidates = [
                os.path.join(base_dir, "styles_light.qss"),
                os.path.join(base_dir, "styles.qss"),
            ]
        for qss_path in qss_candidates:
            if os.path.exists(qss_path):
                try:
                    with open(qss_path, "r", encoding="utf-8") as f:
                        self.setStyleSheet(f.read())
                    return
                except Exception:
                    continue
        # Fallback: clear stylesheet
        self.setStyleSheet("")

    def on_navigate(self, key: str):
        mapping = {
            "dashboard": self.page_dashboard,
            "employees": self.page_employees,
            "training": self.page_training,
            "reports": self.page_reports,
            "settings": self.page_settings,
        }
        target = mapping.get(key)
        if not target:
            return
        self._animate_to(target)

    def _animate_to(self, target_widget: QtWidgets.QWidget):
        current = self.stack.currentWidget()
        idx = self.stack.indexOf(target_widget)
        if idx < 0 or current is target_widget:
            return

        # Cross-fade + subtle slide using static pixmaps to avoid painting on live widgets
        duration = 320
        # Grab pixmaps
        current_pix = current.grab()
        # Switch to target to render it, then grab its pixmap
        self.stack.setCurrentWidget(target_widget)
        target_widget.repaint()
        target_pix = target_widget.grab()

        # Create overlay labels
        overlay_container = QtWidgets.QWidget(self)
        overlay_container.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        overlay_container.setGeometry(self.stack.geometry())
        overlay_container.raise_()

        lbl_old = QtWidgets.QLabel(overlay_container)
        lbl_old.setPixmap(current_pix)
        lbl_old.setGeometry(overlay_container.rect())

        lbl_new = QtWidgets.QLabel(overlay_container)
        lbl_new.setPixmap(target_pix)
        # Start slightly shifted to the right for slide-in effect
        start_rect = overlay_container.rect()
        lbl_new.setGeometry(start_rect.adjusted(20, 0, 20, 0))

        # Opacity effect on top pixmap only
        effect = QtWidgets.QGraphicsOpacityEffect(lbl_new)
        lbl_new.setGraphicsEffect(effect)
        effect.setOpacity(0.0)

        anim = QtCore.QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(duration)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QtCore.QEasingCurve.InOutCubic)

        # Position animation for slide-in
        pos_anim = QtCore.QPropertyAnimation(lbl_new, b"geometry", self)
        pos_anim.setDuration(duration)
        pos_anim.setStartValue(start_rect.adjusted(20, 0, 20, 0))
        pos_anim.setEndValue(overlay_container.rect())
        pos_anim.setEasingCurve(QtCore.QEasingCurve.OutCubic)

        def _cleanup():
            overlay_container.deleteLater()

        group = QtCore.QParallelAnimationGroup(self)
        group.addAnimation(anim)
        group.addAnimation(pos_anim)
        group.finished.connect(_cleanup)
        group.start(QtCore.QAbstractAnimation.DeleteWhenStopped)


class _HoverAnimFilter(QtCore.QObject):
    """Apply a subtle shadow and padding increase on hover to simulate zoom."""
    def eventFilter(self, obj: QtCore.QObject, event: QtCore.QEvent) -> bool:
        if isinstance(obj, QtWidgets.QPushButton):
            if event.type() == QtCore.QEvent.Enter:
                # Mark hovered for QSS padding increase
                obj.setProperty("hovered", True)
                obj.style().unpolish(obj)
                obj.style().polish(obj)
                # Add/increase shadow
                eff = obj.graphicsEffect()
                if not isinstance(eff, QtWidgets.QGraphicsDropShadowEffect):
                    eff = QtWidgets.QGraphicsDropShadowEffect(obj)
                    obj.setGraphicsEffect(eff)
                eff.setBlurRadius(24)
                eff.setOffset(0, 6)
                eff.setColor(QtGui.QColor(0, 0, 0, 120))
            elif event.type() == QtCore.QEvent.Leave:
                obj.setProperty("hovered", False)
                obj.style().unpolish(obj)
                obj.style().polish(obj)
                eff = obj.graphicsEffect()
                if isinstance(eff, QtWidgets.QGraphicsDropShadowEffect):
                    eff.setBlurRadius(12)
                    eff.setOffset(0, 2)
                    eff.setColor(QtGui.QColor(0, 0, 0, 60))
        return super().eventFilter(obj, event)
