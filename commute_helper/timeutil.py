"""Parsing and formatting of upstream timestamps."""

from datetime import datetime

from commute_helper.clock import LONDON


def parse_upstream_time(value: str | None) -> datetime | None:
    """ISO 8601 text to an aware datetime. Without an offset, the value is London local time
    (real RTT responses send service times like that). None or unparseable text gives None."""
    if not value or not isinstance(value, str):
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=LONDON)
    return parsed


def london_hhmm(when: datetime | None) -> str | None:
    return when.astimezone(LONDON).strftime("%H:%M") if when else None


def london_hhmmss(when: datetime | None) -> str | None:
    return when.astimezone(LONDON).strftime("%H:%M:%S") if when else None
