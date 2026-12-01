import pytest
from pydantic import ValidationError

from aegisops.core.config import Settings


def test_health_reports_version_and_environment(client):
    body = client.get("/health").json()
    assert body == {"status": "ok", "version": "0.1.0", "environment": "test"}


def test_settings_defaults_are_local_and_safe():
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.api_host == "127.0.0.1"
    assert s.database_url is None
    assert 0 < s.confidence_threshold <= 1


def test_settings_refuse_unsafe_limits():
    with pytest.raises(ValidationError):
        Settings(max_iterations=0, _env_file=None)  # type: ignore[call-arg]
