from collections.abc import Iterator
from pathlib import Path
from typing import Annotated, Any

import pytest
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient
from firebase_admin import auth

from main import (
    app,
    bearer_scheme,
    get_authenticated_user,
    get_firestore_client,
)


class FakeSnapshot:
    def __init__(self, document_id: str, data: dict[str, Any] | None) -> None:
        self.id = document_id
        self._data = data
        self.exists = data is not None

    def to_dict(self) -> dict[str, Any] | None:
        return None if self._data is None else dict(self._data)


class FakeDocument:
    def __init__(self, store: dict[tuple[str, str], dict[str, Any]], uid: str, document_id: str) -> None:
        self.store = store
        self.uid = uid
        self.id = document_id

    def set(self, data: dict[str, Any]) -> None:
        self.store[(self.uid, self.id)] = dict(data)

    def get(self) -> FakeSnapshot:
        return FakeSnapshot(self.id, self.store.get((self.uid, self.id)))

    def update(self, changes: dict[str, Any]) -> None:
        self.store[(self.uid, self.id)].update(changes)

    def delete(self) -> None:
        self.store.pop((self.uid, self.id), None)


class FakeCollection:
    def __init__(self, store: dict[tuple[str, str], dict[str, Any]], uid: str) -> None:
        self.store = store
        self.uid = uid

    def document(self, document_id: str | None = None) -> FakeDocument:
        if document_id is None:
            document_id = f"task-{len(self.store) + 1}"
        return FakeDocument(self.store, self.uid, document_id)

    def stream(self) -> Iterator[FakeSnapshot]:
        for (uid, document_id), data in self.store.items():
            if uid == self.uid:
                yield FakeSnapshot(document_id, data)


class FakeUsers:
    def __init__(self, store: dict[tuple[str, str], dict[str, Any]]) -> None:
        self.store = store

    def document(self, uid: str) -> "FakeUser":
        return FakeUser(self.store, uid)


class FakeUser:
    def __init__(self, store: dict[tuple[str, str], dict[str, Any]], uid: str) -> None:
        self.store = store
        self.uid = uid

    def collection(self, _name: str) -> FakeCollection:
        return FakeCollection(self.store, self.uid)


class FakeFirestore:
    def __init__(self) -> None:
        self.store: dict[tuple[str, str], dict[str, Any]] = {}

    def collection(self, _name: str) -> FakeUsers:
        return FakeUsers(self.store)


@pytest.fixture
def client() -> Iterator[TestClient]:
    database = FakeFirestore()

    def authenticated_user(
        credentials: Annotated[HTTPAuthorizationCredentials, Depends(bearer_scheme)],
    ) -> dict[str, str]:
        return {"uid": credentials.credentials}

    app.dependency_overrides[get_authenticated_user] = authenticated_user
    app.dependency_overrides[get_firestore_client] = lambda: database
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_task_crud_and_user_isolation(client: TestClient) -> None:
    task = {
        "subject": "Mathematics",
        "description": "Review algebra",
        "dueAt": 1_900_000_000_000,
        "completedAt": None,
    }

    created = client.post("/api/tasks", headers={"Authorization": "Bearer alice"}, json=task)
    assert created.status_code == 201
    assert created.json() == {"id": "task-1", **task}

    alice_tasks = client.get("/api/tasks", headers={"Authorization": "Bearer alice"})
    bob_tasks = client.get("/api/tasks", headers={"Authorization": "Bearer bob"})
    assert alice_tasks.json() == [created.json()]
    assert bob_tasks.json() == []

    task_id = created.json()["id"]
    updated = client.patch(
        f"/api/tasks/{task_id}",
        headers={"Authorization": "Bearer alice"},
        json={"completedAt": 1_800_000_000_000},
    )
    assert updated.status_code == 200
    assert updated.json()["completedAt"] == 1_800_000_000_000

    deleted = client.delete(f"/api/tasks/{task_id}", headers={"Authorization": "Bearer alice"})
    assert deleted.status_code == 204
    assert client.get("/api/tasks", headers={"Authorization": "Bearer alice"}).json() == []


def test_health_check_does_not_require_firebase_credentials(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_task_validation_and_missing_task(client: TestClient) -> None:
    headers = {"Authorization": "Bearer alice"}
    invalid = client.post(
        "/api/tasks",
        headers=headers,
        json={"subject": "", "description": "Review algebra", "dueAt": 1, "completedAt": None},
    )
    assert invalid.status_code == 422

    missing = client.patch("/api/tasks/missing", headers=headers, json={"subject": "New subject"})
    assert missing.status_code == 404


def test_tasks_require_a_bearer_token(client: TestClient) -> None:
    assert client.get("/api/tasks").status_code == 401


def test_invalid_firebase_token_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("main.get_firebase_app", lambda: object())

    def reject_token(_token: str) -> dict[str, Any]:
        raise auth.InvalidIdTokenError("invalid token")

    monkeypatch.setattr("main.auth.verify_id_token", reject_token)
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials="invalid")

    with pytest.raises(HTTPException) as error:
        get_authenticated_user(credentials)

    assert error.value.status_code == 401


def test_local_service_account_is_used_when_adc_is_not_configured(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import main

    key_path = tmp_path / "serviceAccountKey.json"
    key_path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(main, "__file__", str(tmp_path / "main.py"))
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)

    def missing_app() -> None:
        raise ValueError("The default Firebase app does not exist")

    monkeypatch.setattr(main.firebase_admin, "get_app", missing_app)
    certificate = object()
    expected_app = object()
    monkeypatch.setattr(main.credentials, "Certificate", lambda path: certificate)

    def initialize_app(**kwargs: Any) -> object:
        assert kwargs == {"credential": certificate}
        return expected_app

    monkeypatch.setattr(main.firebase_admin, "initialize_app", initialize_app)
    assert main.get_firebase_app() is expected_app
