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
$env:GOOGLE_APPLICATION_CREDENTIALS = 'C:\secure\study-hub-service-account.json'
$env:GOOGLE_CLOUD_PROJECT = 'study-hub-2027'
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Create a service account with the minimum Firestore access required by the
project and download its JSON key to a location outside this repository. Never
commit that key. The backend uses Google Application Default Credentials, so a
deployment identity (for example, a Cloud Run service account with Firestore
access) can be used instead of a downloaded key.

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
