from PyQt5 import QtCore, QtGui, QtWidgets
import os
from utils import path_dataset

class DatasetBrowserPage(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._build_ui()
        self.reload()

    def _build_ui(self):
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0,0,0,0)
        root.setSpacing(16)

        top = QtWidgets.QFrame()
        top.setObjectName("Card")
        tl = QtWidgets.QHBoxLayout(top)
        self.cb_user = QtWidgets.QComboBox()
        self.btn_refresh = QtWidgets.QPushButton("Làm mới")
        self.btn_refresh.clicked.connect(self.reload)
        tl.addWidget(QtWidgets.QLabel("Nhân viên"))
        tl.addWidget(self.cb_user, 1)
        tl.addStretch(1)
        tl.addWidget(self.btn_refresh)

        grid_card = QtWidgets.QFrame()
        grid_card.setObjectName("Card")
        gl = QtWidgets.QGridLayout(grid_card)
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.container = QtWidgets.QWidget()
        self.flow = QtWidgets.QGridLayout(self.container)
        self.flow.setContentsMargins(12,12,12,12)
        self.flow.setSpacing(12)
        self.scroll.setWidget(self.container)
        gl.addWidget(self.scroll)

        root.addWidget(top)
        root.addWidget(grid_card, 1)

    def reload(self):
        ds = path_dataset()
        self.cb_user.clear()
        users = []
        if os.path.isdir(ds):
            for name in sorted(os.listdir(ds)):
                full = os.path.join(ds, name)
                if os.path.isdir(full):
                    users.append(name)
        self.cb_user.addItems(users)
        self.cb_user.currentTextChanged.connect(self.load_user)
        if users:
            self.load_user(users[0])

    def load_user(self, folder: str):
        # clear current thumbnails
        while self.flow.count():
            item = self.flow.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        ds = path_dataset()
        udir = os.path.join(ds, folder)
        if not os.path.isdir(udir):
            return
        imgs = [f for f in os.listdir(udir) if f.lower().endswith((".jpg",".jpeg",".png",".bmp"))]
        cols = max(1, self.width()//180)
        r=c=0
        for f in imgs:
            path = os.path.join(udir, f)
            card = self._thumb_card(path)
            self.flow.addWidget(card, r, c)
            c += 1
            if c>=cols:
                c=0; r+=1
        self.container.adjustSize()

    def resizeEvent(self, e: QtGui.QResizeEvent):
        super().resizeEvent(e)
        # reload current selection to adapt columns
        txt = self.cb_user.currentText()
        if txt:
            self.load_user(txt)

    def _thumb_card(self, path: str) -> QtWidgets.QWidget:
        w = QtWidgets.QFrame()
        w.setObjectName("Card")
        lay = QtWidgets.QVBoxLayout(w)
        lay.setContentsMargins(8,8,8,8)
        lay.setSpacing(6)
        pix = QtGui.QPixmap(path)
        if not pix.isNull():
            pix = pix.scaled(160, 120, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
        img = QtWidgets.QLabel()
        img.setPixmap(pix)
        img.setAlignment(QtCore.Qt.AlignCenter)
        name = QtWidgets.QLabel(os.path.basename(path))
        name.setWordWrap(True)
        btns = QtWidgets.QHBoxLayout()
        btn_open = QtWidgets.QPushButton("Xem")
        btn_del = QtWidgets.QPushButton("Xóa")
        btn_open.setProperty("secondary", True)
        btn_del.setProperty("secondary", True)
        btn_open.clicked.connect(lambda: self._open_image(path))
        btn_del.clicked.connect(lambda: self._delete_image(path, w))
        btns.addWidget(btn_open)
        btns.addWidget(btn_del)
        lay.addWidget(img)
        lay.addWidget(name)
        lay.addLayout(btns)
        return w

    def _open_image(self, path: str):
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle(os.path.basename(path))
        v = QtWidgets.QVBoxLayout(dlg)
        lbl = QtWidgets.QLabel()
        pix = QtGui.QPixmap(path)
        lbl.setPixmap(pix)
        lbl.setAlignment(QtCore.Qt.AlignCenter)
        v.addWidget(lbl)
        dlg.resize(720, 520)
        dlg.exec_()

    def _delete_image(self, path: str, widget: QtWidgets.QWidget):
        if QtWidgets.QMessageBox.question(self, "Xóa ảnh", f"Xóa ảnh:\n{path}?") != QtWidgets.QMessageBox.Yes:
            return
        try:
            os.remove(path)
            widget.deleteLater()
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Xóa ảnh", str(e))
