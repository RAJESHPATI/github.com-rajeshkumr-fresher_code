from datetime import datetime, timedelta
from typing import Dict, List, Optional
from uuid import uuid4

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, Depends, Header
from pydantic import BaseModel
import jwt

app = FastAPI(title="Real-Time Collaborative Kanban Board")

SECRET_KEY = "dev-secret"
ALGORITHM = "HS256"
TOKEN_EXPIRE_HOURS = 12

users: Dict[str, dict] = {}
boards: Dict[str, dict] = {}
board_members: List[dict] = []
lists_store: Dict[str, dict] = {}
tasks: Dict[str, dict] = {}


class ConnectionManager:
    def __init__(self):
        self.rooms: Dict[str, List[WebSocket]] = {}

    async def connect(self, board_id: str, websocket: WebSocket):
        await websocket.accept()
        self.rooms.setdefault(board_id, []).append(websocket)

    def disconnect(self, board_id: str, websocket: WebSocket):
        if board_id in self.rooms and websocket in self.rooms[board_id]:
            self.rooms[board_id].remove(websocket)

    async def broadcast(self, board_id: str, event: dict):
        for ws in self.rooms.get(board_id, []):
            await ws.send_json(event)


ws_manager = ConnectionManager()


class RegisterRequest(BaseModel):
    username: str
    password: str


class LoginRequest(BaseModel):
    username: str
    password: str


class BoardCreate(BaseModel):
    name: str


class InviteMember(BaseModel):
    user_id: str
    role: str = "member"


class ListCreate(BaseModel):
    board_id: str
    title: str
    position: int


class ListUpdate(BaseModel):
    title: Optional[str] = None
    position: Optional[int] = None


class TaskCreate(BaseModel):
    list_id: str
    title: str
    description: str = ""
    assigned_to: Optional[str] = None
    due_date: Optional[str] = None
    position: int = 1


class TaskUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    assigned_to: Optional[str] = None
    due_date: Optional[str] = None
    position: Optional[int] = None
    list_id: Optional[str] = None


def create_token(user_id: str) -> str:
    payload = {
        "sub": user_id,
        "exp": datetime.utcnow() + timedelta(hours=TOKEN_EXPIRE_HOURS),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def current_user(authorization: str = Header(default="")):
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = authorization.replace("Bearer ", "")
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = payload["sub"]
        if user_id not in users:
            raise HTTPException(status_code=401, detail="Invalid token user")
        return users[user_id]
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid token")


def ensure_board_access(board_id: str, user_id: str):
    if board_id not in boards:
        raise HTTPException(status_code=404, detail="Board not found")
    is_member = any(m["board_id"] == board_id and m["user_id"] == user_id for m in board_members)
    if not is_member:
        raise HTTPException(status_code=403, detail="Not a board member")


@app.post("/auth/register")
def register(data: RegisterRequest):
    if any(u["username"] == data.username for u in users.values()):
        raise HTTPException(status_code=409, detail="Username already exists")
    user_id = str(uuid4())
    users[user_id] = {"id": user_id, "username": data.username, "password": data.password}
    return {"id": user_id, "username": data.username}


@app.post("/auth/login")
def login(data: LoginRequest):
    user = next((u for u in users.values() if u["username"] == data.username and u["password"] == data.password), None)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return {"access_token": create_token(user["id"]), "token_type": "bearer"}


@app.post("/boards")
def create_board(data: BoardCreate, user=Depends(current_user)):
    board_id = str(uuid4())
    board = {"id": board_id, "name": data.name, "owner_id": user["id"], "created_at": datetime.utcnow().isoformat()}
    boards[board_id] = board
    board_members.append({"id": str(uuid4()), "board_id": board_id, "user_id": user["id"], "role": "admin"})
    return board


@app.get("/boards/{board_id}")
def get_board(board_id: str, user=Depends(current_user)):
    ensure_board_access(board_id, user["id"])
    board = boards[board_id]
    board_lists = [l for l in lists_store.values() if l["board_id"] == board_id]
    board_tasks = [t for t in tasks.values() if lists_store[t["list_id"]]["board_id"] == board_id]
    return {"board": board, "lists": board_lists, "tasks": board_tasks}


@app.post("/boards/{board_id}/invite")
def invite_member(board_id: str, data: InviteMember, user=Depends(current_user)):
    ensure_board_access(board_id, user["id"])
    if data.user_id not in users:
        raise HTTPException(status_code=404, detail="User not found")
    if any(m["board_id"] == board_id and m["user_id"] == data.user_id for m in board_members):
        return {"status": "already_member"}
    board_members.append({"id": str(uuid4()), "board_id": board_id, "user_id": data.user_id, "role": data.role})
    return {"status": "invited"}


@app.post("/lists")
def create_list(data: ListCreate, user=Depends(current_user)):
    ensure_board_access(data.board_id, user["id"])
    list_id = str(uuid4())
    list_item = {"id": list_id, "board_id": data.board_id, "title": data.title, "position": data.position}
    lists_store[list_id] = list_item
    return list_item


@app.patch("/lists/{list_id}")
def update_list(list_id: str, data: ListUpdate, user=Depends(current_user)):
    if list_id not in lists_store:
        raise HTTPException(status_code=404, detail="List not found")
    item = lists_store[list_id]
    ensure_board_access(item["board_id"], user["id"])
    if data.title is not None:
        item["title"] = data.title
    if data.position is not None:
        item["position"] = data.position
    return item


@app.post("/tasks")
async def create_task(data: TaskCreate, user=Depends(current_user)):
    if data.list_id not in lists_store:
        raise HTTPException(status_code=404, detail="List not found")
    list_item = lists_store[data.list_id]
    ensure_board_access(list_item["board_id"], user["id"])
    task_id = str(uuid4())
    task = {
        "id": task_id,
        "list_id": data.list_id,
        "title": data.title,
        "description": data.description,
        "assigned_to": data.assigned_to,
        "due_date": data.due_date,
        "position": data.position,
        "created_at": datetime.utcnow().isoformat(),
    }
    tasks[task_id] = task
    await ws_manager.broadcast(list_item["board_id"], {"event": "task_created", "task": task})
    return task


@app.patch("/tasks/{task_id}")
async def update_task(task_id: str, data: TaskUpdate, user=Depends(current_user)):
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="Task not found")
    task = tasks[task_id]
    board_id = lists_store[task["list_id"]]["board_id"]
    ensure_board_access(board_id, user["id"])
    for field, value in data.dict(exclude_none=True).items():
        task[field] = value
    await ws_manager.broadcast(board_id, {"event": "task_updated", "task": task})
    return task


@app.delete("/tasks/{task_id}")
async def delete_task(task_id: str, user=Depends(current_user)):
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="Task not found")
    task = tasks[task_id]
    board_id = lists_store[task["list_id"]]["board_id"]
    ensure_board_access(board_id, user["id"])
    deleted = tasks.pop(task_id)
    await ws_manager.broadcast(board_id, {"event": "task_deleted", "task": deleted})
    return {"status": "deleted"}


@app.websocket("/ws/boards/{board_id}")
async def board_ws(board_id: str, websocket: WebSocket):
    await ws_manager.connect(board_id, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(board_id, websocket)
