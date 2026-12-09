import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _ignored(path: str) -> bool:
    result = subprocess.run(
        ["git", "check-ignore", "-q", path], cwd=ROOT, capture_output=True, check=False
    )
    return result.returncode == 0


def test_env_file_is_git_ignored():
    assert _ignored(".env")
    assert _ignored(".env.local")


def test_env_example_is_tracked_and_has_no_values():
    assert not _ignored(".env.example")
    names = {}
    for line in (ROOT / ".env.example").read_text().splitlines():
        if line and not line.startswith("#"):
            name, _, value = line.partition("=")
            names[name] = value
    assert set(names) == {"RTT_REFRESH_TOKEN", "TFL_APP_KEY", "TUBE_LINES", "RTT_API_VERSION"}
    assert all(value == "" for value in names.values())
