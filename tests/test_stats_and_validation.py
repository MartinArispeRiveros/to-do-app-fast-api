import asyncio
import logging
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from bson import ObjectId
from pydantic import ValidationError

from crud import TodoCRUD
from main import app
from models import Todo, TodoCreate, TodoResponse, TodoUpdate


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

    def test_title_max_length_boundary_after_stripping(self):
        padded_100 = f"  {'a' * 100}  "
        assert len(TodoCreate(title=padded_100).title) == 100
        assert len(TodoUpdate(title=padded_100).title) == 100

        too_long = "a" * 101
        with pytest.raises(ValidationError):
            TodoCreate(title=too_long)
        with pytest.raises(ValidationError):
            TodoUpdate(title=too_long)

    def test_normalizes_and_deduplicates_tags(self):
        created = TodoCreate(title="Task", tags=[" work ", "work", "", "   ", "urgent", "work"])
        updated = TodoUpdate(tags=["  a", "b ", "a", "", "\t"])
        assert created.tags == ["work", "urgent"]
        assert updated.tags == ["a", "b"]

    @pytest.mark.parametrize("bad_tags", ["work", 123, [123], ["ok", None]])
    def test_rejects_non_list_or_non_string_tags(self, bad_tags):
        with pytest.raises(ValidationError):
            TodoCreate(title="Task", tags=bad_tags)
        with pytest.raises(ValidationError):
            TodoUpdate(tags=bad_tags)

    def test_api_rejects_whitespace_title_and_invalid_tags_with_422(self):
        assert _request("POST", "/todos", json={"title": "   "}).status_code == 422
        assert _request("PUT", f"/todos/{ObjectId()}", json={"title": "   "}).status_code == 422
        assert _request("POST", "/todos", json={"title": "a" * 101}).status_code == 422
        assert _request("POST", "/todos", json={"title": "Task", "tags": [123]}).status_code == 422
        assert _request("PUT", f"/todos/{ObjectId()}", json={"tags": "work"}).status_code == 422

    def test_api_trims_title_and_deduplicates_tags_end_to_end(self):
        oid = str(ObjectId())
        now = datetime(2026, 11, 28, 0, 0)

        async def echo_create(todo: TodoCreate):
            return TodoResponse(
                id=oid,
                title=todo.title,
                description=todo.description,
                completed=todo.completed,
                priority=todo.priority,
                due_date=todo.due_date,
                tags=todo.tags,
                created_at=now,
                updated_at=now,
            )

        async def echo_update(_id: str, todo: TodoUpdate):
            return TodoResponse(
                id=oid,
                title=todo.title or "fallback",
                description=todo.description,
                completed=False,
                priority="medium",
                due_date=todo.due_date,
                tags=todo.tags or [],
                created_at=now,
                updated_at=now,
            )

        with patch("main.TodoCRUD.create_todo", new=AsyncMock(side_effect=echo_create)):
            post_resp = _request(
                "POST",
                "/todos",
                json={"title": "  Clean room  ", "tags": [" home ", "home", "", "urgent"]},
            )
        assert post_resp.status_code == 200
        assert post_resp.json()["title"] == "Clean room"
        assert post_resp.json()["tags"] == ["home", "urgent"]

        with patch("main.TodoCRUD.update_todo", new=AsyncMock(side_effect=echo_update)):
            put_resp = _request(
                "PUT",
                f"/todos/{oid}",
                json={"title": "  Deep clean  ", "tags": ["  chore ", "chore", "   "]},
            )
        assert put_resp.status_code == 200
        assert put_resp.json()["title"] == "Deep clean"
        assert put_resp.json()["tags"] == ["chore"]


class TestAtomicStatsAndErrorHandling:
    def test_get_todos_stats_pipeline_structure_and_edge_cases(self):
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

        async def run(col):
            async def fake_get_col():
                return col

            with patch("crud.get_todos_collection", fake_get_col):
                return await TodoCRUD.get_todos_stats()

        # Verify pipeline shape and rounding (1/3 -> 33.33)
        col_one_third = FakeCollection([{"_id": None, "total": 3, "completed": 1}])
        stats = asyncio.run(run(col_one_third))
        assert stats == {"total": 3, "completed": 1, "pending": 2, "completion_rate": 33.33}
        assert col_one_third.pipelines == [
            [
                {
                    "$group": {
                        "_id": None,
                        "total": {"$sum": 1},
                        "completed": {
                            "$sum": {"$cond": [{"$eq": ["$completed", True]}, 1, 0]}
                        },
                    }
                }
            ]
        ]

        # Rounding up (2/3 -> 66.67)
        col_two_thirds = FakeCollection([{"_id": None, "total": 3, "completed": 2}])
        assert asyncio.run(run(col_two_thirds)) == {
            "total": 3,
            "completed": 2,
            "pending": 1,
            "completion_rate": 66.67,
        }

        # 0% completed
        col_zero_completed = FakeCollection([{"_id": None, "total": 4, "completed": 0}])
        assert asyncio.run(run(col_zero_completed)) == {
            "total": 4,
            "completed": 0,
            "pending": 4,
            "completion_rate": 0.0,
        }

        # Empty collection
        col_empty = FakeCollection([])
        assert asyncio.run(run(col_empty)) == {
            "total": 0,
            "completed": 0,
            "pending": 0,
            "completion_rate": 0,
        }

    def test_stats_endpoint_uses_atomic_stats_and_sanitizes_errors(self, caplog):
        expected = {"total": 4, "completed": 1, "pending": 3, "completion_rate": 25.0}
        with patch("main.TodoCRUD.get_todos_stats", new=AsyncMock(return_value=expected)):
            ok = _request("GET", "/todos/stats/count")
        assert ok.status_code == 200
        assert ok.json() == expected

        with (
            caplog.at_level(logging.ERROR, logger="main"),
            patch(
                "main.TodoCRUD.get_todos_stats",
                new=AsyncMock(side_effect=RuntimeError("secret driver error")),
            ),
        ):
            err = _request("GET", "/todos/stats/count")
        assert err.status_code == 500
        assert err.json()["detail"] == "Error fetching stats"
        assert "secret driver error" not in err.json()["detail"]
        assert "Error fetching todo stats" in caplog.text

    def test_get_and_delete_todo_log_and_sanitize_unexpected_errors(self, caplog):
        oid = str(ObjectId())
        with (
            caplog.at_level(logging.ERROR, logger="main"),
            patch(
                "main.TodoCRUD.get_todo",
                new=AsyncMock(side_effect=RuntimeError("internal db host")),
            ),
        ):
            get_err = _request("GET", f"/todos/{oid}")
        assert get_err.status_code == 500
        assert get_err.json()["detail"] == "Error fetching todo"
        assert "internal db host" not in get_err.json()["detail"]

        with (
            caplog.at_level(logging.ERROR, logger="main"),
            patch(
                "main.TodoCRUD.delete_todo",
                new=AsyncMock(side_effect=RuntimeError("internal db host")),
            ),
        ):
            del_err = _request("DELETE", f"/todos/{oid}")
        assert del_err.status_code == 500
        assert del_err.json()["detail"] == "Error deleting todo"
        assert "internal db host" not in del_err.json()["detail"]

    def test_get_and_delete_todo_still_return_404_when_missing(self):
        oid = str(ObjectId())
        with patch("main.TodoCRUD.get_todo", new=AsyncMock(return_value=None)):
            assert _request("GET", f"/todos/{oid}").status_code == 404

        with patch("main.TodoCRUD.delete_todo", new=AsyncMock(return_value=False)):
            assert _request("DELETE", f"/todos/{oid}").status_code == 404

    def test_create_todo_sets_bson_millisecond_timestamps_without_second_query(self):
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
        assert resp.created_at.tzinfo == timezone.utc
        assert resp.updated_at.tzinfo == timezone.utc
        assert resp.created_at.microsecond % 1000 == 0
        col.find_one.assert_not_awaited()

    def test_todo_model_default_timestamps_are_timezone_aware_utc(self):
        todo = Todo(title="Timezone-aware task")
        assert todo.created_at.tzinfo == timezone.utc
        assert todo.updated_at.tzinfo == timezone.utc
