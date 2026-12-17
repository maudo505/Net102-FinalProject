import sqlite3
from datetime import datetime
from pathlib import Path
from config import BASE_DIR

DB = BASE_DIR / "network_automation.db"

def db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS activity (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL, operation TEXT NOT NULL,
            device TEXT, action TEXT, success INTEGER NOT NULL, details TEXT
        )""")

def add_log(operation, device, action, success, details):
    # Never store credentials in activity details.
    with db() as conn:
        conn.execute("INSERT INTO activity(timestamp,operation,device,action,success,details) VALUES(?,?,?,?,?,?)",
                     (datetime.now().isoformat(timespec="seconds"), operation, device, action,
                      int(bool(success)), str(details)[:4000]))

def get_logs(limit=200):
    with db() as conn:
        rows = conn.execute("SELECT * FROM activity ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]

def get_stats():
    with db() as conn:
        row = conn.execute("""SELECT COUNT(*) total,
            SUM(CASE WHEN success=1 THEN 1 ELSE 0 END) successful,
            SUM(CASE WHEN success=0 THEN 1 ELSE 0 END) failed
            FROM activity""").fetchone()
        return {"total_devices": 3, "total_operations": row["total"] or 0,
                "successful": row["successful"] or 0, "failed": row["failed"] or 0}

def list_backups():
    folder = BASE_DIR / "backups"
    result = []
    if folder.exists():
        for path in sorted(folder.glob("*/*.txt"), key=lambda p: p.stat().st_mtime, reverse=True):
            result.append({"device": path.parent.name, "filename": path.name,
                           "size": path.stat().st_size, "modified": datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds"),
                           "download": path.name})
    return result
