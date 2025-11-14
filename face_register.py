import argparse
import cv2
import os
import numpy as np
from PIL import Image as PILImage, ImageDraw, ImageFont
from db import add_employee, init_db, get_setting
from utils import ensure_dirs, path_dataset, sanitize_name
try:
    # Optional for low-light flash overlay
    from PyQt5 import QtWidgets, QtCore
except Exception:
    QtWidgets = None
    QtCore = None


def main():
    parser = argparse.ArgumentParser(description="Register face samples for an employee")
    parser.add_argument("--id", dest="employee_id", required=True, help="Employee ID")
    parser.add_argument("--name", dest="name", required=True, help="Employee name")
    parser.add_argument("--dept", dest="department", default="", help="Department")
    parser.add_argument("--count", dest="count", type=int, default=100, help="Number of samples to capture")
    parser.add_argument("--camera", dest="camera", type=int, default=None, help="Override camera index (optional)")
    args = parser.parse_args()

    ensure_dirs()
    init_db()

    # Thêm/ghi đè thông tin nhân viên
    add_employee(args.employee_id, args.name, args.department)

    # Haarcascade mặc định của OpenCV
    cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    face_cascade = cv2.CascadeClassifier(cascade_path)

    # Thư mục lưu ảnh: dataset/<id>_<name>/
    folder = f"{sanitize_name(args.employee_id)}_{sanitize_name(args.name)}"
    user_dir = os.path.join(path_dataset(), folder)
    os.makedirs(user_dir, exist_ok=True)

    # Camera index: ưu tiên tham số dòng lệnh, nếu không lấy từ cài đặt
    if args.camera is not None:
        cam_index = int(args.camera)
    else:
        cam_idx_str = get_setting("camera_index", "0")
        try:
            cam_index = int(cam_idx_str or 0)
        except ValueError:
            cam_index = 0
    cap = cv2.VideoCapture(cam_index)
    if not cap.isOpened():
        raise RuntimeError(f"Không mở được camera {cam_index}")

    # Setup OpenCV window properties early
    cv2.namedWindow("Register Face", cv2.WINDOW_NORMAL)
    try:
        cv2.setWindowProperty("Register Face", cv2.WND_PROP_TOPMOST, 1)
    except Exception:
        pass
    try:
        cv2.resizeWindow("Register Face", 900, 640)
        cv2.moveWindow("Register Face", 240, 120)
    except Exception:
        pass

    # Warm-up camera to avoid black frames
    for _ in range(10):
        cap.read()

    # Hướng dẫn xoay mặt theo 5 trạng thái để đa dạng dữ liệu
    phases = [
        ("Nhìn thẳng", 0),
        ("Quay trái", -40),
        ("Quay phải", 40),
        ("Ngẩng lên", -30),
        ("Cúi xuống", 30),
    ]
    quota_per_phase = max(1, args.count // len(phases))
    count = 0
    phase_idx = 0

    # ===== Unicode text rendering using Pillow so Vietnamese displays correctly =====
    def _get_font(size: int = 22) -> ImageFont.FreeTypeFont:
        candidates = [
            "segoeui.ttf",
            "tahoma.ttf",
            "arial.ttf",
            "arialuni.ttf",
            "NotoSans-Regular.ttf",
            "DejaVuSans.ttf",
        ]
        font_dirs = []
        win_dir = os.environ.get("WINDIR", r"C:\\Windows")
        font_dirs.append(os.path.join(win_dir, "Fonts"))
        font_dirs.append(os.path.dirname(__file__))
        for d in font_dirs:
            for fn in candidates:
                fp = os.path.join(d, fn)
                if os.path.isfile(fp):
                    try:
                        return ImageFont.truetype(fp, size)
                    except Exception:
                        continue
        return ImageFont.load_default()

    def draw_text_unicode(img_bgr, text: str, xy, color=(255,255,255), size: int = 22):
        pil_img = PILImage.fromarray(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB))
        draw = ImageDraw.Draw(pil_img)
        font = _get_font(size)
        fill = (int(color[2]), int(color[1]), int(color[0]))
        draw.text(xy, text, font=font, fill=fill)
        return cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)

    no_face_frames = 0

    # Prepare optional PyQt flash overlay (full-screen, behind camera)
    qt_app = None
    flash = None
    class FlashWindow:
        def __init__(self):
            self.enabled = False
            self._win = None
            self._anim = None
            self._last_show_ts = 0.0
        def ensure(self):
            if self._win is not None:
                return
            w = QtWidgets.QWidget(None, QtCore.Qt.FramelessWindowHint)
            w.setAttribute(QtCore.Qt.WA_TranslucentBackground, False)
            w.setStyleSheet("background-color:#FFFFEE;")
            screen = QtWidgets.QApplication.primaryScreen()
            geo = screen.geometry() if screen else QtCore.QRect(0,0,1280,800)
            w.setGeometry(geo)
            w.setWindowOpacity(0.0)
            self._win = w
        def _fade(self, target: float, dur: int=150):
            if self._win is None:
                return
            if self._anim is not None:
                self._anim.stop()
            anim = QtCore.QPropertyAnimation(self._win, b"windowOpacity")
            anim.setDuration(max(1,dur))
            anim.setStartValue(self._win.windowOpacity())
            anim.setEndValue(max(0.0, min(1.0, target)))
            anim.start(QtCore.QAbstractAnimation.DeleteWhenStopped)
            self._anim = anim
        def show(self):
            if self._win is None:
                return
            if not self._win.isVisible():
                self._win.showFullScreen()
            self._fade(1.0, 150)
            self._last_show_ts = cv2.getTickCount()/cv2.getTickFrequency()
            self.enabled = True
            try:
                cv2.setWindowProperty("Register Face", cv2.WND_PROP_TOPMOST, 1)
            except Exception:
                pass
        def hide(self):
            if self._win is None:
                return
            self._fade(0.0, 150)
            try:
                QtCore.QTimer.singleShot(180, self._win.hide)
            except Exception:
                self._win.hide()
            self.enabled = False

    if QtWidgets is not None:
        try:
            qt_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["reg_flash"])
            flash = FlashWindow()
            flash.ensure()
        except Exception:
            qt_app = None
            flash = None
    while True:
        ret, frame = cap.read()
        if not ret or frame is None:
            continue

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        # Improve contrast to help detection
        try:
            gray = cv2.equalizeHist(gray)
        except Exception:
            pass
        # Optional low-light flash logic
        try:
            brightness = float(gray.mean())
        except Exception:
            brightness = 128.0
        try:
            flash_cfg = (get_setting("low_light_flash", "1") or "1") == "1"
        except Exception:
            flash_cfg = True
        if flash is not None and flash_cfg:
            try:
                now_s = cv2.getTickCount()/cv2.getTickFrequency()
                if brightness < 60.0 and not flash.enabled:
                    flash.show()
                if flash.enabled and (brightness > 120.0 or (now_s - getattr(flash, "_last_show_ts", now_s)) > 0.6):
                    flash.hide()
            except Exception:
                pass
        elif flash is not None and flash.enabled:
            try:
                flash.hide()
            except Exception:
                pass
        if qt_app is not None:
            try:
                qt_app.processEvents()
            except Exception:
                pass

        # Slightly more permissive detection
        faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4, minSize=(80, 80))

        if len(faces) == 0:
            no_face_frames += 1
        else:
            no_face_frames = 0
            for (x, y, w, h) in faces:
                # Ghi ảnh khuôn mặt
                count += 1
                filepath = os.path.join(user_dir, f"{sanitize_name(args.name)}_{count}.jpg")
                ok = cv2.imwrite(filepath, gray[y:y+h, x:x+w])
                if not ok:
                    print(f"CẢNH BÁO: Không thể lưu ảnh: {filepath}")
                # Vẽ bounding box
                cv2.rectangle(frame, (x, y), (x+w, y+h), (80, 200, 255), 2)

        # Vẽ overlay hướng dẫn như iPhone: vòng tròn và progress arc
        h, w = frame.shape[:2]
        cx, cy = w // 2, h // 2
        radius = min(w, h) // 4
        overlay = frame.copy()
        # Vòng tròn mảnh
        cv2.circle(overlay, (cx, cy), radius, (255, 255, 255), 2)
        # Tiến độ theo pha và số ảnh đã chụp trong pha
        phase_progress = (count % quota_per_phase) / quota_per_phase if quota_per_phase else 1.0
        total_progress = min(1.0, count / float(args.count)) if args.count else 1.0
        # Vẽ cung (progress arc)
        start_angle = -90
        end_angle = int(start_angle + 360 * total_progress)
        cv2.ellipse(overlay, (cx, cy), (radius, radius), 0, start_angle, end_angle, (0, 200, 0), 8)
        # Text hướng dẫn theo pha
        if phase_idx < len(phases):
            instr, deg = phases[phase_idx]
        else:
            instr, deg = ("Hoàn tất", 0)
        # Thanh bán trong để dễ đọc chữ
        cv2.rectangle(overlay, (10, 10), (420, 70), (0, 0, 0), -1)
        overlay = draw_text_unicode(overlay, f"Hướng dẫn: {instr}", (20, 25), color=(255,255,255), size=22)
        # Trộn overlay
        cv2.addWeighted(overlay, 0.35, frame, 0.65, 0, frame)

        # Cảnh báo khi không thấy mặt nhiều khung
        if no_face_frames > 45:
            cv2.rectangle(frame, (10, 80), (900, 120), (0, 0, 0), -1)
            frame = draw_text_unicode(frame, "Không thấy khuôn mặt - vui lòng tiến gần hơn và nhìn rõ vào camera",
                                      (20, 110), color=(0,255,255), size=20)

        cv2.imshow("Register Face", frame)
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

        # Tăng pha khi đạt quota mỗi pha
        if count and quota_per_phase and (count % quota_per_phase == 0):
            phase_idx += 1
        if count >= args.count:
            break

    cap.release()
    cv2.destroyAllWindows()
    if count == 0:
        print("KHONG LUU DUOC ANH NAO - vui long kiem tra anh sang, vi tri mat, va camera")
    else:
        print(f"Đã lưu {count} ảnh cho {args.employee_id} - {args.name}")


if __name__ == "__main__":
    main()
