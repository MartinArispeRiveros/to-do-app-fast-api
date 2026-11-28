import asyncio
import logging
from datetime import datetime
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from bson import ObjectId
from pydantic import ValidationError

from crud import TodoCRUD
from main import app
from models import TodoCreate, TodoResponse, TodoUpdate


def _request(method: str, url: str, **kwargs) -> httpx.Response:
    async def _send():
        app.state.db_connected = True
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.request(method, url, **kwargs)

    return asyncio.run(_send())


class TestPriorityValidationModels:
    def test_omitted_priority_defaults_to_medium_on_create_and_none_on_update(self):
        assert TodoCreate(title="Test").priority == "medium"
        assert TodoUpdate(title="Updated").priority is None

    @pytest.mark.parametrize("priority", ["low", "medium", "high"])
    def test_accepts_valid_priorities(self, priority):
        assert TodoCreate(title="Test", priority=priority).priority == priority
        assert TodoUpdate(priority=priority).priority == priority

    @pytest.mark.parametrize("bad_priority", [None, "", "urgent", "HIGH"])
    def test_rejects_null_empty_and_invalid_priorities(self, bad_priority):
        with pytest.raises(ValidationError):
            TodoCreate(title="Test", priority=bad_priority)
        with pytest.raises(ValidationError):
            TodoUpdate(priority=bad_priority)


class TestPriorityCRUD:
    @pytest.mark.parametrize("raw_priority", [None, "", "corrupted", "MISSING"])
    def test_format_todo_response_logs_warning_and_falls_back_to_medium(self, raw_priority, caplog):
        now = datetime(2026, 11, 28, 0, 0)
        doc = {
            "_id": ObjectId(),
            "title": "Legacy todo",
            "completed": False,
            "created_at": now,
            "updated_at": now,
        }
        if raw_priority != "MISSING":
            doc["priority"] = raw_priority

        with caplog.at_level(logging.WARNING, logger="crud"):
            resp = TodoCRUD._format_todo_response(doc)

        assert resp.priority == "medium"
        assert "defaulting to 'medium'" in caplog.text

    def test_get_todos_medium_filter_includes_legacy_fallback_documents(self):
        captured_filters = []
        now = datetime(2026, 11, 28, 0, 0)
        legacy_doc = {
            "_id": ObjectId(),
            "title": "Legacy",
            "completed": False,
            "priority": None,
            "created_at": now,
            "updated_at": now,
        }

        class FakeCursor:
            def skip(self, _):
                return self

            def limit(self, _):
                return self

            def sort(self, *_):
                return self

            async def to_list(self, length):
                return [legacy_doc]

        class FakeCollection:
            def find(self, filter_dict):
                captured_filters.append(filter_dict)
                return FakeCursor()

        async def fake_get_col():
            return FakeCollection()

        async def run():
            with patch("crud.get_todos_collection", fake_get_col):
                med = await TodoCRUD.get_todos(priority="medium")
                high = await TodoCRUD.get_todos(priority="high")
                return med, high

        med, _ = asyncio.run(run())
        assert med[0].priority == "medium"
        assert captured_filters[0] == {"priority": {"$nin": ["low", "high"]}}
        assert captured_filters[1] == {"priority": "high"}


class TestPriorityAPI:
    def _sample_response(self, priority="medium"):
        now = datetime(2026, 11, 28, 0, 0)
        return TodoResponse(
            id="507f1f77bcf86cd799439011",
            title="Test",
            description=None,
            completed=False,
            priority=priority,
            due_date=None,
            tags=[],
            created_at=now,
            updated_at=now,
        )

    @pytest.mark.parametrize("bad_priority", [None, "", "urgent"])
    def test_post_and_put_reject_invalid_priority_with_422(self, bad_priority):
        post_resp = _request("POST", "/todos", json={"title": "Test", "priority": bad_priority})
        put_resp = _request(
            "PUT", "/todos/507f1f77bcf86cd799439011", json={"priority": bad_priority}
        )
        assert post_resp.status_code == 422
        assert put_resp.status_code == 422

    @pytest.mark.parametrize("query", ["?priority=", "?priority=urgent"])
    def test_get_todos_rejects_empty_and_invalid_priority_with_422(self, query):
        resp = _request("GET", f"/todos{query}")
        assert resp.status_code == 422

    def test_get_todos_accepts_valid_priority(self):
        expected = [self._sample_response("high")]
        with patch("main.TodoCRUD.get_todos", new=AsyncMock(return_value=expected)) as mock_get:
            resp = _request("GET", "/todos?priority=high")
        assert resp.status_code == 200
        assert mock_get.call_args.kwargs["priority"] == "high"
