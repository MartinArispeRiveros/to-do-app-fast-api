import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from bson import ObjectId
from pydantic import ValidationError

from main import app
from models import TodoUpdate


def _request(method: str, url: str, **kwargs) -> httpx.Response:
    async def _send():
        app.state.db_connected = True
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.request(method, url, **kwargs)

    return asyncio.run(_send())


class FakeCollection:
    def __init__(self, docs):
        self.docs = {d["_id"]: dict(d) for d in docs}
        self.update_calls = 0

    async def find_one(self, query):
        doc = self.docs.get(query["_id"])
        return dict(doc) if doc else None

    async def find_one_and_update(self, query, update, return_document=None):
        self.update_calls += 1
        doc = self.docs.get(query["_id"])
        if not doc:
            return None
        doc.update(update.get("$set", {}))
        return dict(doc)


def _sample_doc(oid=None):
    created = datetime(2026, 11, 20, 12, 0, 0)
    return {
        "_id": oid or ObjectId(),
        "title": "Original",
        "description": "Has description",
        "completed": False,
        "priority": "high",
        "due_date": datetime(2026, 12, 1, 0, 0, 0),
        "tags": ["work"],
        "created_at": created,
        "updated_at": created,
    }


class TestTodoUpdateModels:
    def test_allows_clearing_description_and_due_date_with_none(self):
        update = TodoUpdate(description=None, due_date=None)
        assert update.model_dump(exclude_unset=True) == {
            "description": None,
            "due_date": None,
        }

    @pytest.mark.parametrize("field", ["title", "completed", "priority", "tags"])
    def test_rejects_explicit_none_for_non_nullable_fields(self, field):
        with pytest.raises(ValidationError):
            TodoUpdate(**{field: None})


class TestTodoUpdateCRUDAndAPI:
    def test_clear_description_and_due_date_via_api(self):
        oid = ObjectId()
        col = FakeCollection([_sample_doc(oid)])

        async def fake_col():
            return col

        with patch("crud.get_todos_collection", fake_col):
            resp = _request("PUT", f"/todos/{oid}", json={"description": None, "due_date": None})

        assert resp.status_code == 200
        body = resp.json()
        assert body["description"] is None
        assert body["due_date"] is None
        assert body["title"] == "Original"
        assert body["created_at"] == "2026-11-20T12:00:00Z"
        assert body["updated_at"].endswith("Z")
        written_updated_at = col.docs[oid]["updated_at"]
        assert written_updated_at.tzinfo == timezone.utc
        assert written_updated_at.microsecond % 1000 == 0
        assert col.update_calls == 1

    def test_empty_noop_update_returns_200_and_preserves_updated_at(self):
        oid = ObjectId()
        doc = _sample_doc(oid)
        expected_updated_at = "2026-11-20T12:00:00Z"
        col = FakeCollection([doc])

        async def fake_col():
            return col

        with patch("crud.get_todos_collection", fake_col):
            resp = _request("PUT", f"/todos/{oid}", json={})

        assert resp.status_code == 200
        assert resp.json()["updated_at"] == expected_updated_at
        assert col.update_calls == 0

    def test_unchanged_fields_noop_update_returns_200_and_preserves_updated_at(self):
        oid = ObjectId()
        doc = _sample_doc(oid)
        expected_updated_at = "2026-11-20T12:00:00Z"
        col = FakeCollection([doc])

        async def fake_col():
            return col

        payload = {
            "title": "Original",
            "description": "Has description",
            "completed": False,
            "priority": "high",
            "due_date": "2026-12-01T00:00:00",
            "tags": ["work"],
        }
        with patch("crud.get_todos_collection", fake_col):
            resp = _request("PUT", f"/todos/{oid}", json=payload)

        assert resp.status_code == 200
        assert resp.json()["updated_at"] == expected_updated_at
        assert col.update_calls == 0

    def test_unknown_and_invalid_ids_return_404(self):
        col = FakeCollection([])

        async def fake_col():
            return col

        with patch("crud.get_todos_collection", fake_col):
            missing_empty = _request("PUT", f"/todos/{ObjectId()}", json={})
            missing_update = _request("PUT", f"/todos/{ObjectId()}", json={"title": "New"})
            invalid_id = _request("PUT", "/todos/not-an-objectid", json={"title": "New"})

        assert missing_empty.status_code == 404
        assert missing_update.status_code == 404
        assert invalid_id.status_code == 404

    @pytest.mark.parametrize("field", ["title", "completed", "priority", "tags"])
    def test_api_rejects_null_for_non_nullable_fields_with_422(self, field):
        resp = _request("PUT", f"/todos/{ObjectId()}", json={field: None})
        assert resp.status_code == 422

    def test_api_handles_unexpected_crud_errors_with_500(self):
        with patch("main.TodoCRUD.update_todo", new=AsyncMock(side_effect=RuntimeError("db boom"))):
            resp = _request("PUT", f"/todos/{ObjectId()}", json={"title": "Updated"})
        assert resp.status_code == 500
        assert "Error updating todo" in resp.json()["detail"]
