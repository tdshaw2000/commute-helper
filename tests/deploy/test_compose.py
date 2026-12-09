"""deploy/compose.yaml: the app on the server it shares with the owner's other apps (task 9.1)."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "deploy" / "compose.yaml"
IMAGE = "ghcr.io/tdshaw2000/commute-helper"


def _compose():
    return yaml.safe_load(COMPOSE.read_text())


def _web():
    return _compose()["services"]["web"]


def _bytes(size):
    number, unit = re.fullmatch(r"(\d+)([kmg])", str(size).lower()).groups()
    return int(number) * 1024 ** "kmg".index(unit) * 1024


def test_own_project_name():
    assert _compose()["name"] == "commute-helper"


def test_runs_the_image_the_pull_deploy_pins():
    assert list(_compose()["services"]) == ["web"]
    assert _web()["image"] == f"${{COMMUTE_IMAGE:-{IMAGE}:main}}"


def test_reads_secrets_from_the_server_env_file_and_mounts_nothing():
    web = _web()
    assert web["env_file"] == ".env"
    assert "volumes" not in web
    assert "environment" not in web


def test_publishes_no_port_on_the_host():
    web = _web()
    assert "ports" not in web
    assert "expose" not in web
    assert web.get("network_mode") is None


def test_reached_by_the_edge_caddy_by_alias():
    assert _web()["networks"] == {"edge": {"aliases": ["commute-helper"]}}
    edge = _compose()["networks"]["edge"]
    assert edge["external"] is True
    assert edge["name"] == "${EDGE_NETWORK:-scramble-challenge-edge}"


def test_restarts_and_has_a_read_only_root_filesystem():
    web = _web()
    assert web["restart"] == "unless-stopped"
    assert web["read_only"] is True
    assert "/tmp" in web["tmpfs"]


def test_small_memory_limit_and_rotated_logs():
    web = _web()
    assert _bytes(web["mem_limit"]) <= _bytes("128m")
    assert web["logging"]["driver"] == "json-file"
    assert {"max-size", "max-file"} <= set(web["logging"]["options"])
