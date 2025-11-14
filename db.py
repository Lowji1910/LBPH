import sqlite3
import os
from datetime import datetime, date
from typing import Optional, List, Tuple, Dict, Any

from utils import path_database, ensure_dirs


def get_conn() -> sqlite3.Connection:
    ensure_dirs()
    conn = sqlite3.connect(path_database())
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS employees (
                employee_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                department TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS attendance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                employee_id TEXT NOT NULL,
                date TEXT NOT NULL,        -- YYYY-MM-DD
                check_in TEXT,             -- HH:MM:SS
                check_out TEXT,            -- HH:MM:SS
                FOREIGN KEY (employee_id) REFERENCES employees(employee_id)
            )
            """
        )
        cur.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_attendance_emp_date
            ON attendance(employee_id, date)
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS registrations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                employee_id TEXT NOT NULL,
                samples INTEGER NOT NULL,
                captured_at TEXT NOT NULL,
                FOREIGN KEY (employee_id) REFERENCES employees(employee_id)
            )
            """
        )
        conn.commit()


# Employees

def add_employee(employee_id: str, name: str, department: str = "") -> None:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO employees(employee_id, name, department, created_at) VALUES(?,?,?,?)",
            (employee_id, name, department, now),
        )
        conn.commit()


def delete_employee(employee_id: str) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM attendance WHERE employee_id = ?", (employee_id,))
        conn.execute("DELETE FROM employees WHERE employee_id = ?", (employee_id,))
        conn.commit()


def update_employee(employee_id: str, name: Optional[str] = None, department: Optional[str] = None) -> None:
    sets = []
    params: List[Any] = []
    if name is not None:
        sets.append("name = ?")
        params.append(name)
    if department is not None:
        sets.append("department = ?")
        params.append(department)
    if not sets:
        return
    params.append(employee_id)
    with get_conn() as conn:
        conn.execute(f"UPDATE employees SET {', '.join(sets)} WHERE employee_id = ?", params)
        conn.commit()


def list_employees() -> List[sqlite3.Row]:
    with get_conn() as conn:
        cur = conn.execute("SELECT employee_id, name, department, created_at FROM employees ORDER BY created_at DESC")
        return cur.fetchall()


# Explicit check-in / check-out for button-based flow
def record_check_in(employee_id: str, when: Optional[datetime] = None) -> Tuple[str, Optional[str], Optional[str]]:
    when = when or datetime.now()
    d = when.strftime("%Y-%m-%d")
    t = when.strftime("%H:%M:%S")
    with get_conn() as conn:
        cur = conn.execute("SELECT id, check_in, check_out FROM attendance WHERE employee_id = ? AND date = ?", (employee_id, d))
        row = cur.fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO attendance(employee_id, date, check_in, check_out) VALUES(?,?,?,NULL)",
                (employee_id, d, t),
            )
        else:
            conn.execute("UPDATE attendance SET check_in = ? WHERE id = ?", (t, row["id"]))
        conn.commit()
    return d, t, None


def record_check_out(employee_id: str, when: Optional[datetime] = None) -> Tuple[str, Optional[str], Optional[str]]:
    when = when or datetime.now()
    d = when.strftime("%Y-%m-%d")
    t = when.strftime("%H:%M:%S")
    with get_conn() as conn:
        cur = conn.execute("SELECT id, check_in, check_out FROM attendance WHERE employee_id = ? AND date = ?", (employee_id, d))
        row = cur.fetchone()
        if row is None:
            # tạo bản ghi với chỉ check_out nếu chưa có
            conn.execute(
                "INSERT INTO attendance(employee_id, date, check_in, check_out) VALUES(?,?,NULL,?)",
                (employee_id, d, t),
            )
        else:
            conn.execute("UPDATE attendance SET check_out = ? WHERE id = ?", (t, row["id"]))
        conn.commit()
    return d, None, t


def get_employee(employee_id: str) -> Optional[sqlite3.Row]:
    with get_conn() as conn:
        cur = conn.execute("SELECT * FROM employees WHERE employee_id = ?", (employee_id,))
        row = cur.fetchone()
        return row


# Attendance

def _today() -> str:
    return date.today().strftime("%Y-%m-%d")


def record_attendance(employee_id: str, when: Optional[datetime] = None) -> Tuple[str, str, str]:
    """
    Ghi nhận chấm công: nếu chưa có bản ghi hôm nay -> set check_in; nếu đã có check_in nhưng chưa check_out -> set check_out.
    Trả về (date, check_in, check_out)
    """
    when = when or datetime.now()
    d = when.strftime("%Y-%m-%d")
    t = when.strftime("%H:%M:%S")
    with get_conn() as conn:
        # Kiểm tra tồn tại bản ghi hôm nay
        cur = conn.execute("SELECT id, check_in, check_out FROM attendance WHERE employee_id = ? AND date = ?", (employee_id, d))
        row = cur.fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO attendance(employee_id, date, check_in, check_out) VALUES(?,?,?,?)",
                (employee_id, d, t, None),
            )
            conn.commit()
            return d, t, None
        else:
            if row["check_in"] and not row["check_out"]:
                conn.execute("UPDATE attendance SET check_out = ? WHERE id = ?", (t, row["id"]))
                conn.commit()
                return d, row["check_in"], t
            else:
                # Đã có cả in/out -> coi như ca mới, ghi đè check_in mới
                conn.execute(
                    "UPDATE attendance SET check_in = ?, check_out = NULL WHERE id = ?",
                    (t, row["id"]),
                )
                conn.commit()
                return d, t, None


def get_attendance_range(start_date: str, end_date: str, employee_id: Optional[str] = None) -> List[sqlite3.Row]:
    with get_conn() as conn:
        if employee_id:
            cur = conn.execute(
                """
                SELECT a.date, a.employee_id, e.name, e.department, a.check_in, a.check_out
                FROM attendance a
                JOIN employees e ON e.employee_id = a.employee_id
                WHERE a.date BETWEEN ? AND ? AND a.employee_id = ?
                ORDER BY a.date DESC
                """,
                (start_date, end_date, employee_id),
            )
        else:
            cur = conn.execute(
                """
                SELECT a.date, a.employee_id, e.name, e.department, a.check_in, a.check_out
                FROM attendance a
                JOIN employees e ON e.employee_id = a.employee_id
                WHERE a.date BETWEEN ? AND ?
                ORDER BY a.date DESC
                """,
                (start_date, end_date),
            )
        return cur.fetchall()


# Settings

def get_setting(key: str, default: Optional[str] = None) -> Optional[str]:
    with get_conn() as conn:
        cur = conn.execute("SELECT value FROM settings WHERE key = ?", (key,))
        row = cur.fetchone()
        return row[0] if row else default


def set_setting(key: str, value: str) -> None:
    with get_conn() as conn:
        conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES(?, ?)", (key, value))
        conn.commit()


# Registrations (face capture history)

def add_registration(employee_id: str, samples: int, when: Optional[datetime] = None) -> None:
    when = when or datetime.now()
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO registrations(employee_id, samples, captured_at) VALUES(?,?,?)",
            (employee_id, int(samples), when.strftime("%Y-%m-%d %H:%M:%S")),
        )
        conn.commit()


def get_recent_registrations(limit: int = 10) -> List[sqlite3.Row]:
    with get_conn() as conn:
        cur = conn.execute(
            """
            SELECT r.captured_at, r.employee_id, e.name, r.samples
            FROM registrations r
            LEFT JOIN employees e ON e.employee_id = r.employee_id
            ORDER BY r.captured_at DESC
            LIMIT ?
            """,
            (limit,),
        )
        return cur.fetchall()
