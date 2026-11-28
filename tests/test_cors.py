import asyncio
import logging

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import main


def _request(target_app: FastAPI, method: str, url: str, headers=None) -> httpx.Response:
    async def _send():
        transport = httpx.ASGITransport(app=target_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.request(method, url, headers=headers)

    return asyncio.run(_send())


class TestCorsSettingsParsing:
    def test_defaults_to_localhost_origins_with_credentials(self, monkeypatch):
        monkeypatch.delenv("CORS_ORIGINS", raising=False)
        monkeypatch.delenv("CORS_ALLOW_CREDENTIALS", raising=False)
        origins, allow_creds = main.get_cors_settings()
        assert origins == ["http://localhost:3000", "http://127.0.0.1:3000"]
        assert allow_creds is True

    def test_parses_comma_separated_origins_and_strips_trailing_slashes(self):
        origins, allow_creds = main.get_cors_settings(
            raw_origins=" https://app.example.com/ , https://admin.example.com ",
            raw_allow_credentials="true",
        )
        assert origins == ["https://app.example.com", "https://admin.example.com"]
        assert allow_creds is True

    def test_whitespace_or_empty_origins_falls_back_to_default(self):
        assert main.get_cors_settings(raw_origins="   ")[0] == main.DEFAULT_CORS_ORIGINS
        assert main.get_cors_settings(raw_origins=" , , ")[0] == main.DEFAULT_CORS_ORIGINS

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

    def test_explicit_allow_credentials_false(self):
        origins, allow_creds = main.get_cors_settings(
            raw_origins="https://app.example.com", raw_allow_credentials="false"
        )
        assert origins == ["https://app.example.com"]
        assert allow_creds is False


class TestCorsMiddlewareBehavior:
    def test_default_app_allows_configured_origin_and_blocks_disallowed_origin(self):
        allowed = _request(main.app, "GET", "/", headers={"Origin": "http://localhost:3000"})
        assert allowed.status_code == 200
        assert allowed.headers.get("access-control-allow-origin") == "http://localhost:3000"
        assert allowed.headers.get("access-control-allow-credentials") == "true"

        disallowed = _request(main.app, "GET", "/", headers={"Origin": "https://evil.example.com"})
        assert disallowed.status_code == 200
        assert "access-control-allow-origin" not in disallowed.headers

    def test_preflight_allows_configured_origin_and_rejects_disallowed_origin(self):
        preflight_ok = _request(
            main.app,
            "OPTIONS",
            "/todos",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert preflight_ok.status_code == 200
        assert preflight_ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
        assert preflight_ok.headers.get("access-control-allow-credentials") == "true"

        preflight_bad = _request(
            main.app,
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
        test_app = FastAPI()
        origins, allow_creds = main.get_cors_settings(raw_origins="*", raw_allow_credentials="true")
        test_app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=allow_creds,
            allow_methods=["*"],
            allow_headers=["*"],
        )

        @test_app.get("/")
        async def root():
            return {"ok": True}

        resp = _request(test_app, "GET", "/", headers={"Origin": "https://any.example.com"})
        assert resp.status_code == 200
        assert resp.headers.get("access-control-allow-origin") == "*"
        assert "access-control-allow-credentials" not in resp.headers
