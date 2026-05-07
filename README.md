# Python Real-Time Collaborative Kanban Board (Backend)

This repository now contains a **Python** implementation of the backend described in your spec image.

## Stack
- FastAPI
- WebSocket (native)
- JWT auth (`PyJWT`)
- In-memory storage (for demo/interview use)

## Endpoints implemented
- `POST /auth/register`
- `POST /auth/login`
- `POST /boards`
- `GET /boards/{board_id}`
- `POST /boards/{board_id}/invite`
- `POST /lists`
- `PATCH /lists/{list_id}`
- `POST /tasks`
- `PATCH /tasks/{task_id}`
- `DELETE /tasks/{task_id}`
- `WS /ws/boards/{board_id}`

## Run
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app:app --reload
```

Open API docs:
- http://127.0.0.1:8000/docs

## Notes
- Passwords are plain-text and data is in-memory to keep the sample concise.
- For production, add DB, password hashing, authorization policies, and persistent event transport.
