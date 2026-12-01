import os
from pathlib import Path
from typing import Annotated, Any

import firebase_admin
from fastapi import Depends, FastAPI, HTTPException, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from firebase_admin import auth, credentials, firestore
from pydantic import BaseModel, ConfigDict, Field, model_validator


class TaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=1, max_length=240)
    dueAt: int
    completedAt: int | None = None


class TaskUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, min_length=1, max_length=240)
    dueAt: int | None = None
    completedAt: int | None = None

    @model_validator(mode="before")
    @classmethod
    def reject_null_required_fields(cls, value: Any) -> Any:
        if isinstance(value, dict):
            for field in ("subject", "description", "dueAt"):
                if field in value and value[field] is None:
                    raise ValueError(f"{field} cannot be null")
        return value

    @model_validator(mode="after")
    def require_changes(self) -> "TaskUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one task field must be provided")
        return self


class TaskResponse(BaseModel):
    id: str
    subject: str
    description: str
    dueAt: int
    completedAt: int | None


app = FastAPI(title="StudyHub API", version="1.0.0")
allowed_origins = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:4200,http://127.0.0.1:4200",
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)

bearer_scheme = HTTPBearer()


def get_firestore_client() -> firestore.Client:
    return firestore.client(get_firebase_app())


def get_firebase_app() -> firebase_admin.App:
    try:
        return firebase_admin.get_app()
    except ValueError:
        if os.getenv("GOOGLE_APPLICATION_CREDENTIALS"):
            return firebase_admin.initialize_app()

        local_key = Path(__file__).with_name("serviceAccountKey.json")
        if local_key.is_file():
            return firebase_admin.initialize_app(
                credential=credentials.Certificate(str(local_key))
            )

        return firebase_admin.initialize_app()


def get_authenticated_user(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(bearer_scheme)],
) -> dict[str, Any]:
    try:
        get_firebase_app()
        return auth.verify_id_token(credentials.credentials)
    except auth.InvalidIdTokenError as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired Firebase ID token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from error


def user_tasks(
    user: dict[str, Any],
    client: firestore.Client,
) -> firestore.CollectionReference:
    uid = user.get("uid")
    if not isinstance(uid, str) or not uid:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Firebase user")
    return client.collection("users").document(uid).collection("tasks")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/tasks", response_model=list[TaskResponse])
def list_tasks(
    user: Annotated[dict[str, Any], Depends(get_authenticated_user)],
    client: Annotated[firestore.Client, Depends(get_firestore_client)],
) -> list[TaskResponse]:
    tasks = user_tasks(user, client).stream()
    return [TaskResponse(id=task.id, **task.to_dict()) for task in tasks]


@app.post("/api/tasks", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task(
    task: TaskCreate,
    user: Annotated[dict[str, Any], Depends(get_authenticated_user)],
    client: Annotated[firestore.Client, Depends(get_firestore_client)],
) -> TaskResponse:
    reference = user_tasks(user, client).document()
    data = task.model_dump()
    reference.set(data)
    return TaskResponse(id=reference.id, **data)


@app.patch("/api/tasks/{task_id}", response_model=TaskResponse)
def update_task(
    task_id: str,
    changes: TaskUpdate,
    user: Annotated[dict[str, Any], Depends(get_authenticated_user)],
    client: Annotated[firestore.Client, Depends(get_firestore_client)],
) -> TaskResponse:
    reference = user_tasks(user, client).document(task_id)
    document = reference.get()
    if not document.exists:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")

    data = document.to_dict()
    if data is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    updates = changes.model_dump(exclude_unset=True)
    data.update(updates)
    reference.update(updates)
    return TaskResponse(id=document.id, **data)


@app.delete("/api/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(
    task_id: str,
    user: Annotated[dict[str, Any], Depends(get_authenticated_user)],
    client: Annotated[firestore.Client, Depends(get_firestore_client)],
) -> Response:
    reference = user_tasks(user, client).document(task_id)
    if not reference.get().exists:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    reference.delete()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
