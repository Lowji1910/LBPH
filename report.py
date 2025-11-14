import os
from datetime import datetime
from typing import Optional

import pandas as pd

from db import get_attendance_range
from utils import path_logs_dir


def export_attendance_excel(start_date: str, end_date: str, out_path: Optional[str] = None) -> str:
    """
    Xuất chấm công ra Excel trong khoảng ngày [start_date, end_date] (YYYY-MM-DD).
    Trả về đường dẫn file đã xuất.
    """
    rows = get_attendance_range(start_date, end_date)
    data = [
        {
            "Ngay": r["date"],
            "Ma NV": r["employee_id"],
            "Ho ten": r["name"],
            "Bo phan": r["department"],
            "Check In": r["check_in"],
            "Check Out": r["check_out"],
        }
        for r in rows
    ]
    df = pd.DataFrame(data)
    if out_path is None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = os.path.join(path_logs_dir(), f"attendance_{ts}.xlsx")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Attendance")
    return out_path
