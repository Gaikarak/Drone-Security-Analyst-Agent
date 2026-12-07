"""Shared fixtures. Everything is offline: regex perception, HashEmbedder, in-memory Qdrant."""

import pytest
from fastapi.testclient import TestClient

from analyst.api.main import create_app
from analyst.config import AppConfig
from analyst.ingest.scenario import load_scenario
from analyst.perception.text_scene import TextScenePerceiver
from analyst.pipeline import RunResult, run_scenario


@pytest.fixture(scope="session")
def config() -> AppConfig:
    return AppConfig()


@pytest.fixture(scope="session")
def run(config):
    cache: dict[str, RunResult] = {}

    def _run(scenario_id: str) -> RunResult:
        if scenario_id not in cache:
            scenario = load_scenario(config.scenario_path(scenario_id))
            cache[scenario_id] = run_scenario(
                scenario,
                config.zones,
                TextScenePerceiver(mode="regex"),
                config.rules,
                config.property,
                config.known_entities,
                run_id=scenario.id,
            )
        return cache[scenario_id]

    return _run


@pytest.fixture(scope="session")
def client(config, tmp_path_factory):
    """One seeded app for the whole session; the routes under test are read-only or idempotent."""
    db = tmp_path_factory.mktemp("db") / "t.sqlite"
    app = create_app(config, db_path=str(db), vector_path=":memory:", auto_seed=True)
    return TestClient(app)


@pytest.fixture(autouse=True)
def _no_network(monkeypatch, request):
    """Default runs must never touch the network. Tests marked live opt out."""
    if request.node.get_closest_marker("live"):
        return
    import socket

    real_connect = socket.socket.connect

    def guarded(self, address, *args, **kwargs):
        host = address[0] if isinstance(address, tuple) else ""
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise RuntimeError(f"network access is blocked in tests: {address!r}")
        return real_connect(self, address, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", guarded)

