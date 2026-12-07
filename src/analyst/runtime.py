"""Run a scenario and persist it. API routes call this and do not contain rules."""

from pathlib import Path

from analyst.config import AppConfig
from analyst.index.sql import Indexer
from analyst.ingest.scenario import load_scenario
from analyst.perception.text_scene import TextScenePerceiver
from analyst.pipeline import RunResult, run_scenario


def execute_scenario(
    config: AppConfig,
    indexer: Indexer,
    scenario_id: str,
    perceiver=None,
) -> RunResult:
    scenario = load_scenario(config.scenario_path(scenario_id))
    result = run_scenario(
        scenario,
        config.zones,
        perceiver or TextScenePerceiver(mode="regex"),
        config.rules,
        config.property,
        config.known_entities,
        run_id=scenario.id,
    )
    indexer.persist(result)
    return result


def seed_all(config: AppConfig, indexer: Indexer) -> list[str]:
    if indexer.list_runs():
        return [row["run_id"] for row in indexer.list_runs()]
    ids: list[str] = []
    for path in sorted(config.scenarios_dir.glob("s*.yaml")):
        result = execute_scenario(config, indexer, path.stem)
        ids.append(result.run_id)
    return ids


def demo_paths(root: Path) -> tuple[Path, Path]:
    data = root / "data"
    data.mkdir(parents=True, exist_ok=True)
    return data / "demo.sqlite", data / "qdrant"
