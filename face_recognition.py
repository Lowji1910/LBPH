import cv2
import os
import json
import signal
import sys
from PIL import Image as PILImage, ImageDraw, ImageFont
import numpy as np
import argparse
import time
import threading
from datetime import datetime
from typing import Optional
from db import record_attendance, get_employee, init_db, get_setting
from utils import ensure_dirs
try:
    # Optional: used for soft screen flash in low light
    from PyQt5 import QtWidgets, QtCore
except Exception:
    QtWidgets = None
    QtCore = None

parser = argparse.ArgumentParser(description="Face recognition attendance one-shot")
parser.add_argument("--mode", choices=["CHECKIN", "CHECKOUT", "AUTO"], default="AUTO", help="Recognition mode")
parser.add_argument("--duration", type=int, default=4, help="Duration to keep camera open (seconds)")
parser.add_argument("--camera", type=int, default=None, help="Override camera index (optional)")
parser.add_argument("--no-window", action="store_true", help="Run without opening any GUI window")
parser.add_argument("--init-only", action="store_true", help="Only initialize model and exit")
parser.add_argument("--frames", type=int, default=None, help="Process at most N frames then exit (headless-friendly)")
args = parser.parse_args()

# Bảo đảm stdout/stderr dùng UTF-8 để tránh lỗi cp1252 khi in tên có dấu (Windows)
try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

base_dir = os.path.dirname(os.path.abspath(__file__))
# Dùng haarcascade đi kèm OpenCV để chắc chắn tồn tại
cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
face_cascade = cv2.CascadeClassifier(cascade_path)
# Thêm cascade cho mặt nghiêng (profile) để nhận diện khi không nhìn thẳng
profile_path = cv2.data.haarcascades + "haarcascade_profileface.xml"
profile_cascade = cv2.CascadeClassifier(profile_path)
trainer_path = os.path.join(base_dir, "trainer", "trainer.yml")
users_file = os.path.join(base_dir, "users.json")
FACE_SIZE = (200, 200)
try:
    CLAHE = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8,8))
except Exception:
    CLAHE = None

def _apply_rounded_corners(img, radius: int = 12):
    try:
        h, w = img.shape[:2]
        # Background color according to theme
        try:
            theme = (get_setting("theme", "Light") or "Light").strip().lower()
        except Exception:
            theme = "light"
        bg = (15,23,42) if theme == "dark" else (240,240,240)  # BGR
        mask = np.zeros((h, w), dtype=np.uint8)
        # Draw rounded rectangle on mask
        cv2.rectangle(mask, (radius, 0), (w-radius, h), 255, -1)
        cv2.rectangle(mask, (0, radius), (w, h-radius), 255, -1)
        cv2.circle(mask, (radius, radius), radius, 255, -1)
        cv2.circle(mask, (w-radius, radius), radius, 255, -1)
        cv2.circle(mask, (radius, h-radius), radius, 255, -1)
        cv2.circle(mask, (w-radius, h-radius), radius, 255, -1)
        out = img.copy()
        # Paint outside with bg color
        out[mask==0] = bg
        return out
    except Exception:
        return img

def _nms_boxes(boxes, iou_thr: float = 0.4):
    if not boxes:
        return []
    boxes_np = np.array(boxes, dtype=np.float32)
    areas = boxes_np[:,2] * boxes_np[:,3]
    order = np.argsort(-areas)
    keep = []
    while order.size > 0:
        i = int(order[0])
        keep.append(i)
        xx1 = np.maximum(boxes_np[i,0], boxes_np[order[1:],0])
        yy1 = np.maximum(boxes_np[i,1], boxes_np[order[1:],1])
        xx2 = np.minimum(boxes_np[i,0] + boxes_np[i,2], boxes_np[order[1:],0] + boxes_np[order[1:],2])
        yy2 = np.minimum(boxes_np[i,1] + boxes_np[i,3], boxes_np[order[1:],1] + boxes_np[order[1:],3])
        w = np.maximum(0.0, xx2 - xx1)
        h = np.maximum(0.0, yy2 - yy1)
        inter = w * h
        union = areas[i] + areas[order[1:]] - inter
        iou = np.where(union > 0, inter / union, 0.0)
        inds = np.where(iou <= iou_thr)[0]
        order = order[inds + 1]
    return [tuple(map(int, boxes_np[idx])) for idx in keep]

# ===== Soft screen flash overlay (optional, requires PyQt5) =====
class FlashWindow:
    def __init__(self):
        self.enabled = False
        self._win = None
        self._anim = None
        self._last_show_ts = 0.0
        self._size_px = 0

    def ensure_window(self):
        if self._win is not None:
            return
        # No WindowStaysOnTopHint to keep it below the OpenCV (topmost) window
        w = QtWidgets.QWidget(None, QtCore.Qt.FramelessWindowHint)
        w.setAttribute(QtCore.Qt.WA_TranslucentBackground, False)
        # Warm white to reduce glare
        w.setStyleSheet("background-color: #FFFFEE;")
        # Fullscreen geometry on primary screen
        screen = QtWidgets.QApplication.primaryScreen()
        geo = screen.geometry() if screen else QtCore.QRect(0,0,1280,800)
        w.setGeometry(geo)
        w.setWindowOpacity(0.0)
        self._win = w

    def fade_to(self, target_opacity: float, duration_ms: int = 150):
        if self._win is None:
            return
        if self._anim is not None:
            self._anim.stop()
        anim = QtCore.QPropertyAnimation(self._win, b"windowOpacity")
        anim.setDuration(max(1, duration_ms))
        anim.setStartValue(self._win.windowOpacity())
        anim.setEndValue(max(0.0, min(1.0, target_opacity)))
        anim.start(QtCore.QAbstractAnimation.DeleteWhenStopped)
        self._anim = anim

    def show_flash(self):
        if self._win is None:
            return
        if not self._win.isVisible():
            # Cover entire screen for maximum effect
            self._win.showFullScreen()
        self.fade_to(1.0, 150)
        self._last_show_ts = time.time()
        self.enabled = True
        # Ensure camera preview stays on top of the flash
        try:
            cv2.setWindowProperty("Face Recognition", cv2.WND_PROP_TOPMOST, 1)
        except Exception:
            pass

    def hide_flash(self):
        if self._win is None:
            return
        self.fade_to(0.0, 150)
        # Delay hide slightly to let fade finish
        QtCore.QTimer.singleShot(180, self._win.hide)
        self.enabled = False

ensure_dirs()
init_db()

# Chế độ pre-warm: chỉ nạp model rồi thoát
if '--init-only' in sys.argv or (hasattr(args, 'init_only') and args.init_only):
    try:
        _ = cv2.__version__  # ensure cv2 loaded
        # Gọi trực tiếp _init_recognizer để nạp model
        # Tạo tạm recognizer theo cùng logic
        def _direct_init():
            # Guard model size first
            if os.path.isfile(trainer_path):
                sz = os.path.getsize(trainer_path)
                if sz > 500 * 1024 * 1024:
                    raise RuntimeError(f"Model quá lớn ({sz/1024/1024:.1f} MB).")
            try:
                obj = cv2.face.LBPHFaceRecognizer_create()
            except AttributeError:
                obj = cv2.face.LBPHFaceRecognizer.create()
            if not os.path.isfile(trainer_path) or os.path.getsize(trainer_path) == 0:
                raise FileNotFoundError("trainer.yml missing or empty")
            obj.read(trainer_path)
        _direct_init()
        print("MODEL_READY")
        sys.exit(0)
    except Exception as e:
        print(f"MODEL_INIT_ERROR: {e}")
        sys.exit(1)

recognizer = None
_loading_model = False
_init_error_msg = None
def _init_recognizer():
    global recognizer
    if recognizer is not None:
        return
    # Guard model size to avoid freezing on huge files
    try:
        if os.path.isfile(trainer_path):
            sz = os.path.getsize(trainer_path)
            if sz > 500 * 1024 * 1024:
                raise RuntimeError(
                    f"Model quá lớn ({sz/1024/1024:.1f} MB). Hãy huấn luyện lại với tham số nhẹ (Settings/Training)."
                )
    except Exception as _e:
        # If stat fails, continue; actual read will raise later if needed
        pass
    try:
        recognizer_obj = cv2.face.LBPHFaceRecognizer_create()
    except AttributeError:
        try:
            recognizer_obj = cv2.face.LBPHFaceRecognizer.create()
        except Exception as e:
            raise RuntimeError(
                "Thiếu module 'cv2.face'. Hãy cài đặt gói opencv-contrib-python (phiên bản tương thích) trong đúng môi trường đang chạy.\n"
                "Ví dụ: pip uninstall -y opencv-python opencv-contrib-python && pip install opencv-contrib-python==4.8.0.76"
            ) from e
    if not os.path.isfile(trainer_path) or os.path.getsize(trainer_path) == 0:
        raise FileNotFoundError(
            "Model 'trainer/trainer.yml' không tồn tại hoặc rỗng. Hãy chạy 'python train_model.py' để huấn luyện trước."
        )
    try:
        recognizer_obj.read(trainer_path)
    except Exception as e:
        raise RuntimeError(
            "Không thể nạp model từ 'trainer/trainer.yml'. File có thể hỏng hoặc không đúng định dạng. "
            "Hãy chạy lại huấn luyện: 'python train_model.py --limit-per-user 15' để tạo model mới.\n"
            f"Chi tiết: {e}"
        )
    recognizer = recognizer_obj
    return True

def _init_recognizer_bg():
    global _loading_model, _init_error_msg
    try:
        _init_recognizer()
    except Exception as e:
        _init_error_msg = str(e)
    finally:
        _loading_model = False

if not os.path.isfile(users_file) or os.path.getsize(users_file) == 0:
    raise FileNotFoundError(
        "Không tìm thấy 'users.json' hoặc file rỗng. Hãy chạy 'train_model.py' để tạo."
    )
with open(users_file, "r", encoding="utf-8") as f:
    label_to_empid = json.load(f)  # {label(str): employee_id(str)}

# Log trong phiên để giảm spam overlay, nhưng chấm công vẫn ghi qua DB mỗi lần hợp lệ
seen_labels = set()
consecutive_hits = {}
# Ngưỡng LBPH: conf càng nhỏ càng tốt. Cho phép cấu hình qua settings (mặc định 55 chặt hơn)
try:
    thr_cfg = get_setting("lbph_threshold", "55")
    LBPH_THRESHOLD = int(thr_cfg) if thr_cfg is not None else 55
except Exception:
    LBPH_THRESHOLD = 55
# Số khung liên tiếp phải đúng ID trước khi chấp nhận
try:
    min_hits_cfg = get_setting("min_consecutive_hits", "4")
    MIN_CONSECUTIVE_HITS = int(min_hits_cfg) if min_hits_cfg is not None else 4
except Exception:
    MIN_CONSECUTIVE_HITS = 4

if args.camera is not None:
    cam_index = int(args.camera)
else:
    camera_idx_str: Optional[str] = get_setting("camera_index", "0")
    try:
        cam_index = int(camera_idx_str) if camera_idx_str is not None else 0
    except ValueError:
        cam_index = 0

# Thử backend DirectShow trước trên Windows để ổn định hơn
cap = None
try:
    cap = cv2.VideoCapture(cam_index, cv2.CAP_DSHOW)
    if cap is not None and cap.isOpened():
        print(f"INFO Using CAP_DSHOW backend on camera {cam_index}")
    else:
        if cap is not None:
            cap.release()
        cap = cv2.VideoCapture(cam_index)
        if cap is not None and cap.isOpened():
            print(f"INFO Using default backend on camera {cam_index}")
except Exception:
    # Fallback cuối cùng
    try:
        if cap is not None:
            cap.release()
    except Exception:
        pass
    cap = cv2.VideoCapture(cam_index)

if cap is None or not cap.isOpened():
    raise RuntimeError(f"Không mở được camera {cam_index}. Hãy kiểm tra thiết bị hoặc quyền truy cập camera.")

# Cho phép dừng an toàn bằng tín hiệu
running = True

def _handle_signal(signum, frame):
    # Đặt cờ để thoát vòng lặp và dọn dẹp
    global running
    running = False

try:
    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)
except Exception:
    pass

if not args.no_window:
    cv2.namedWindow("Face Recognition", cv2.WINDOW_NORMAL)
    try:
        # Đặt cửa sổ nổi trên cùng và kích thước mặc định để tránh bị che
        cv2.setWindowProperty("Face Recognition", cv2.WND_PROP_TOPMOST, 1)
    except Exception:
        pass
    try:
        cv2.resizeWindow("Face Recognition", 900, 640)
        # Di chuyển sang phải để không che UI chính
        cv2.moveWindow("Face Recognition", 200, 120)
    except Exception:
        pass

# Optional: prepare PyQt application for flash overlay
qt_app = None
flash = None
if not args.no_window and QtWidgets is not None:
    try:
        qt_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["face_flash"])
        flash = FlashWindow()
        flash.ensure_window()
    except Exception:
        qt_app = None
        flash = None

# ===== Unicode text rendering using Pillow so Vietnamese displays correctly =====
def _get_font(size: int = 22) -> ImageFont.FreeTypeFont:
    # Try common Windows fonts that support Vietnamese
    candidates = [
        "segoeui.ttf",      # Segoe UI
        "tahoma.ttf",       # Tahoma
        "arial.ttf",        # Arial
        "arialuni.ttf",     # Arial Unicode (if installed)
        "NotoSans-Regular.ttf",
        "DejaVuSans.ttf",
    ]
    font_dirs = []
    win_dir = os.environ.get("WINDIR", r"C:\\Windows")
    font_dirs.append(os.path.join(win_dir, "Fonts"))
    font_dirs.append(base_dir)  # fallback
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
    # Convert BGR (cv2) to RGB (PIL)
    pil_img = PILImage.fromarray(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(pil_img)
    font = _get_font(size)
    # Convert BGR color to RGB for PIL fill
    fill = (int(color[2]), int(color[1]), int(color[0]))
    draw.text(xy, text, font=font, fill=fill)
    # Back to BGR
    return cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)

# Thiết lập camera để tăng tốc khởi động và giảm độ trễ
try:
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    cap.set(cv2.CAP_PROP_FPS, 30)
    # Một số backend hỗ trợ giảm buffer để giảm trễ
    if hasattr(cv2, 'CAP_PROP_BUFFERSIZE'):
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
except Exception:
    pass

# Warm-up ngắn để tránh nháy khung đen (giảm thời gian khởi động)
for _ in range(2):
    cap.read()

start_time = time.time()
recognized_once = False
event_mode = args.mode if args.mode != "AUTO" else None  # "CHECKIN" | "CHECKOUT" | None
frame_budget = args.frames if args.frames is not None and args.frames > 0 else None
_last_ts = time.time()
_fps = 0.0
while running:
    ret, frame = cap.read()
    if not ret or frame is None or (isinstance(frame, np.ndarray) and frame.size == 0):
        print("Cảnh báo: Không đọc được khung hình từ camera.")
        time.sleep(0.02)
        continue
    # Áp dụng lật camera nếu người dùng bật trong Settings
    try:
        mirror_on = (get_setting("camera_mirror", "0") or "0") == "1"
    except Exception:
        mirror_on = False
    if mirror_on:
        frame = cv2.flip(frame, 1)
    # Low-light detection and soft flash control (run early, independent of recognizer state)
    try:
        gray_luma = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        brightness = float(gray_luma.mean())
    except Exception:
        brightness = 128.0
    # Check user setting to allow/disable low-light flash
    try:
        flash_cfg = (get_setting("low_light_flash", "1") or "1") == "1"
    except Exception:
        flash_cfg = True
    if flash is not None and flash_cfg:
        try:
            if brightness < 60.0 and not flash.enabled:
                flash.show_flash()
            # Auto-hide when bright enough or after ~600ms
            if flash.enabled and (brightness > 120.0 or (time.time() - flash._last_show_ts) > 0.6):
                flash.hide_flash()
        except Exception:
            pass
    elif flash is not None and flash.enabled:
        # Force hide if user disabled
        try:
            flash.hide_flash()
        except Exception:
            pass
    # Pump Qt events for smooth fade anim
    if qt_app is not None:
        try:
            qt_app.processEvents()
        except Exception:
            pass
    # Hiển thị cửa sổ sớm và khởi tạo model lần đầu ở nền
    if recognizer is None:
        # Nếu có lỗi khi init ở nền, hiển thị và thoát
        if _init_error_msg:
            if not args.no_window:
                preview = frame.copy()
                overlay = preview.copy()
                cv2.rectangle(overlay, (10, 10), (780, 80), (0, 0, 0), -1)
                cv2.addWeighted(overlay, 0.55, preview, 0.45, 0, preview)
                preview = draw_text_unicode(preview, "Lỗi tải model: xem log console", (20, 70-22), color=(0,0,255), size=22)
                try:
                    cv2.imshow("Face Recognition", preview)
                    cv2.waitKey(500)
                except Exception:
                    pass
            print(_init_error_msg)
            running = False
            break
        # Chưa có lỗi: nếu chưa khởi động luồng nạp model thì khởi động
        if not _loading_model:
            _loading_model = True
            threading.Thread(target=_init_recognizer_bg, daemon=True).start()
        # Trong lúc chờ model, vẫn chạy phát hiện để hiển thị khung mặt
        gray_tmp = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        try:
            gray_tmp = CLAHE.apply(gray_tmp) if CLAHE is not None else cv2.equalizeHist(gray_tmp)
        except Exception:
            pass
        scale = 0.6
        small = cv2.resize(gray_tmp, (int(gray_tmp.shape[1]*scale), int(gray_tmp.shape[0]*scale)), interpolation=cv2.INTER_LINEAR)
        inv = 1.0/scale
        faces_all = []
        faces_f = face_cascade.detectMultiScale(small, scaleFactor=1.2, minNeighbors=4, minSize=(int(80*scale), int(80*scale)))
        faces_all.extend([(int(x*inv), int(y*inv), int(w*inv), int(h*inv)) for (x, y, w, h) in faces_f])
        if not faces_all:
            faces_p_left = profile_cascade.detectMultiScale(small, scaleFactor=1.18, minNeighbors=3, minSize=(int(80*scale), int(80*scale)))
            faces_all.extend([(int(x*inv), int(y*inv), int(w*inv), int(h*inv)) for (x, y, w, h) in faces_p_left])
        faces_all = _nms_boxes(faces_all, 0.4)
        preview = frame.copy()
        for (x,y,w,h) in faces_all:
            cv2.rectangle(preview, (x,y), (x+w,y+h), (200,200,0), 2)
        overlay = preview.copy()
        cv2.rectangle(overlay, (10, 10), (420, 60), (0, 0, 0), -1)
        cv2.addWeighted(overlay, 0.45, preview, 0.55, 0, preview)
        preview = draw_text_unicode(preview, "Đang tải model nhận diện…", (20, 45-18), color=(255,255,255), size=22)
        try:
            cv2.imshow("Face Recognition", preview)
            cv2.waitKey(1)
        except Exception:
            pass
        # Tiếp tục vòng để giữ UI mượt cho tới khi model sẵn sàng
        continue
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    # Cải thiện ánh sáng để ổn định hơn (dùng CLAHE toàn cục nếu có)
    try:
        if CLAHE is not None:
            gray = CLAHE.apply(gray)
        else:
            gray = cv2.equalizeHist(gray)
    except Exception:
        pass
    faces_all = []
    # Phát hiện trên ảnh giảm kích thước để tăng tốc
    scale = 0.6
    small = cv2.resize(gray, (int(gray.shape[1]*scale), int(gray.shape[0]*scale)), interpolation=cv2.INTER_LINEAR)
    inv = 1.0/scale
    # 1) Frontal trước tiên với tham số nhanh hơn
    faces_f = face_cascade.detectMultiScale(small, scaleFactor=1.2, minNeighbors=4, minSize=(int(80*scale), int(80*scale)))
    faces_all.extend([(int(x*inv), int(y*inv), int(w*inv), int(h*inv)) for (x, y, w, h) in faces_f])
    # 2) Chỉ chạy profile nếu frontal không có kết quả
    if not faces_all:
        faces_p_left = profile_cascade.detectMultiScale(small, scaleFactor=1.18, minNeighbors=3, minSize=(int(80*scale), int(80*scale)))
        faces_all.extend([(int(x*inv), int(y*inv), int(w*inv), int(h*inv)) for (x, y, w, h) in faces_p_left])
        flipped_small = cv2.flip(small, 1)
        faces_p_right = profile_cascade.detectMultiScale(flipped_small, scaleFactor=1.18, minNeighbors=3, minSize=(int(80*scale), int(80*scale)))
        h_s, w_s = small.shape[:2]
        for (x, y, w, h) in faces_p_right:
            x_orig_s = w_s - x - w
            faces_all.append((int(x_orig_s*inv), int(y*inv), int(w*inv), int(h*inv)))

    faces_all = _nms_boxes(faces_all, 0.4)

    now = time.time()
    dt = max(1e-3, now - _last_ts)
    _fps = 0.9 * _fps + 0.1 * (1.0 / dt)
    _last_ts = now
    for (x,y,w,h) in faces_all:
        roi = gray[y:y+h, x:x+w]
        # Đồng bộ tiền xử lý với lúc train: CLAHE + resize
        try:
            if CLAHE is not None:
                roi = CLAHE.apply(roi)
        except Exception:
            pass
        try:
            roi = cv2.resize(roi, FACE_SIZE, interpolation=cv2.INTER_AREA)
        except Exception:
            pass
        id_pred, conf = recognizer.predict(roi)
        if conf < LBPH_THRESHOLD:
            # Tăng bộ đếm cho ID dự đoán
            consecutive_hits[id_pred] = consecutive_hits.get(id_pred, 0) + 1
            emp_id = label_to_empid.get(str(id_pred))
            display_name = emp_id
            emp = get_employee(emp_id) if emp_id else None
            if emp is not None:
                display_name = emp["name"]
            label = f"{display_name} ({conf:.0f}) {consecutive_hits[id_pred]}/{MIN_CONSECUTIVE_HITS}"
            # Chỉ chấp nhận khi đạt đủ số khung liên tiếp
            if emp_id and not recognized_once and consecutive_hits[id_pred] >= MIN_CONSECUTIVE_HITS:
                # Reset các ID khác để tránh giữ bộ đếm cũ
                consecutive_hits.clear()
                consecutive_hits[id_pred] = MIN_CONSECUTIVE_HITS
                # Ghi theo chế độ
                if event_mode == "CHECKIN":
                    from db import record_check_in
                    d, cin, cout = record_check_in(emp_id)
                    print(f"ATTENDANCE {emp_id} {display_name} {d} IN={cin or ''} OUT={cout or ''} EVENT=CHECKIN")
                elif event_mode == "CHECKOUT":
                    from db import record_check_out
                    d, cin, cout = record_check_out(emp_id)
                    print(f"ATTENDANCE {emp_id} {display_name} {d} IN={cin or ''} OUT={cout or ''} EVENT=CHECKOUT")
                else:
                    # Fallback tự động
                    from db import record_attendance as ra
                    d, cin, cout = ra(emp_id)
                    evt = "CHECKIN" if cin and not cout else ("CHECKOUT" if cout else "REC")
                    print(f"ATTENDANCE {emp_id} {display_name} {d} IN={cin or ''} OUT={cout or ''} EVENT={evt}")
                recognized_once = True
            seen_labels.add(id_pred)
        else:
            label = f"Unknown ({conf:.0f})"
            # Giảm dần hoặc reset bộ đếm nếu dự đoán kém tự tin
            consecutive_hits.clear()

        frame = draw_text_unicode(frame, label, (x+5, max(20, y-10)), color=(0,255,0), size=22)
        cv2.rectangle(frame, (x,y), (x+w,y+h), (255,0,0), 2)
        try:
            thr = LBPH_THRESHOLD
        except Exception:
            thr = 55
        low = thr
        mid = thr + 20
        if conf < low:
            bar_color = (0,200,0)
        elif conf < mid:
            bar_color = (0,200,200)
        else:
            bar_color = (0,0,255)
        bx, by = x, y+h+6
        bw, bh = w, 8
        cv2.rectangle(frame, (bx, by), (bx+bw, by+bh), (60,60,60), 1)
        frac = max(0.0, min(1.0, (mid - min(conf, mid)) / float(max(1, mid - 0))))
        fill_w = int(bw * frac)
        cv2.rectangle(frame, (bx+1, by+1), (bx+1+fill_w, by+bh-1), bar_color, -1)

    # Draw countdown overlay and show (skip in headless)
    if not args.no_window:
        remaining = max(0, int(round(args.duration - (time.time() - start_time)))) if 'args' in globals() else 0
        overlay = frame.copy()
        cv2.rectangle(overlay, (10, 10), (220, 60), (0, 0, 0), -1)
        cv2.addWeighted(overlay, 0.4, frame, 0.6, 0, frame)
        msg = f"{event_mode or 'AUTO'} {remaining}s"
        frame = draw_text_unicode(frame, msg, (20, 45-20), color=(255,255,255), size=22)
        fps_txt = f"{_fps:.1f} FPS"
        frame = draw_text_unicode(frame, fps_txt, (frame.shape[1]-120, 20), color=(255,255,255), size=20)

        try:
            frame_show = _apply_rounded_corners(frame, 12)
            cv2.imshow("Face Recognition", frame_show)
        except Exception as e:
            print(f"ERROR imshow failed: {e}")
            running = False
            break
        if cv2.waitKey(1) == 27:  # ESC
            running = False

    # Headless budget: stop after N frames if provided
    if frame_budget is not None:
        frame_budget -= 1
        if frame_budget <= 0:
            running = False

    # Auto stop by duration when windowed
    if not args.no_window and (time.time() - start_time) >= args.duration:
        running = False

    # Stop sau khi hết thời lượng; nếu đã nhận một lần thì chỉ ghi 1 lần nhưng vẫn giữ cửa sổ tới hết thời lượng
    if 'args' in globals():
        if time.time() - start_time >= args.duration:
            running = False

# Dọn dẹp tài nguyên
try:
    cap.release()
except Exception:
    pass
try:
    cv2.destroyAllWindows()
except Exception:
    pass

