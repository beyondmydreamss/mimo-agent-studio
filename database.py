import sqlite3
import json
import uuid
from datetime import datetime
from pathlib import Path
from config import DB_PATH


def get_db():
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    conn = get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS conversations (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL DEFAULT 'New Chat',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            metadata TEXT DEFAULT '{}'
        );

        CREATE TABLE IF NOT EXISTS messages (
            id TEXT PRIMARY KEY,
            conversation_id TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('user', 'assistant', 'system', 'tool')),
            content TEXT NOT NULL,
            tool_call TEXT,
            tool_result TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS tasks (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            description TEXT,
            status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'running', 'completed', 'failed', 'cancelled')),
            priority TEXT DEFAULT 'normal' CHECK(priority IN ('low', 'normal', 'high', 'critical')),
            result TEXT,
            conversation_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            completed_at TEXT,
            FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS tool_logs (
            id TEXT PRIMARY KEY,
            conversation_id TEXT,
            message_id TEXT,
            tool_name TEXT NOT NULL,
            tool_args TEXT,
            tool_result TEXT,
            duration_ms INTEGER,
            status TEXT DEFAULT 'success' CHECK(status IN ('success', 'error')),
            created_at TEXT NOT NULL,
            FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id);
        CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
        CREATE INDEX IF NOT EXISTS idx_tool_logs_conv ON tool_logs(conversation_id);
    """)
    conn.commit()
    conn.close()


# --- Conversation CRUD ---
def create_conversation(title="New Chat"):
    conn = get_db()
    now = datetime.utcnow().isoformat()
    cid = str(uuid.uuid4())
    conn.execute("INSERT INTO conversations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                 (cid, title, now, now))
    conn.commit()
    conn.close()
    return cid


def get_conversations(limit=50, offset=0):
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM conversations ORDER BY updated_at DESC LIMIT ? OFFSET ?",
        (limit, offset)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_conversation(cid):
    conn = get_db()
    row = conn.execute("SELECT * FROM conversations WHERE id = ?", (cid,)).fetchone()
    conn.close()
    return dict(row) if row else None


def update_conversation(cid, **kwargs):
    conn = get_db()
    kwargs["updated_at"] = datetime.utcnow().isoformat()
    sets = ", ".join(f"{k} = ?" for k in kwargs)
    vals = list(kwargs.values()) + [cid]
    conn.execute(f"UPDATE conversations SET {sets} WHERE id = ?", vals)
    conn.commit()
    conn.close()


def delete_conversation(cid):
    conn = get_db()
    conn.execute("DELETE FROM conversations WHERE id = ?", (cid,))
    conn.commit()
    conn.close()


# --- Message CRUD ---
def add_message(conversation_id, role, content, tool_call=None, tool_result=None):
    conn = get_db()
    now = datetime.utcnow().isoformat()
    mid = str(uuid.uuid4())
    conn.execute(
        "INSERT INTO messages (id, conversation_id, role, content, tool_call, tool_result, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (mid, conversation_id, role, content, json.dumps(tool_call) if tool_call else None, json.dumps(tool_result) if tool_result else None, now)
    )
    conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conversation_id))
    conn.commit()
    conn.close()
    return mid


def get_messages(conversation_id, limit=100):
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM messages WHERE conversation_id = ? ORDER BY created_at ASC LIMIT ?",
        (conversation_id, limit)
    ).fetchall()
    conn.close()
    result = []
    for r in rows:
        d = dict(r)
        if d.get("tool_call"):
            d["tool_call"] = json.loads(d["tool_call"])
        if d.get("tool_result"):
            d["tool_result"] = json.loads(d["tool_result"])
        result.append(d)
    return result


# --- Task CRUD ---
def create_task(title, description="", priority="normal", conversation_id=None):
    conn = get_db()
    now = datetime.utcnow().isoformat()
    tid = str(uuid.uuid4())
    conn.execute(
        "INSERT INTO tasks (id, title, description, priority, conversation_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (tid, title, description, priority, conversation_id, now, now)
    )
    conn.commit()
    conn.close()
    return tid


def get_tasks(status=None, limit=50):
    conn = get_db()
    if status:
        rows = conn.execute("SELECT * FROM tasks WHERE status = ? ORDER BY created_at DESC LIMIT ?", (status, limit)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM tasks ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_task(tid, **kwargs):
    conn = get_db()
    kwargs["updated_at"] = datetime.utcnow().isoformat()
    if kwargs.get("status") == "completed":
        kwargs["completed_at"] = datetime.utcnow().isoformat()
    sets = ", ".join(f"{k} = ?" for k in kwargs)
    vals = list(kwargs.values()) + [tid]
    conn.execute(f"UPDATE tasks SET {sets} WHERE id = ?", vals)
    conn.commit()
    conn.close()


def delete_task(tid):
    conn = get_db()
    conn.execute("DELETE FROM tasks WHERE id = ?", (tid,))
    conn.commit()
    conn.close()


# --- Tool Logs ---
def add_tool_log(conversation_id, message_id, tool_name, tool_args, tool_result, duration_ms, status="success"):
    conn = get_db()
    lid = str(uuid.uuid4())
    conn.execute(
        "INSERT INTO tool_logs (id, conversation_id, message_id, tool_name, tool_args, tool_result, duration_ms, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (lid, conversation_id, message_id, tool_name, json.dumps(tool_args), json.dumps(tool_result), duration_ms, status, datetime.utcnow().isoformat())
    )
    conn.commit()
    conn.close()
    return lid


def get_tool_logs(conversation_id=None, limit=50):
    conn = get_db()
    if conversation_id:
        rows = conn.execute("SELECT * FROM tool_logs WHERE conversation_id = ? ORDER BY created_at DESC LIMIT ?", (conversation_id, limit)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM tool_logs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# --- Stats ---
def get_stats():
    conn = get_db()
    stats = {
        "total_conversations": conn.execute("SELECT COUNT(*) FROM conversations").fetchone()[0],
        "total_messages": conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0],
        "total_tasks": conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0],
        "tasks_pending": conn.execute("SELECT COUNT(*) FROM tasks WHERE status = 'pending'").fetchone()[0],
        "tasks_running": conn.execute("SELECT COUNT(*) FROM tasks WHERE status = 'running'").fetchone()[0],
        "tasks_completed": conn.execute("SELECT COUNT(*) FROM tasks WHERE status = 'completed'").fetchone()[0],
        "tasks_failed": conn.execute("SELECT COUNT(*) FROM tasks WHERE status = 'failed'").fetchone()[0],
        "total_tool_calls": conn.execute("SELECT COUNT(*) FROM tool_logs").fetchone()[0],
        "tool_calls_success": conn.execute("SELECT COUNT(*) FROM tool_logs WHERE status = 'success'").fetchone()[0],
        "tool_calls_error": conn.execute("SELECT COUNT(*) FROM tool_logs WHERE status = 'error'").fetchone()[0],
    }
    conn.close()
    return stats
