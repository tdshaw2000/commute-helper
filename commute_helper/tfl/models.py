"""Pure Tube status logic: which lines, how they group, worst-first order, colours (design §6)."""

import logging
from dataclasses import dataclass
from typing import Any

log = logging.getLogger(__name__)

DEFAULT_LINES = ("hammersmith-city", "circle", "metropolitan", "central", "jubilee")
GOOD_SERVICE = 10

# Worst first, from TfL's /Line/Meta/Severity list for mode tube (fixture severity-*.json).
# Severities not listed here sort after these and before Good Service.
SEVERITY_ORDER = (
    1,  # Closed
    20,  # Service Closed
    16,  # Not Running
    2,  # Suspended
    3,  # Part Suspended
    4,  # Planned Closure
    5,  # Part Closure
    11,  # Part Closed
    6,  # Severe Delays
    7,  # Reduced Service
    8,  # Bus Service
    15,  # Diverted
    9,  # Minor Delays
    14,  # Change of frequency
    0,  # Special Service
    12,  # Exit Only
    13,  # No Step Free Access
    17,  # Issues Reported
    18,  # No Issues
    19,  # Information
)
_RANK = {severity: rank for rank, severity in enumerate(SEVERITY_ORDER)}
_UNKNOWN_RANK = len(SEVERITY_ORDER)
_GOOD_RANK = _UNKNOWN_RANK + 1


@dataclass(frozen=True)
class LineStyle:
    name: str
    colour: str
    text: str


# TfL line colours (TfL colour standard). Text colour per line chosen for WCAG AA contrast;
# tests/test_tfl.py checks every pair.
LINES = {
    "bakerloo": LineStyle("Bakerloo", "#B36305", "#000000"),
    "central": LineStyle("Central", "#E32017", "#FFFFFF"),
    "circle": LineStyle("Circle", "#FFD300", "#000000"),
    "district": LineStyle("District", "#00782A", "#FFFFFF"),
    "hammersmith-city": LineStyle("Hammersmith & City", "#F3A9BB", "#000000"),
    "jubilee": LineStyle("Jubilee", "#A0A5A9", "#000000"),
    "metropolitan": LineStyle("Metropolitan", "#9B0056", "#FFFFFF"),
    "northern": LineStyle("Northern", "#000000", "#FFFFFF"),
    "piccadilly": LineStyle("Piccadilly", "#003688", "#FFFFFF"),
    "victoria": LineStyle("Victoria", "#0098D4", "#000000"),
    "waterloo-city": LineStyle("Waterloo & City", "#95CDBA", "#000000"),
}
FALLBACK_STYLE = ("#4D4D4D", "#FFFFFF")

# The one display order for any chosen set: the built-in defaults, then the other lines A to Z.
LINE_ORDER = DEFAULT_LINES + tuple(
    sorted((i for i in LINES if i not in DEFAULT_LINES), key=lambda i: LINES[i].name)
)
_ORDER = {line_id: position for position, line_id in enumerate(LINE_ORDER)}


@dataclass(frozen=True)
class Status:
    severity: int
    description: str
    reason: str | None


@dataclass(frozen=True)
class LineView:
    id: str
    name: str
    colour: str
    text_colour: str
    statuses: list[Status]


@dataclass(frozen=True)
class TubeView:
    good: list[LineView]
    disrupted: list[LineView]


def parse_line_ids(raw: str | None) -> tuple[str, ...]:
    """TUBE_LINES: comma-separated TfL line ids in display order; empty means the default set."""
    if not raw or not raw.strip():
        return DEFAULT_LINES
    ids = []
    for part in raw.split(","):
        line_id = part.strip().lower()
        if line_id and line_id not in ids:
            ids.append(line_id)
    return tuple(ids) or DEFAULT_LINES


def in_line_order(ids: tuple[str, ...]) -> tuple[str, ...]:
    """Sort into LINE_ORDER; ids we have no style for keep their given order, at the end."""
    return tuple(sorted(ids, key=lambda i: _ORDER.get(i, len(_ORDER))))


def parse_requested_lines(raw: str) -> tuple[str, ...]:
    """A browser's `lines` value: known ids only, de-duplicated, in LINE_ORDER. Empty = none.
    Unknown ids are dropped silently: they come from the client, so logging them would let
    anyone fill the log."""
    wanted = {part.strip().lower() for part in raw.split(",")}
    return tuple(line_id for line_id in LINE_ORDER if line_id in wanted)


def severity_rank(severity: int) -> int:
    if severity == GOOD_SERVICE:
        return _GOOD_RANK
    return _RANK.get(severity, _UNKNOWN_RANK)


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


# TfL listed the line but gave no status for it; show that rather than a blank row.
UNKNOWN_STATUS = Status(severity=-1, description="Status unknown", reason=None)


def _statuses(line: dict) -> list[Status]:
    statuses = []
    seen = set()
    for raw in line.get("lineStatuses") or []:
        if not isinstance(raw, dict):
            continue
        severity = raw.get("statusSeverity")
        if not isinstance(severity, int):
            continue
        description = _text(raw.get("statusSeverityDescription")) or "Unknown status"
        reason = _text(raw.get("reason"))
        if (severity, description, reason) in seen:
            continue
        seen.add((severity, description, reason))
        statuses.append(Status(severity, description, reason))
    statuses.sort(key=lambda s: severity_rank(s.severity))
    return statuses or [UNKNOWN_STATUS]


class TubeStatusBuilder:
    """Turns a /Line/Mode/tube/Status response into the panel's view: for the lines a browser
    chose, or else the configured default set (sorted into LINE_ORDER). Warns once per
    configured line id that TfL doesn't return; never about a browser's choice."""

    def __init__(self, line_ids: tuple[str, ...]) -> None:
        self.line_ids = in_line_order(line_ids)
        self._warned: set[str] = set()

    def build(self, payload: list, chosen: tuple[str, ...] | None = None) -> TubeView:
        by_id = {
            line.get("id"): line
            for line in payload
            if isinstance(line, dict) and isinstance(line.get("id"), str)
        }
        good, disrupted = [], []
        configured = chosen is None
        for line_id in self.line_ids if configured else in_line_order(chosen):
            line = by_id.get(line_id)
            if line is None:
                if configured and line_id not in self._warned:
                    self._warned.add(line_id)
                    log.warning("TUBE_LINES names %r, which TfL did not return; skipping", line_id)
                continue
            style = LINES.get(line_id)
            name = _text(line.get("name")) or (style.name if style else line_id)
            colour, text = (style.colour, style.text) if style else FALLBACK_STYLE
            statuses = _statuses(line)
            view = LineView(line_id, name, colour, text, statuses)
            if statuses and all(s.severity == GOOD_SERVICE for s in statuses):
                good.append(view)
            else:
                disrupted.append(view)
        return TubeView(good=good, disrupted=disrupted)
