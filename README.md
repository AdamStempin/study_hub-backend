# StudyHub FastAPI backend

The API stores tasks in `users/{firebaseUid}/tasks` in Cloud Firestore. Every
task endpoint requires a Firebase Authentication ID token. The API verifies
that token and derives the Firestore user path from its verified `uid`; clients
cannot choose another user's collection.

## Local setup (PowerShell)

From this directory:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

For local development, the backend automatically uses `serviceAccountKey.json`
in the repository root if present. The file is ignored by Git; keep it private
and never commit or share it. Prefer storing the key outside the repository and
setting `GOOGLE_APPLICATION_CREDENTIALS` to its full path. If that variable is
set, it takes precedence. In deployment, use Google Application Default
Credentials from the deployment identity (for example, a Cloud Run service
account with Firestore access) instead of a downloaded key.

The frontend defaults to `http://127.0.0.1:8000`. Configure the allowed browser
origins with `CORS_ORIGINS`, a comma-separated list; local development allows
`http://localhost:4200` and `http://127.0.0.1:4200`.

## API

- `GET /health` — process health check.
- `GET /api/tasks` — list tasks for the authenticated Firebase user.
- `POST /api/tasks` — create a task.
- `PATCH /api/tasks/{task_id}` — update supplied task fields.
- `DELETE /api/tasks/{task_id}` — delete a task.

Send `Authorization: Bearer <Firebase ID token>` with task requests. The task
fields use the frontend's existing shape: `subject`, `description`, `dueAt`
(Unix milliseconds), and `completedAt` (Unix milliseconds or `null`).

## Tests

```powershell
python -m pytest
```

Tests use an in-memory Firestore substitute and do not need credentials or a
live Firebase project.
