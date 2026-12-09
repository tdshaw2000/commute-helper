"""Startup configuration (task 6.3)."""

import logging

import pytest

from commute_helper.config import DEFAULT_RTT_API_VERSION, ConfigError, load_settings
from commute_helper.tfl.models import DEFAULT_LINES


def test_missing_rtt_token_names_the_variable():
    with pytest.raises(ConfigError, match="RTT_REFRESH_TOKEN"):
        load_settings({"TFL_APP_KEY": "tfl-secret"})
    with pytest.raises(ConfigError, match="RTT_REFRESH_TOKEN") as caught:
        load_settings({"RTT_REFRESH_TOKEN": "   ", "TFL_APP_KEY": "tfl-secret"})
    assert "tfl-secret" not in str(caught.value)


def test_missing_tfl_key_warns_and_starts(caplog):
    with caplog.at_level(logging.WARNING):
        settings = load_settings({"RTT_REFRESH_TOKEN": "rtt-secret"})
    assert settings.tfl_app_key is None
    assert "TFL_APP_KEY" in caplog.text
    assert "rtt-secret" not in caplog.text


def test_defaults_and_values():
    settings = load_settings({"RTT_REFRESH_TOKEN": "rtt-secret"})
    assert settings.tube_lines == DEFAULT_LINES
    assert settings.rtt_api_version == DEFAULT_RTT_API_VERSION
    settings = load_settings(
        {
            "RTT_REFRESH_TOKEN": "rtt-secret",
            "TFL_APP_KEY": "tfl-secret",
            "TUBE_LINES": "bakerloo,central",
            "RTT_API_VERSION": "2026-03-01",
        }
    )
    assert settings.tube_lines == ("bakerloo", "central")
    assert settings.rtt_api_version == "2026-03-01"


def test_secrets_not_in_repr():
    settings = load_settings({"RTT_REFRESH_TOKEN": "rtt-secret", "TFL_APP_KEY": "tfl-secret"})
    assert "rtt-secret" not in repr(settings)
    assert "tfl-secret" not in repr(settings)


def test_default_rtt_version_is_the_one_the_server_reported():
    # /api/info on the owner's server reported this on 2026-12-09 (task 9.9).
    assert DEFAULT_RTT_API_VERSION == "2026-12-02"
