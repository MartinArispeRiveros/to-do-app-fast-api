import asyncio
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from pydantic import ValidationError

from main import app
from models import TodoCreate, TodoResponse, TodoUpdate


def _request(method: str, url: str, **kwargs) -> httpx.Response:
    async def _send():
        app.state.db_connected = True
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.request(method, url, **kwargs)

    return asyncio.run(_send())


class TestDueDateValidationModels:
    def test_accepts_yyyy_mm_dd_on_create_and_update(self):
        created = TodoCreate(title="Test", due_date="2026-11-22")
        updated = TodoUpdate(due_date="2026-11-22")
        assert created.due_date == datetime(2026, 11, 22, 0, 0)
        assert updated.due_date == datetime(2026, 11, 22, 0, 0)

    def test_accepts_padded_yyyy_mm_dd(self):
        created = TodoCreate(title="Test", due_date="  2026-11-22  ")
        assert created.due_date == datetime(2026, 11, 22, 0, 0)

    def test_accepts_full_iso_datetimes(self):
        naive = TodoCreate(title="Test", due_date="2026-11-22T14:30:00")
        aware = TodoUpdate(due_date="2026-11-22T14:30:00Z")
        assert naive.due_date == datetime(2026, 11, 22, 14, 30)
        assert aware.due_date == datetime(2026, 11, 22, 14, 30, tzinfo=timezone.utc)

    @pytest.mark.parametrize("raw", [None, "", "   ", "\t\n"])
    def test_normalizes_empty_and_whitespace_to_none(self, raw):
        assert TodoCreate(title="Test", due_date=raw).due_date is None
        assert TodoUpdate(due_date=raw).due_date is None

    def test_converts_python_date_to_datetime(self):
        created = TodoCreate(title="Test", due_date=date(2026, 11, 22))
        updated = TodoUpdate(due_date=date(2026, 11, 22))
        assert type(created.due_date) is datetime
        assert created.due_date == datetime(2026, 11, 22, 0, 0)
        assert type(updated.due_date) is datetime
        assert updated.due_date == datetime(2026, 11, 22, 0, 0)

    @pytest.mark.parametrize("bad_date", ["2026-02-30", "2026-13-01", "not-a-date"])
    def test_rejects_invalid_dates(self, bad_date):
        with pytest.raises(ValidationError):
            TodoCreate(title="Test", due_date=bad_date)
        with pytest.raises(ValidationError):
            TodoUpdate(due_date=bad_date)


class TestDueDateValidationAPI:
    def _make_response(self, due_date):
        now = datetime(2026, 11, 22, 0, 0)
        return TodoResponse(
            id="507f1f77bcf86cd799439011",
            title="Test",
            description=None,
            completed=False,
            priority="medium",
            due_date=due_date,
            tags=[],
            created_at=now,
            updated_at=now,
        )

    def test_post_todo_accepts_date_only_string(self):
        expected = self._make_response(datetime(2026, 11, 22, 0, 0))
        with patch("main.TodoCRUD.create_todo", new=AsyncMock(return_value=expected)) as mock_create:
            resp = _request("POST", "/todos", json={"title": "Test", "due_date": "2026-11-22"})
        assert resp.status_code == 200
        assert resp.json()["due_date"] == "2026-11-22T00:00:00"
        assert mock_create.call_args.args[0].due_date == datetime(2026, 11, 22, 0, 0)

    def test_post_todo_normalizes_whitespace_due_date(self):
        expected = self._make_response(None)
        with patch("main.TodoCRUD.create_todo", new=AsyncMock(return_value=expected)) as mock_create:
            resp = _request("POST", "/todos", json={"title": "Test", "due_date": "   "})
        assert resp.status_code == 200
        assert mock_create.call_args.args[0].due_date is None

    def test_put_todo_accepts_date_only_and_rejects_invalid_date(self):
        expected = self._make_response(datetime(2026, 12, 1, 0, 0))
        with patch("main.TodoCRUD.update_todo", new=AsyncMock(return_value=expected)):
            ok = _request("PUT", "/todos/507f1f77bcf86cd799439011", json={"due_date": "2026-12-01"})
        assert ok.status_code == 200

        bad = _request("PUT", "/todos/507f1f77bcf86cd799439011", json={"due_date": "2026-02-30"})
        assert bad.status_code == 422
