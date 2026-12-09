"""Runs the real app against the fake upstream (fixtures), for Playwright and local previews.

    uv run python -m tests.fake_server [--port 8001] [--tube recorded|all-good|multi]

The server's clock starts at 2026-12-09 08:05 UTC (when the fixtures' trains run) and then moves
in real time. Open the page with the same date in the browser, or panels age as stale."""

import argparse
import copy
import socket
import threading
import time
from datetime import UTC, datetime

import uvicorn

from commute_helper.config import load_settings
from commute_helper.web import create_app
from tests.fake_upstream import FakeUpstream
from tests.fixtures import load

ANCHOR = datetime(2026, 12, 9, 8, 5, tzinfo=UTC)


class OffsetClock:
    """Real time, shifted so that it reads `anchor` at the moment it was made."""

    def __init__(self, anchor: datetime) -> None:
        self._offset = anchor - datetime.now(UTC)

    def now(self) -> datetime:
        return datetime.now(UTC) + self._offset


def tube_fixture(scenario: str) -> list:
    if scenario == "multi":
        return load("tfl/multi-status.json")
    data = copy.deepcopy(load("tfl/recorded-2026-12-09.json"))
    if scenario == "all-good":
        for line in data:
            line["lineStatuses"] = [
                {"statusSeverity": 10, "statusSeverityDescription": "Good Service"}
            ]
    return data


def build(tube: str = "recorded", anchor: datetime = ANCHOR):
    clock = OffsetClock(anchor)
    upstream = FakeUpstream(clock)
    upstream.tube = tube_fixture(tube)
    settings = load_settings({"RTT_REFRESH_TOKEN": "fake-refresh", "TFL_APP_KEY": "fake-key"})
    return create_app(settings, clock=clock, transport=upstream.transport()), upstream


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class BackgroundServer:
    def __init__(self, app, port: int) -> None:
        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.url = f"http://127.0.0.1:{port}"

    def __enter__(self):
        self.thread.start()
        deadline = time.monotonic() + 10
        while not self.server.started:
            if time.monotonic() > deadline:
                raise RuntimeError("fake server did not start")
            time.sleep(0.05)
        return self

    def __exit__(self, *exc):
        self.server.should_exit = True
        self.thread.join(timeout=10)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--tube", choices=["recorded", "all-good", "multi"], default="recorded")
    args = parser.parse_args()
    app, _ = build(args.tube)
    print(f"Serving fixtures at http://127.0.0.1:{args.port} (clock starts {ANCHOR.isoformat()})")
    uvicorn.run(app, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
