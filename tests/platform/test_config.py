import os
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from src.platform.config import Settings

MINIMAL_ENV = {
    "DATABASE_URL": "postgresql+asyncpg://test:test@localhost/test",
    "PERPLEXITY_API_KEY": "pplx-test",
    "DISCORD_TOKEN": "test-token",
}


def test_settings_loads_from_env() -> None:
    with patch.dict(os.environ, MINIMAL_ENV, clear=True):
        s = Settings()
        assert s.database_url == MINIMAL_ENV["DATABASE_URL"]
        assert s.perplexity_api_key.get_secret_value() == MINIMAL_ENV["PERPLEXITY_API_KEY"]
        assert "pplx-test" not in repr(s)
        assert s.environment == "development"  # default


def test_is_production_flag() -> None:
    with patch.dict(os.environ, {**MINIMAL_ENV, "ENVIRONMENT": "production"}, clear=True):
        s = Settings()
        assert s.is_production is True
        assert s.is_development is False


def test_is_development_flag() -> None:
    with patch.dict(os.environ, MINIMAL_ENV, clear=True):
        s = Settings()
        assert s.is_development is True
        assert s.is_production is False


def test_empty_env_falls_back_to_defaults() -> None:
    """Không còn field bắt buộc: thiếu env → default rỗng/SQLite, không raise.

    Guard runtime cho token/API key nằm ở bootstrap / bot startup, không ở Settings.
    """
    with patch.dict(os.environ, {}, clear=True):
        s = Settings(_env_file=None)
        assert s.discord_token.get_secret_value() == ""
        assert s.perplexity_api_key.get_secret_value() == ""
        assert s.database_url.startswith("sqlite+aiosqlite")
        assert s.is_development is True


@pytest.mark.parametrize("raw", ["*", "http://localhost:3000, *", "https://*.example.com"])
def test_cors_wildcard_origin_rejected(raw: str) -> None:
    env = {**MINIMAL_ENV, "CORS_ORIGINS_RAW": raw}
    with patch.dict(os.environ, env, clear=True), pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_cors_exact_origins_accepted() -> None:
    env = {**MINIMAL_ENV, "CORS_ORIGINS_RAW": "https://a.example, https://b.example"}
    with patch.dict(os.environ, env, clear=True):
        s = Settings(_env_file=None)
        assert s.cors_origins == ["https://a.example", "https://b.example"]


def test_cors_middleware_uses_explicit_lists() -> None:
    from src.api.app import CORS_ALLOW_HEADERS, CORS_ALLOW_METHODS

    assert "*" not in CORS_ALLOW_METHODS and "*" not in CORS_ALLOW_HEADERS
    assert "X-API-Key" in CORS_ALLOW_HEADERS
