import pytest

from app.core.config import Settings


def test_cors_origins_parsed_from_comma_separated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "http://a.test, http://b.test")

    settings = Settings(_env_file=None)

    assert settings.cors_origins == ["http://a.test", "http://b.test"]


def test_anthropic_api_key_is_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")

    settings = Settings(_env_file=None)

    assert settings.anthropic_api_key is not None
    assert settings.anthropic_api_key.get_secret_value() == "sk-test"
    assert "sk-test" not in repr(settings)


def test_request_size_limit_covers_the_upload_and_the_job_offer() -> None:
    settings = Settings(_env_file=None, max_upload_size_mb=2, job_offer_max_chars=1000)

    assert settings.max_upload_size_bytes == 2 * 1024 * 1024
    assert settings.max_request_size_bytes > settings.max_upload_size_bytes + 4 * 1000
