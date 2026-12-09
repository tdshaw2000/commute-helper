"""Settings from environment variables, checked at startup. Never logs secret values."""

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass, field

from commute_helper.tfl.models import parse_line_ids

log = logging.getLogger(__name__)

# The RTT API version this app was built and tested against (pinned per design §4): what /api/info
# reported on the server on 2026-12-09, when the recorded fixtures were taken. RTT_API_VERSION
# overrides it.
DEFAULT_RTT_API_VERSION = "2026-12-02"


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Settings:
    rtt_refresh_token: str = field(repr=False)
    tfl_app_key: str | None = field(repr=False)
    tube_lines: tuple[str, ...]
    rtt_api_version: str


def load_settings(environ: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if environ is None else environ
    token = (env.get("RTT_REFRESH_TOKEN") or "").strip()
    if not token:
        raise ConfigError(
            "RTT_REFRESH_TOKEN is not set. Put the Realtime Trains refresh token in the "
            "environment (see .env.example)."
        )
    app_key = (env.get("TFL_APP_KEY") or "").strip() or None
    if app_key is None:
        log.warning("TFL_APP_KEY is not set; calling TfL anonymously (lower rate limit)")
    version = (env.get("RTT_API_VERSION") or "").strip() or DEFAULT_RTT_API_VERSION
    return Settings(
        rtt_refresh_token=token,
        tfl_app_key=app_key,
        tube_lines=parse_line_ids(env.get("TUBE_LINES")),
        rtt_api_version=version,
    )
