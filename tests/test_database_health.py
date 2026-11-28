import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

import database
from main import app


def _request(method: str, url: str, **kwargs) -> httpx.Response:
    async def _send():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.request(method, url, **kwargs)

    return asyncio.run(_send())


class FakeMotorClient:
    def __init__(self, ping_side_effect=None):
        self.closed = False
        self.admin = MagicMock()
        self.admin.command = AsyncMock(side_effect=ping_side_effect)
        self._dbs = {}

    def __getitem__(self, name):
        return self._dbs.setdefault(name, MagicMock(name=f"db:{name}"))

    def close(self):
        self.closed = True


class TestDatabaseRetryAndReconnect:
    def setup_method(self):
        database.db.client = None
        database.db.database = None

    def teardown_method(self):
        database.db.client = None
        database.db.database = None

    def test_connect_retries_and_recovers_after_transient_failure(self):
        attempts = []

        def fake_factory(*args, **kwargs):
            idx = len(attempts)
            attempts.append(idx)
            if idx == 0:
                return FakeMotorClient(ping_side_effect=RuntimeError("Mongo starting up"))
            return FakeMotorClient(ping_side_effect=None)

        with patch("database.AsyncIOMotorClient", side_effect=fake_factory):
            ok = asyncio.run(database.connect_to_mongo(max_retries=3, retry_delay=0))

        assert ok is True
        assert len(attempts) == 2
        assert database.db.client is not None
        assert database.db.database is not None

    def test_connect_returns_false_after_exhausting_retries(self):
        clients = []

        def fake_factory(*args, **kwargs):
            client = FakeMotorClient(ping_side_effect=RuntimeError("unreachable"))
            clients.append(client)
            return client

        with patch("database.AsyncIOMotorClient", side_effect=fake_factory):
            ok = asyncio.run(database.connect_to_mongo(max_retries=2, retry_delay=0))

        assert ok is False
        assert len(clients) == 2
        assert all(c.closed for c in clients)
        assert database.db.client is None
        assert database.db.database is None

    def test_ping_database_detects_post_startup_outage_and_reconnects(self):
        client = FakeMotorClient(ping_side_effect=RuntimeError("connection lost"))
        database.db.client = client
        database.db.database = client["todo_app"]

        assert asyncio.run(database.ping_database()) is False

        # When disconnected, ping_database attempts to reconnect
        database.db.client = None
        database.db.database = None
        with patch("database.connect_to_mongo", new=AsyncMock(return_value=True)) as mock_conn:
            assert asyncio.run(database.ping_database()) is True
            mock_conn.assert_awaited_once()

    def test_close_mongo_connection_resets_references(self):
        client = FakeMotorClient()
        database.db.client = client
        database.db.database = client["todo_app"]

        asyncio.run(database.close_mongo_connection())

        assert client.closed is True
        assert database.db.client is None
        assert database.db.database is None

    def test_redact_mongodb_url_masks_password(self):
        masked = database._redact_mongodb_url(
            "mongodb://admin:supersecret@mongodb:27017/todo_app?authSource=admin"
        )
        assert "supersecret" not in masked
        assert "admin:***@" in masked


class TestHealthAndAutoReconnectAPI:
    def test_health_returns_503_when_database_disconnected(self):
        app.state.db_connected = True
        with patch("main.ping_database", new=AsyncMock(return_value=False)):
            resp = _request("GET", "/health")

        assert resp.status_code == 503
        assert resp.json() == {
            "status": "unhealthy",
            "database": "disconnected",
            "api": "running",
        }
        assert app.state.db_connected is False

    def test_health_returns_200_when_database_connected(self):
        app.state.db_connected = False
        with patch("main.ping_database", new=AsyncMock(return_value=True)):
            resp = _request("GET", "/health")

        assert resp.status_code == 200
        assert resp.json() == {
            "status": "healthy",
            "database": "connected",
            "api": "running",
        }
        assert app.state.db_connected is True

    def test_endpoint_recovers_automatically_when_db_becomes_available(self):
        app.state.db_connected = False
        with (
            patch("main.connect_to_mongo", new=AsyncMock(return_value=True)) as mock_conn,
            patch("main.TodoCRUD.get_todos", new=AsyncMock(return_value=[])),
        ):
            resp = _request("GET", "/todos")

        assert resp.status_code == 200
        assert resp.json() == []
        assert app.state.db_connected is True
        mock_conn.assert_awaited_once()

    def test_endpoint_returns_503_when_reconnect_fails(self):
        app.state.db_connected = False
        with patch("main.connect_to_mongo", new=AsyncMock(return_value=False)):
            resp = _request("GET", "/todos")

        assert resp.status_code == 503
        assert app.state.db_connected is False


class TestMongoSrvDependency:
    def test_requirements_includes_dnspython_and_pymongo_srv(self):
        req_text = (Path(__file__).resolve().parent.parent / "requirements.txt").read_text(
            encoding="utf-8"
        )
        assert "pymongo[srv]==" in req_text
        assert "dnspython==" in req_text
