from PyQt5 import QtCore, QtGui, QtWidgets
import os
import sys
from utils import path_trainer_file, path_dataset

class TrainingPage(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._proc: QtCore.QProcess | None = None
        self._total: int = 0
        self._done: int = 0
        self._t0: float = 0.0
        self._build_ui()
        self.refresh_info()

    def _build_ui(self):
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0,0,0,0)
        root.setSpacing(16)

        # Header card
        head = QtWidgets.QFrame()
        head.setObjectName("Card")
        hl = QtWidgets.QGridLayout(head)
        self.lbl_model = QtWidgets.QLabel("Model: -")
        self.lbl_size = QtWidgets.QLabel("Size: -")
        self.lbl_images = QtWidgets.QLabel("Images: -")
        self.lbl_time = QtWidgets.QLabel("Time: -")
        self.btn_train = QtWidgets.QPushButton("Train (Light)")
        self.btn_train.clicked.connect(self.train)
        hl.addWidget(self.lbl_model, 0, 0)
        hl.addWidget(self.lbl_size, 0, 1)
        hl.addWidget(self.lbl_images, 1, 0)
        hl.addWidget(self.lbl_time, 1, 1)
        hl.addWidget(self.btn_train, 0, 2, 2, 1)

        # Progress card
        prog = QtWidgets.QFrame()
        prog.setObjectName("Card")
        pl = QtWidgets.QVBoxLayout(prog)
        self.bar = QtWidgets.QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.hide()
        self.txt = QtWidgets.QPlainTextEdit()
        self.txt.setReadOnly(True)
        self.txt.setMaximumBlockCount(1000)
        pl.addWidget(QtWidgets.QLabel("Training progress"))
        pl.addWidget(self.bar)
        pl.addWidget(self.txt, 1)

        root.addWidget(head)
        root.addWidget(prog, 1)

    def refresh_info(self):
        model = path_trainer_file()
        self.lbl_model.setText(f"Model: {model}")
        try:
            size = os.path.getsize(model)
            self.lbl_size.setText(f"Size: {size/1024/1024:.1f} MB")
        except Exception:
            self.lbl_size.setText("Size: -")
        # quick dataset stats
        try:
            ds = path_dataset()
            files = 0
            for r,_,fs in os.walk(ds):
                for f in fs:
                    if f.lower().endswith((".jpg",".jpeg",".png",".bmp")):
                        files += 1
            self.lbl_images.setText(f"Images: {files}")
        except Exception:
            self.lbl_images.setText("Images: -")

    def train(self):
        if self._proc and self._proc.state()==QtCore.QProcess.Running:
            return
        self._total = 0
        self._done = 0
        self._t0 = QtCore.QDateTime.currentDateTime().toMSecsSinceEpoch()/1000.0
        self.bar.setValue(0)
        self.bar.show()
        self.txt.clear()
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        script = os.path.join(root, "train_model.py")
        self._proc = QtCore.QProcess(self)
        self._proc.setProgram(sys.executable)
        # light defaults align with train_model.py
        args = [script, "--limit-per-user", "20", "--radius", "1", "--neighbors", "8", "--grid-x", "4", "--grid-y", "4", "--face-size", "150"]
        self._proc.setArguments(args)
        self._proc.setWorkingDirectory(root)
        env = QtCore.QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONIOENCODING","utf-8")
        self._proc.setProcessEnvironment(env)
        self._proc.readyReadStandardOutput.connect(self._on_out)
        self._proc.readyReadStandardError.connect(self._on_out)
        self._proc.finished.connect(self._on_finish)
        self._proc.start()

    def _on_out(self):
        if not self._proc: return
        out = bytes(self._proc.readAllStandardOutput()).decode("utf-8", "ignore")
        err = bytes(self._proc.readAllStandardError()).decode("utf-8", "ignore")
        if out:
            self.txt.appendPlainText(out.rstrip())
            for line in out.splitlines():
                line = line.strip()
                if line.startswith("PROGRESS "):
                    try:
                        part = line.split()[1]
                        k, n = part.split("/")
                        self._done = int(k)
                        self._total = max(self._total, int(n))
                        if self._total > 0:
                            pct = int(self._done * 100 / self._total)
                            self.bar.setRange(0, 100)
                            self.bar.setValue(min(100, max(0, pct)))
                            # ETA
                            now = QtCore.QDateTime.currentDateTime().toMSecsSinceEpoch()/1000.0
                            elapsed = max(0.001, now - (self._t0 or now))
                            rate = self._done / elapsed if elapsed > 0 else 0
                            remain = (self._total - self._done) / rate if rate > 0 else 0
                            def fmt(sec: float):
                                m = int(sec // 60); s = int(sec % 60)
                                return f"{m:02d}:{s:02d}"
                            self.lbl_time.setText(f"Elapsed {fmt(elapsed)} | ETA {fmt(remain)}")
                    except Exception:
                        pass
                elif line.startswith("START_TRAIN"):
                    self._t0 = QtCore.QDateTime.currentDateTime().toMSecsSinceEpoch()/1000.0
                elif line.startswith("END_TRAIN"):
                    if self._total:
                        self.bar.setValue(100)
                        now = QtCore.QDateTime.currentDateTime().toMSecsSinceEpoch()/1000.0
                        elapsed = max(0.0, now - (self._t0 or now))
                        m = int(elapsed // 60); s = int(elapsed % 60)
                        self.lbl_time.setText(f"Completed in {m:02d}:{s:02d}")
        if err:
            self.txt.appendPlainText(err.rstrip())

    def _on_finish(self):
        self.bar.hide()
        self.refresh_info()
