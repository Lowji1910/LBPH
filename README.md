# FaceRecognition (Face Attendance System)

Hướng dẫn thiết lập môi trường và chạy ứng dụng GUI (PyQt5) cho hệ thống điểm danh bằng khuôn mặt.

## Yêu cầu
- Python 3.11 hoặc 3.13 (khuyến nghị dùng 3.11 để tương thích tốt với các package)
- Windows (đã thử trên Windows)

## Thiết lập nhanh (khuyến nghị dùng virtual environment)

1) Tạo virtual environment trong thư mục dự án
```powershell
# Tại thư mục dự án d:\BaiHoc\XLA&TGMT\FaceRecognition
python -m venv .venv
```

2) Kích hoạt virtual environment
```powershell
# PowerShell
. .venv\Scripts\Activate.ps1

# CMD
.venv\Scripts\activate.bat
```

3) Cập nhật pip và cài dependencies
```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## Chạy ứng dụng GUI
Do `gui/main.py` sử dụng import tương đối (from .main_window import MainWindow), bạn cần chạy dưới dạng module từ thư mục gốc dự án để Python coi `gui` là một package.

- Cách đúng (từ thư mục gốc dự án):
```powershell
python -m gui.main
```

- Tùy chọn chỉ định phiên bản Python cụ thể (nếu cài nhiều phiên bản):
```powershell
# Ví dụ nếu muốn dùng Python 3.11 đã cài đặt
C:\Users\<user>\AppData\Local\Programs\Python\Python311\python.exe -m gui.main
```

Lưu ý: Không chạy trực tiếp `python gui\main.py` hoặc `python gui\main_window.py` vì sẽ gây lỗi import.

## Các script liên quan (tùy chọn)
- Đăng ký khuôn mặt: 
```powershell
python face_register.py
```
- Huấn luyện mô hình: 
```powershell
python train_model.py
```
- Nhận diện khuôn mặt (CLI/hoặc chạy thử): 
```powershell
python face_recognition.py
```
- Báo cáo: 
```powershell
python report.py
```

Hãy luôn chạy các script trên từ thư mục gốc dự án để các import nội bộ (ví dụ `import db`) hoạt động đúng.

## Cấu trúc thư mục chính
```
FaceRecognition/
├─ gui/
│  ├─ __init__.py
│  ├─ main.py
│  ├─ main_window.py
│  ├─ dashboard.py, employees.py, reports.py, settings.py
│  ├─ styles.qss, styles_dark.qss, styles_light.qss
├─ db.py
├─ face_register.py, face_recognition.py, train_model.py, report.py
├─ haarcascades/
├─ dataset/
├─ logs/
├─ users.json, database.db
├─ requirements.txt
```

## Khắc phục lỗi thường gặp
- Lỗi: `ImportError: attempted relative import with no known parent package`
  - Nguyên nhân: Chạy trực tiếp file bên trong thư mục `gui/`.
  - Cách sửa: Chạy từ thư mục gốc với tham số `-m`: `python -m gui.main`.

- Lỗi: `ModuleNotFoundError: No module named 'db'`
  - Nguyên nhân: Chạy `gui/main_window.py` trực tiếp khiến Python không tìm thấy module ở thư mục gốc.
  - Cách sửa: Không chạy file lẻ trong `gui/`. Luôn chạy `python -m gui.main` từ thư mục gốc dự án.

- Lỗi khi cài đặt bằng PowerShell: thông báo về dấu `&` hay `-m` lặp lại
  - Cách chạy chuẩn trong PowerShell sau khi kích hoạt venv:
    ```powershell
    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt
    python -m gui.main
    ```

## Gợi ý hiệu năng/hiển thị
- Ứng dụng đã bật High-DPI cho màn hình độ phân giải cao.
- Có thể đổi giao diện sáng/tối trong phần Cài đặt (Settings). File QSS nằm trong `gui/`.

## Góp ý
Nếu gặp vấn đề khi chạy, hãy cung cấp:
- Phiên bản Python: `python --version`
- Hệ điều hành
- Log lỗi đầy đủ khi chạy lệnh
