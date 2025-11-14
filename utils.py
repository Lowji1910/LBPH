import os
import unicodedata


def base_dir() -> str:
    return os.path.dirname(os.path.abspath(__file__))


def ensure_dirs():
    os.makedirs(os.path.join(base_dir(), "dataset"), exist_ok=True)
    os.makedirs(os.path.join(base_dir(), "trainer"), exist_ok=True)
    os.makedirs(os.path.join(base_dir(), "logs"), exist_ok=True)


def path_dataset() -> str:
    return os.path.join(base_dir(), "dataset")


def path_trainer_dir() -> str:
    return os.path.join(base_dir(), "trainer")


def path_trainer_file() -> str:
    return os.path.join(path_trainer_dir(), "trainer.yml")


def path_users_json() -> str:
    return os.path.join(base_dir(), "users.json")


def path_database() -> str:
    return os.path.join(base_dir(), "database.db")


def path_logs_dir() -> str:
    return os.path.join(base_dir(), "logs")


def sanitize_name(name: str) -> str:
    # Chuẩn hóa và loại bỏ dấu, chỉ giữ ASCII để tránh lỗi khi ghi file (OpenCV/Windows)
    if not isinstance(name, str):
        return "user"
    # Chuẩn hóa NFKD rồi loại bỏ ký tự không ASCII
    normalized = unicodedata.normalize("NFKD", name)
    ascii_str = normalized.encode("ascii", "ignore").decode("ascii")
    safe = "".join(c for c in ascii_str if c.isalnum() or c in ("_", "-"))
    return safe or "user"
