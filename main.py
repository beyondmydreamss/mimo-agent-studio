import os
import json
import psutil
from datetime import datetime
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from typing import Optional
import database as db
import agent
from config import APP_HOST, APP_PORT, APP_TITLE, LLM_MODEL, LLM_BASE_URL, WORKSPACE_DIR

# Init
db.init_db()
app = FastAPI(title=APP_TITLE)

# Static & templates
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))


# --- Pydantic Models ---
class ChatRequest(BaseModel):
    message: str
    conversation_id: Optional[str] = None

class TaskRequest(BaseModel):
    title: str
    description: Optional[str] = ""
    priority: Optional[str] = "normal"
    conversation_id: Optional[str] = None

class TaskUpdateRequest(BaseModel):
    status: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    priority: Optional[str] = None


# --- Page Routes ---
@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request, "title": APP_TITLE})


# --- Chat API ---
@app.post("/api/chat")
async def chat(req: ChatRequest):
    if not req.message.strip():
        raise HTTPException(400, "Message cannot be empty")

    conv_id = req.conversation_id
    if not conv_id:
        conv_id = db.create_conversation(req.message[:60])

    result = agent.chat(req.message, conv_id)
    return result


@app.post("/api/chat/stream")
async def chat_stream(req: ChatRequest):
    if not req.message.strip():
        raise HTTPException(400, "Message cannot be empty")

    conv_id = req.conversation_id
    if not conv_id:
        conv_id = db.create_conversation(req.message[:60])

    return StreamingResponse(
        agent.chat_stream(req.message, conv_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )


# --- Conversation API ---
@app.get("/api/conversations")
async def list_conversations(limit: int = 50, offset: int = 0):
    return db.get_conversations(limit, offset)


@app.get("/api/conversations/{cid}")
async def get_conversation(cid: str):
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    messages = db.get_messages(cid)
    return {"conversation": conv, "messages": messages}


@app.delete("/api/conversations/{cid}")
async def delete_conversation(cid: str):
    db.delete_conversation(cid)
    return {"status": "deleted"}


@app.put("/api/conversations/{cid}")
async def update_conversation(cid: str, request: Request):
    data = await request.json()
    db.update_conversation(cid, **data)
    return {"status": "updated"}


# --- Task API ---
@app.get("/api/tasks")
async def list_tasks(status: Optional[str] = None, limit: int = 50):
    return db.get_tasks(status, limit)


@app.post("/api/tasks")
async def create_task(req: TaskRequest):
    tid = db.create_task(req.title, req.description, req.priority, req.conversation_id)
    return {"id": tid, "status": "created"}


@app.put("/api/tasks/{tid}")
async def update_task(tid: str, req: TaskUpdateRequest):
    updates = {k: v for k, v in req.dict().items() if v is not None}
    db.update_task(tid, **updates)
    return {"status": "updated"}


@app.delete("/api/tasks/{tid}")
async def delete_task(tid: str):
    db.delete_task(tid)
    return {"status": "deleted"}


# --- System API ---
@app.get("/api/system")
async def system_info():
    cpu = psutil.cpu_percent(interval=0.5)
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    stats = db.get_stats()

    return {
        "system": {
            "cpu_percent": cpu,
            "memory": {
                "total_mb": round(mem.total / 1024 / 1024),
                "used_mb": round(mem.used / 1024 / 1024),
                "percent": mem.percent
            },
            "disk": {
                "total_gb": round(disk.total / 1024 / 1024 / 1024, 1),
                "used_gb": round(disk.used / 1024 / 1024 / 1024, 1),
                "percent": round(disk.percent, 1)
            }
        },
        "agent": {
            "model": LLM_MODEL,
            "endpoint": LLM_BASE_URL,
            "workspace": str(WORKSPACE_DIR)
        },
        "stats": stats
    }


@app.get("/api/tool-logs")
async def tool_logs(conversation_id: Optional[str] = None, limit: int = 50):
    return db.get_tool_logs(conversation_id, limit)


# --- Files API ---
@app.get("/api/files")
async def list_workspace_files(path: str = "."):
    from tools import list_files
    return list_files(path, recursive=False)


@app.get("/api/files/read")
async def read_workspace_file(path: str, offset: int = 0, limit: int = 200):
    from tools import read_file
    return read_file(path, offset, limit)


if __name__ == "__main__":
    import uvicorn
    print(f"\n  MiMo Agent Studio")
    print(f"  Model: {LLM_MODEL}")
    print(f"  URL: http://{APP_HOST}:{APP_PORT}\n")
    uvicorn.run(app, host=APP_HOST, port=APP_PORT, log_level="info")
