"""Print the S1-S10 expected-vs-actual table (markdown) from a fresh offline run."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from analyst.config import AppConfig
from analyst.ingest.scenario import load_scenario
from analyst.perception.text_scene import TextScenePerceiver
from analyst.pipeline import run_scenario


def main() -> None:
    cfg = AppConfig(ROOT)
    print("| Scenario | Expected alerts | Actual alerts (severity, status, time) | Evidence frames | Gate pass-rate | Match |")
    print("|---|---|---|---|---|---|")
    for path in sorted(cfg.scenarios_dir.glob("s*.yaml")):
        scenario = load_scenario(path)
        result = run_scenario(
            scenario, cfg.zones, TextScenePerceiver(), cfg.rules, cfg.property, cfg.known_entities, scenario.id
        )
        expected = sorted(scenario.expected.get("alert_rules", []))
        actual = sorted(a.rule_id for a in result.alerts)
        detail = "; ".join(f"{a.rule_id} ({a.severity}, {a.status}, {a.ts:%H:%M:%S})" for a in result.alerts) or "none"
        frames = "; ".join(",".join(a.evidence_frame_ids[:3]) or "telemetry" for a in result.alerts) or "-"
        rate = f"{result.stats['pass_rate'] * 100:.1f}% ({result.stats['processed']}/{result.stats['frames']})"
        if not result.stats["frames"]:
            rate = "n/a (telemetry only)"
        ok = "yes" if expected == actual else "NO"
        print(f"| {scenario.id} | {', '.join(expected) or 'none'} | {detail} | {frames} | {rate} | {ok} |")


if __name__ == "__main__":
    main()