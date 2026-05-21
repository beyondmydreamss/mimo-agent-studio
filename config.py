import os
from pathlib import Path

# --- Paths ---
BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "data" / "agent.db"
WORKSPACE_DIR = BASE_DIR / "workspace"

# Create dirs
DB_PATH.parent.mkdir(exist_ok=True)
WORKSPACE_DIR.mkdir(exist_ok=True)

# --- LLM Config ---
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "http://100.109.233.119:8317/v1")
LLM_API_KEY = os.getenv("LLM_API_KEY", "sk-ali-013949f5f265cd9dfcf9e27d46bb882e1fe6123361ede792939fc04c17963bd8")
LLM_MODEL = os.getenv("LLM_MODEL", "mimo-v2.5-pro")
LLM_MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", "8192"))
LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.7"))

# --- App Config ---
APP_HOST = os.getenv("APP_HOST", "0.0.0.0")
APP_PORT = int(os.getenv("APP_PORT", "8800"))
APP_TITLE = "MiMo Agent Studio"

# --- Agent Config ---
AGENT_SYSTEM_PROMPT = """You are MiMo Agent — a powerful autonomous AI assistant powered by mimo-v2.5-pro.

You have access to these tools:
- execute_code: Run Python code in a sandboxed environment
- run_shell: Execute shell commands on the system
- read_file / write_file: Read and write files
- web_search: Search the web for information
- list_files: List files in a directory

When you need to use a tool, respond with a JSON block:
```tool
{"name": "tool_name", "args": {"param": "value"}}
```

After receiving tool results, analyze them and provide a clear response.

Rules:
1. Always think step by step before answering
2. Use tools when needed — don't guess when you can verify
3. For code execution, write clean, working code
4. Be concise but thorough
5. If a task requires multiple steps, break it down and execute each step
6. Report errors clearly and suggest fixes
"""

# --- Tool Execution Limits ---
CODE_EXEC_TIMEOUT = int(os.getenv("CODE_EXEC_TIMEOUT", "30"))
SHELL_EXEC_TIMEOUT = int(os.getenv("SHELL_EXEC_TIMEOUT", "30"))
MAX_FILE_SIZE = int(os.getenv("MAX_FILE_SIZE", str(10 * 1024 * 1024)))  # 10MB
