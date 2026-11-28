import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from bson import ObjectId
from pydantic import ValidationError

from crud import TodoCRUD
from main import app
from models import TodoCreate, TodoUpdate


def _request(method: str, url: str, **kwargs) -> httpx.Response:
    async def _send():
        app.state.db_connected = True
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.request(method, url, **kwargs)

    return asyncio.run(_send())


class TestInputValidation:
    @pytest.mark.parametrize("bad_title", ["", "   ", "\t\n"])
    def test_rejects_empty_and_whitespace_only_titles(self, bad_title):
        with pytest.raises(ValidationError):
            TodoCreate(title=bad_title)
        with pytest.raises(ValidationError):
            TodoUpdate(title=bad_title)

    def test_trims_title_whitespace(self):
        assert TodoCreate(title="  Buy groceries  ").title == "Buy groceries"
        assert TodoUpdate(title="  Updated title  ").title == "Updated title"

    def test_normalizes_and_deduplicates_tags(self):
        created = TodoCreate(title="Task", tags=[" work ", "work", "", "   ", "urgent", "work"])
        updated = TodoUpdate(tags=["  a", "b ", "a", "", "\t"])
        assert created.tags == ["work", "urgent"]
        assert updated.tags == ["a", "b"]

    def test_api_rejects_whitespace_title_with_422(self):
        post_resp = _request("POST", "/todos", json={"title": "   "})
        put_resp = _request("PUT", f"/todos/{ObjectId()}", json={"title": "   "})
        assert post_resp.status_code == 422
        assert put_resp.status_code == 422


class TestAtomicStatsAndErrorHandling:
    def test_get_todos_stats_uses_single_aggregation(self):
        class FakeAggCursor:
            def __init__(self, rows):
                self._rows = rows

            async def to_list(self, length):
                return self._rows

        class FakeCollection:
            def __init__(self, rows):
                self._rows = rows
                self.pipelines = []

            def aggregate(self, pipeline):
                self.pipelines.append(pipeline)
                return FakeAggCursor(self._rows)

        col_nonempty = FakeCollection([{"_id": None, "total": 5, "completed": 2}])
        col_empty = FakeCollection([])

        async def run(col):
            async def fake_get_col():
                return col

            with patch("crud.get_todos_collection", fake_get_col):
                return await TodoCRUD.get_todos_stats()

        stats = asyncio.run(run(col_nonempty))
        assert stats == {"total": 5, "completed": 2, "pending": 3, "completion_rate": 40.0}
        assert len(col_nonempty.pipelines) == 1

        empty_stats = asyncio.run(run(col_empty))
        assert empty_stats == {"total": 0, "completed": 0, "pending": 0, "completion_rate": 0}
        assert len(col_empty.pipelines) == 1

    def test_stats_endpoint_uses_atomic_stats_and_handles_errors(self):
        expected = {"total": 4, "completed": 1, "pending": 3, "completion_rate": 25.0}
        with patch("main.TodoCRUD.get_todos_stats", new=AsyncMock(return_value=expected)):
            ok = _request("GET", "/todos/stats/count")
        assert ok.status_code == 200
        assert ok.json() == expected

        with patch("main.TodoCRUD.get_todos_stats", new=AsyncMock(side_effect=RuntimeError("boom"))):
            err = _request("GET", "/todos/stats/count")
        assert err.status_code == 500
        assert "Error fetching stats" in err.json()["detail"]

    def test_get_and_delete_todo_handle_unexpected_errors_with_500(self):
        oid = str(ObjectId())
        with patch("main.TodoCRUD.get_todo", new=AsyncMock(side_effect=RuntimeError("db down"))):
            get_err = _request("GET", f"/todos/{oid}")
        assert get_err.status_code == 500
        assert "Error fetching todo" in get_err.json()["detail"]

        with patch("main.TodoCRUD.delete_todo", new=AsyncMock(side_effect=RuntimeError("db down"))):
            del_err = _request("DELETE", f"/todos/{oid}")
        assert del_err.status_code == 500
        assert "Error deleting todo" in del_err.json()["detail"]

    def test_get_and_delete_todo_still_return_404_when_missing(self):
        oid = str(ObjectId())
        with patch("main.TodoCRUD.get_todo", new=AsyncMock(return_value=None)):
            assert _request("GET", f"/todos/{oid}").status_code == 404

        with patch("main.TodoCRUD.delete_todo", new=AsyncMock(return_value=False)):
            assert _request("DELETE", f"/todos/{oid}").status_code == 404

    def test_create_todo_sets_identical_timestamps_without_second_query(self):
        inserted_id = ObjectId()
        col = MagicMock()
        col.insert_one = AsyncMock(return_value=MagicMock(inserted_id=inserted_id))
        col.find_one = AsyncMock()

        async def fake_get_col():
            return col

        async def run():
            with patch("crud.get_todos_collection", fake_get_col):
                return await TodoCRUD.create_todo(TodoCreate(title="  New Task  ", tags=["a", "a"]))

        resp = asyncio.run(run())
        assert resp.id == str(inserted_id)
        assert resp.title == "New Task"
        assert resp.tags == ["a"]
        assert resp.created_at == resp.updated_at
        col.find_one.assert_not_awaited()
