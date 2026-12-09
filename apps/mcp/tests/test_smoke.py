"""Smoke: compose valido com o perfil mcp e imagem do mcp compila (pulado sem Docker)."""
import os
import pathlib
import shutil
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[3]
pytestmark = pytest.mark.skipif(shutil.which("docker") is None, reason="docker ausente")


def test_compose_config_valid_with_mcp_profile():
    env = {**os.environ, "HUB_MCP_TOKEN": "x" * 32, "HUB_MCP_USERNAME": "mcp_bot", "HUB_MCP_PASSWORD": "p"}
    r = subprocess.run(["docker", "compose", "--profile", "mcp", "config", "-q"], cwd=ROOT, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_image_builds():
    if subprocess.run(["docker", "info"], capture_output=True).returncode != 0:
        pytest.skip("daemon docker indisponível")
    r = subprocess.run(["docker", "build", "-q", "-t", "minecraft-hub-mcp:smoke", str(ROOT / "apps" / "mcp")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr