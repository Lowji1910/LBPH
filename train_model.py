import cv2
import numpy as np
import os
import json
import argparse
import sys
import time
from PIL import Image
from typing import Dict, Tuple, List
from utils import path_dataset, path_trainer_dir, path_trainer_file, path_users_json, ensure_dirs

ensure_dirs()
dataset_path = path_dataset()
trainer_dir = path_trainer_dir()
trainer_file = path_trainer_file()
users_file = path_users_json()

# Tham số LBPH nhẹ mặc định để giảm kích thước model
DEFAULT_RADIUS = 1
DEFAULT_NEIGHBORS = 8
DEFAULT_GRID_X = 4
DEFAULT_GRID_Y = 4
# Sử dụng haarcascade đi kèm OpenCV để tránh lỗi thiếu file local
cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
face_cascade = cv2.CascadeClassifier(cascade_path)

# Tham số dòng lệnh: cho phép giới hạn số ảnh mỗi người để train nhanh hơn
parser = argparse.ArgumentParser(description="Train LBPH face recognizer")
parser.add_argument("--limit-per-user", type=int, default=None,
                    help="Giới hạn tối đa số ảnh sử dụng cho mỗi người (ngẫu nhiên)")
parser.add_argument("--radius", type=int, default=DEFAULT_RADIUS, help="LBPH radius (mặc định 1)")
parser.add_argument("--neighbors", type=int, default=DEFAULT_NEIGHBORS, help="LBPH neighbors (mặc định 8)")
parser.add_argument("--grid-x", type=int, default=DEFAULT_GRID_X, help="LBPH grid_x (mặc định 4)")
parser.add_argument("--grid-y", type=int, default=DEFAULT_GRID_Y, help="LBPH grid_y (mặc định 4)")
parser.add_argument("--face-size", type=int, default=150, help="Kích thước chuẩn ảnh khuôn mặt vuông (mặc định 150)")
args = parser.parse_args()

def parse_employee_folder(folder_name: str) -> Tuple[str, str]:
    """Từ tên thư mục dạng '<employee_id>_<name>' tách ra (employee_id, name)."""
    if "_" in folder_name:
        emp_id, name = folder_name.split("_", 1)
        return emp_id.strip(), name.strip()
    # Nếu không theo chuẩn, dùng nguyên tên làm id và name
    return folder_name.strip(), folder_name.strip()


def collect_dataset(dataset_root) -> Tuple[List[np.ndarray], List[int], Dict[int, str]]:
    """
    Duyệt cấu trúc dataset/<user_name>/*.jpg và ánh xạ user_name -> user_id.
    Trả về (faces, ids, id_to_name)
    """
    if not os.path.isdir(dataset_root):
        raise FileNotFoundError(f"Không tìm thấy thư mục dataset: {dataset_root}")

    # Duyệt thư mục người dùng và ánh xạ employee_id -> nhãn số (label)
    folders = [d for d in os.listdir(dataset_root) if os.path.isdir(os.path.join(dataset_root, d))]
    # Đảm bảo thứ tự ổn định theo employee_id
    parsed = []
    for d in folders:
        emp_id, name = parse_employee_folder(d)
        parsed.append((emp_id, name, d))
    parsed.sort(key=lambda x: x[0])

    emp_to_label: Dict[str, int] = {emp_id: idx for idx, (emp_id, _, _) in enumerate(parsed, start=1)}
    label_to_emp: Dict[int, str] = {label: emp_id for emp_id, label in zip(emp_to_label.keys(), emp_to_label.values())}

    faces, ids = [], []
    supported_exts = {".jpg", ".jpeg", ".png", ".bmp"}
    FACE_SIZE = (args.face_size, args.face_size)
    # Chuẩn bị CLAHE để tăng tương phản ổn định giữa các ảnh
    try:
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    except Exception:
        clahe = None

    # RNG cố định để lấy mẫu ngẫu nhiên ổn định giữa các lần train
    rng = np.random.default_rng(42)
    # Tính tổng số file sẽ xử lý (sau khi áp dụng limit-per-user)
    total_files = 0
    for emp_id, name, folder in parsed:
        user_dir = os.path.join(dataset_root, folder)
        all_files = []
        for fname in os.listdir(user_dir):
            fpath = os.path.join(user_dir, fname)
            _, ext = os.path.splitext(fname.lower())
            if ext in supported_exts and os.path.isfile(fpath):
                all_files.append(fpath)
        if args.limit_per_user is not None and args.limit_per_user > 0 and len(all_files) > args.limit_per_user:
            total_files += args.limit_per_user
        else:
            total_files += len(all_files)

    processed = 0
    t0 = time.time()
    for emp_id, name, folder in parsed:
        user_dir = os.path.join(dataset_root, folder)
        # Lọc danh sách file ảnh hợp lệ
        all_files = []
        for fname in os.listdir(user_dir):
            fpath = os.path.join(user_dir, fname)
            _, ext = os.path.splitext(fname.lower())
            if ext in supported_exts and os.path.isfile(fpath):
                all_files.append(fpath)
        # Giới hạn số ảnh mỗi người nếu được yêu cầu
        if args.limit_per_user is not None and args.limit_per_user > 0:
            if len(all_files) > args.limit_per_user:
                idxs = rng.choice(len(all_files), size=args.limit_per_user, replace=False)
                all_files = [all_files[i] for i in sorted(idxs.tolist())]

        for fpath in all_files:

            # Đọc ảnh xám
            try:
                gray_img = Image.open(fpath).convert('L')
            except Exception:
                continue
            img_numpy = np.array(gray_img, 'uint8')
            # Tiền xử lý: CLAHE nếu có
            if clahe is not None:
                try:
                    img_numpy = clahe.apply(img_numpy)
                except Exception:
                    pass

            # Tùy chọn: phát hiện khuôn mặt và cắt ROI nếu có, nếu không dùng toàn ảnh
            detected = face_cascade.detectMultiScale(img_numpy, scaleFactor=1.2, minNeighbors=5)
            if len(detected) > 0:
                for (x, y, w, h) in detected:
                    roi = img_numpy[y:y+h, x:x+w]
                    # Chuẩn kích thước để nhất quán với suy luận
                    try:
                        roi = cv2.resize(roi, FACE_SIZE, interpolation=cv2.INTER_AREA)
                    except Exception:
                        pass
                    faces.append(roi)
                    ids.append(emp_to_label[emp_id])
            else:
                # Không phát hiện được mặt: vẫn dùng toàn ảnh nhưng resize cho nhất quán
                try:
                    roi = cv2.resize(img_numpy, FACE_SIZE, interpolation=cv2.INTER_AREA)
                except Exception:
                    roi = img_numpy
                faces.append(roi)
                ids.append(emp_to_label[emp_id])

            # Progress output
            processed += 1
            try:
                print(f"PROGRESS {processed}/{total_files}")
                sys.stdout.flush()
            except Exception:
                pass

    if not faces:
        raise RuntimeError("Không thu thập được dữ liệu khuôn mặt nào từ dataset. Hãy kiểm tra đường dẫn và ảnh.")

    return faces, ids, label_to_emp

recognizer = cv2.face.LBPHFaceRecognizer_create(radius=args.radius, neighbors=args.neighbors, grid_x=args.grid_x, grid_y=args.grid_y)
faces, ids, label_to_emp = collect_dataset(dataset_path)
print(f"START_TRAIN {time.strftime('%Y-%m-%d %H:%M:%S')}")
recognizer.train(faces, np.array(ids))
recognizer.save(trainer_file)

# Lưu ánh xạ id -> name để dùng khi nhận diện
with open(users_file, "w", encoding="utf-8") as f:
    json.dump({str(k): v for k, v in label_to_emp.items()}, f, ensure_ascii=False, indent=2)

try:
    out_size = os.path.getsize(trainer_file)
except Exception:
    out_size = -1
print(f"END_TRAIN {time.strftime('%Y-%m-%d %H:%M:%S')}")
print(f"Training completed. Samples: {len(faces)} | Labels: {len(set(ids))} | Model: {trainer_file} ({out_size/1024/1024:.1f} MB) | users.json updated.")
