# MiMo Agent Studio

A multi-tool autonomous AI agent platform powered by **mimo-v2.5-pro** (1T parameter model with 1M context window).

## Features

- **Chat Interface** — Real-time streaming chat with the AI agent
- **Tool Execution** — Python code execution, shell commands, file read/write
- **Task Manager** — Create and track tasks with priority levels
- **Tool Logs** — Full audit trail of all tool executions
- **System Monitor** — CPU, memory, disk usage in real-time
- **File Browser** — Navigate and view workspace files
- **Conversation History** — Persistent chat history with SQLite

## Architecture

```
FastAPI Backend
├── agent.py      — LLM interaction + tool execution loop
├── tools.py      — Tool implementations (code, shell, file ops)
├── database.py   — SQLite ORM (conversations, messages, tasks, logs)
├── config.py     — Configuration management
└── main.py       — API routes + static file serving

Frontend (Vanilla JS)
├── templates/    — Jinja2 HTML template
└── static/       — CSS + JavaScript (no framework dependencies)
```

## Quick Start

```bash
# Install dependencies
pip install -r requirements.txt

# Run the server
python main.py

# Open http://localhost:8800
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `LLM_BASE_URL` | `http://100.109.233.119:8317/v1` | LLM API endpoint |
| `LLM_API_KEY` | — | API key for the LLM endpoint |
| `LLM_MODEL` | `mimo-v2.5-pro` | Model name |
| `LLM_MAX_TOKENS` | `8192` | Max tokens per response |
| `LLM_TEMPERATURE` | `0.7` | Generation temperature |
| `APP_PORT` | `8800` | Server port |

## Tools Available

| Tool | Description |
|------|-------------|
| `execute_code` | Run Python code in sandboxed environment |
| `run_shell` | Execute shell commands (dangerous cmds blocked) |
| `read_file` | Read file contents with pagination |
| `write_file` | Write/create files |
| `list_files` | List directory contents |

## License

MIT
