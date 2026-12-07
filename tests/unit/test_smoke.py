from analyst.config import AppConfig
from analyst.models import Alert, Entity, Frame, Observation, Summary, Telemetry, Visit


def test_config_loads():
    cfg = AppConfig()
    assert cfg.property["hours"] == {"open": "06:00", "close": "20:00"}
    assert {rule["id"] for rule in cfg.rules} >= {"LOITER_GATE", "FENCE_THEN_GATE", "SAFETY_SMOKE"}
    assert cfg.known_entities[0]["model"] == "Civic"
    assert len(list(cfg.scenarios_dir.glob("s*.yaml"))) == 10


def test_models_import():
    for model in (Alert, Entity, Frame, Observation, Summary, Telemetry, Visit):
        assert model.model_fields

