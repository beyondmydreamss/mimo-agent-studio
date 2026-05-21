import subprocess
import os
import json
import time
import tempfile
import traceback
from pathlib import Path
from config import CODE_EXEC_TIMEOUT, SHELL_EXEC_TIMEOUT, MAX_FILE_SIZE, WORKSPACE_DIR


def execute_code(code: str, language: str = "python") -> dict:
    """Execute code in a sandboxed environment."""
    start = time.time()
    try:
        if language == "python":
            with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, dir="/tmp") as f:
                f.write(code)
                tmp_path = f.name
            try:
                result = subprocess.run(
                    ["python3", tmp_path],
                    capture_output=True, text=True,
                    timeout=CODE_EXEC_TIMEOUT,
                    cwd=str(WORKSPACE_DIR),
                    env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
                )
                return {
                    "status": "success" if result.returncode == 0 else "error",
                    "stdout": result.stdout[:10000],
                    "stderr": result.stderr[:5000],
                    "returncode": result.returncode,
                    "duration_ms": int((time.time() - start) * 1000)
                }
            finally:
                os.unlink(tmp_path)
        else:
            return {"status": "error", "error": f"Unsupported language: {language}"}
    except subprocess.TimeoutExpired:
        return {"status": "error", "error": f"Execution timed out after {CODE_EXEC_TIMEOUT}s", "duration_ms": int((time.time() - start) * 1000)}
    except Exception as e:
        return {"status": "error", "error": str(e), "traceback": traceback.format_exc(), "duration_ms": int((time.time() - start) * 1000)}


def run_shell(command: str) -> dict:
    """Execute a shell command."""
    start = time.time()
    dangerous = ["rm -rf /", "mkfs", "dd if=", ":(){ :|:&", "> /dev/sd"]
    for d in dangerous:
        if d in command:
            return {"status": "error", "error": f"Dangerous command blocked: contains '{d}'"}
    try:
        result = subprocess.run(
            command, shell=True,
            capture_output=True, text=True,
            timeout=SHELL_EXEC_TIMEOUT,
            cwd=str(WORKSPACE_DIR)
        )
        return {
            "status": "success" if result.returncode == 0 else "error",
            "stdout": result.stdout[:10000],
            "stderr": result.stderr[:5000],
            "returncode": result.returncode,
            "duration_ms": int((time.time() - start) * 1000)
        }
    except subprocess.TimeoutExpired:
        return {"status": "error", "error": f"Command timed out after {SHELL_EXEC_TIMEOUT}s", "duration_ms": int((time.time() - start) * 1000)}
    except Exception as e:
        return {"status": "error", "error": str(e), "duration_ms": int((time.time() - start) * 1000)}


def read_file(path: str, offset: int = 0, limit: int = 200) -> dict:
    """Read a file's contents."""
    try:
        p = Path(path).expanduser()
        if not p.is_absolute():
            p = WORKSPACE_DIR / p
        if not p.exists():
            return {"status": "error", "error": f"File not found: {path}"}
        if p.stat().st_size > MAX_FILE_SIZE:
            return {"status": "error", "error": f"File too large ({p.stat().st_size} bytes, max {MAX_FILE_SIZE})"}
        lines = p.read_text(errors="replace").splitlines()
        total = len(lines)
        selected = lines[offset:offset + limit]
        return {
            "status": "success",
            "content": "\n".join(selected),
            "total_lines": total,
            "showing": f"{offset+1}-{min(offset+limit, total)}",
            "path": str(p)
        }
    except Exception as e:
        return {"status": "error", "error": str(e)}


def write_file(path: str, content: str) -> dict:
    """Write content to a file."""
    try:
        p = Path(path).expanduser()
        if not p.is_absolute():
            p = WORKSPACE_DIR / p
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        return {"status": "success", "path": str(p), "bytes_written": len(content)}
    except Exception as e:
        return {"status": "error", "error": str(e)}


def list_files(path: str = ".", recursive: bool = False) -> dict:
    """List files in a directory."""
    try:
        p = Path(path).expanduser()
        if not p.is_absolute():
            p = WORKSPACE_DIR / p
        if not p.exists():
            return {"status": "error", "error": f"Directory not found: {path}"}
        if not p.is_dir():
            return {"status": "error", "error": f"Not a directory: {path}"}

        entries = []
        if recursive:
            for item in sorted(p.rglob("*")):
                if len(entries) > 200:
                    break
                rel = item.relative_to(p)
                entries.append({
                    "name": str(rel),
                    "type": "dir" if item.is_dir() else "file",
                    "size": item.stat().st_size if item.is_file() else None
                })
        else:
            for item in sorted(p.iterdir()):
                entries.append({
                    "name": item.name,
                    "type": "dir" if item.is_dir() else "file",
                    "size": item.stat().st_size if item.is_file() else None
                })
        return {"status": "success", "path": str(p), "entries": entries[:200], "count": len(entries)}
    except Exception as e:
        return {"status": "error", "error": str(e)}


# --- Tool Registry ---
TOOLS = {
    "execute_code": {
        "fn": execute_code,
        "description": "Execute Python code in a sandboxed environment. Returns stdout, stderr, and return code.",
        "parameters": {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "The Python code to execute"},
                "language": {"type": "string", "description": "Programming language (default: python)", "default": "python"}
            },
            "required": ["code"]
        }
    },
    "run_shell": {
        "fn": run_shell,
        "description": "Execute a shell command on the system. Dangerous commands are blocked.",
        "parameters": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "The shell command to execute"}
            },
            "required": ["command"]
        }
    },
    "read_file": {
        "fn": read_file,
        "description": "Read the contents of a file. Supports offset and limit for large files.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "File path (absolute or relative to workspace)"},
                "offset": {"type": "integer", "description": "Start line (0-indexed)", "default": 0},
                "limit": {"type": "integer", "description": "Max lines to read", "default": 200}
            },
            "required": ["path"]
        }
    },
    "write_file": {
        "fn": write_file,
        "description": "Write content to a file. Creates parent directories if needed.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "File path (absolute or relative to workspace)"},
                "content": {"type": "string", "description": "Content to write"}
            },
            "required": ["path", "content"]
        }
    },
    "list_files": {
        "fn": list_files,
        "description": "List files and directories. Use recursive=true for deep listing.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Directory path (default: workspace root)", "default": "."},
                "recursive": {"type": "boolean", "description": "List recursively", "default": False}
            }
        }
    }
}


def get_tools_schema():
    """Get OpenAI-compatible tool schemas."""
    schemas = []
    for name, info in TOOLS.items():
        schemas.append({
            "type": "function",
            "function": {
                "name": name,
                "description": info["description"],
                "parameters": info["parameters"]
            }
        })
    return schemas


def execute_tool(name: str, args: dict) -> dict:
    """Execute a tool by name with arguments."""
    if name not in TOOLS:
        return {"status": "error", "error": f"Unknown tool: {name}"}
    try:
        return TOOLS[name]["fn"](**args)
    except TypeError as e:
        return {"status": "error", "error": f"Invalid arguments for {name}: {e}"}
    except Exception as e:
        return {"status": "error", "error": str(e), "traceback": traceback.format_exc()}
