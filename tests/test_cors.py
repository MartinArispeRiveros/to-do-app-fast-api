import asyncio
import logging

import httpx
import pytest
from fastapi import FastAPI

import main


def _request(target_app: FastAPI, method: str, url: str, headers=None) -> httpx.Response:
    async def _send():
        transport = httpx.ASGITransport(app=target_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.request(method, url, headers=headers)

    return asyncio.run(_send())


def _build_cors_test_app(raw_origins=None, raw_allow_credentials=None) -> FastAPI:
    test_app = FastAPI()
    main.configure_cors(
        test_app,
        raw_origins=raw_origins,
        raw_allow_credentials=raw_allow_credentials,
    )

    @test_app.get("/")
    async def root():
        return {"ok": True}

    @test_app.post("/todos")
    async def create_todo():
        return {"ok": True}

    return test_app


class TestCorsSettingsParsing:
    def test_defaults_to_localhost_origins_with_credentials(self, monkeypatch):
        monkeypatch.delenv("CORS_ORIGINS", raising=False)
        monkeypatch.delenv("CORS_ALLOW_CREDENTIALS", raising=False)
        origins, allow_creds = main.get_cors_settings()
        assert origins == ["http://localhost:3000", "http://127.0.0.1:3000"]
        assert allow_creds is True

    def test_reads_non_default_values_from_environment_variables(self, monkeypatch):
        monkeypatch.setenv("CORS_ORIGINS", "https://prod.example.com/, https://staging.example.com")
        monkeypatch.setenv("CORS_ALLOW_CREDENTIALS", "false")
        origins, allow_creds = main.get_cors_settings()
        assert origins == ["https://prod.example.com", "https://staging.example.com"]
        assert allow_creds is False

    def test_parses_comma_separated_origins_and_strips_trailing_slashes(self):
        origins, allow_creds = main.get_cors_settings(
            raw_origins=" https://app.example.com/ , https://admin.example.com ",
            raw_allow_credentials="true",
        )
        assert origins == ["https://app.example.com", "https://admin.example.com"]
        assert allow_creds is True

    @pytest.mark.parametrize("raw_origins", ["   ", " , , ", "/", "///", " / , /// "])
    def test_empty_and_slash_only_origins_fall_back_to_default(self, raw_origins):
        assert main.get_cors_settings(raw_origins=raw_origins)[0] == main.DEFAULT_CORS_ORIGINS

    def test_drops_slash_only_entry_from_mixed_origins(self):
        origins, _ = main.get_cors_settings(raw_origins="https://app.example.com, /, ///")
        assert origins == ["https://app.example.com"]

    def test_wildcard_forces_allow_credentials_false_and_logs_warning(self, caplog):
        with caplog.at_level(logging.WARNING, logger="main"):
            origins, allow_creds = main.get_cors_settings(
                raw_origins="*", raw_allow_credentials="true"
            )
        assert origins == ["*"]
        assert allow_creds is False
        assert "disabling allow_credentials" in caplog.text

    def test_mixed_wildcard_also_disables_credentials(self):
        origins, allow_creds = main.get_cors_settings(
            raw_origins="https://app.example.com, *", raw_allow_credentials="true"
        )
        assert "*" in origins
        assert allow_creds is False

    @pytest.mark.parametrize(
        ("raw_value", "expected"),
        [(" True ", True), ("TRUE", True), ("false", False), (" FALSE ", False), ("", False)],
    )
    def test_allow_credentials_whitespace_and_case_handling(self, raw_value, expected):
        _, allow_creds = main.get_cors_settings(
            raw_origins="https://app.example.com", raw_allow_credentials=raw_value
        )
        assert allow_creds is expected


class TestCorsMiddlewareBehavior:
    def test_default_config_allows_configured_origin_and_blocks_disallowed_origin(self, monkeypatch):
        monkeypatch.delenv("CORS_ORIGINS", raising=False)
        monkeypatch.delenv("CORS_ALLOW_CREDENTIALS", raising=False)
        test_app = _build_cors_test_app()

        allowed = _request(test_app, "GET", "/", headers={"Origin": "http://localhost:3000"})
        assert allowed.status_code == 200
        assert allowed.headers.get("access-control-allow-origin") == "http://localhost:3000"
        assert allowed.headers.get("access-control-allow-credentials") == "true"

        disallowed = _request(test_app, "GET", "/", headers={"Origin": "https://evil.example.com"})
        assert disallowed.status_code == 200
        assert "access-control-allow-origin" not in disallowed.headers

    def test_preflight_allows_configured_origin_and_rejects_disallowed_origin(self, monkeypatch):
        monkeypatch.setenv("CORS_ORIGINS", "https://app.example.com")
        monkeypatch.setenv("CORS_ALLOW_CREDENTIALS", "true")
        test_app = _build_cors_test_app()

        preflight_ok = _request(
            test_app,
            "OPTIONS",
            "/todos",
            headers={
                "Origin": "https://app.example.com",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert preflight_ok.status_code == 200
        assert preflight_ok.headers.get("access-control-allow-origin") == "https://app.example.com"
        assert preflight_ok.headers.get("access-control-allow-credentials") == "true"

        preflight_bad = _request(
            test_app,
            "OPTIONS",
            "/todos",
            headers={
                "Origin": "https://evil.example.com",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert preflight_bad.status_code == 400
        assert "access-control-allow-origin" not in preflight_bad.headers

    def test_wildcard_config_never_sends_allow_credentials(self):
        test_app = _build_cors_test_app(raw_origins="*", raw_allow_credentials="true")

        resp = _request(test_app, "GET", "/", headers={"Origin": "https://any.example.com"})
        assert resp.status_code == 200
        assert resp.headers.get("access-control-allow-origin") == "*"
        assert "access-control-allow-credentials" not in resp.headers

    def test_mixed_wildcard_config_never_sends_allow_credentials(self):
        test_app = _build_cors_test_app(
            raw_origins="https://app.example.com, *",
            raw_allow_credentials="true",
        )

        resp = _request(test_app, "GET", "/", headers={"Origin": "https://app.example.com"})
        assert resp.status_code == 200
        assert resp.headers.get("access-control-allow-origin") == "*"
        assert "access-control-allow-credentials" not in resp.headers
