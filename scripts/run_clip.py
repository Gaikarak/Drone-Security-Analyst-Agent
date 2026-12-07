"""Run a real video through the full pipeline (entities, rules, summaries) and store it as a run.

Frames come from the clip at 1 fps; time is a virtual clock (--day/--start), never the wall clock.
Captions come only from the disk cache that scripts/seed_clip.py filled, so this makes zero HTTP calls.
Frames the VLM did not caption (the frame-diff gate skipped them) carry the previous observation forward.

Usage: python scripts/run_clip.py --video data/clips/video-36386.mp4 --zone main_gate
"""

import argparse
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from seed_clip import sample_frames  # noqa: E402

from analyst.config import AppConfig  # noqa: E402
from analyst.index.sql import Indexer  # noqa: E402
from analyst.index.vector import QdrantVectorStore, build_embedder  # noqa: E402
from analyst.ingest.scenario import FrameSpec, Scenario  # noqa: E402
from analyst.llm.openrouter import OpenRouterClient  # noqa: E402
from analyst.perception.vlm import (  # noqa: E402
    OBSERVATION_SCHEMA,
    PROMPT,
    low_confidence,
    to_observation,
    validate_payload,
)
from analyst.pipeline import run_scenario  # noqa: E402

CACHED_PROMPT = f"{PROMPT} Previous caption: none."


class CachedClipPerceiver:
    """Reads VLM answers from the disk cache only; carries the last observation over uncaptioned frames."""

    def __init__(self, client: OpenRouterClient) -> None:
        self.client = client
        self.last = None
        self.cache_hits = 0

    async def perceive(self, frame, telemetry, scene_state):
        del telemetry, scene_state
        jpeg = Path(frame.image_path).read_bytes()
        if self.client.is_cached(CACHED_PROMPT, jpeg):
            payload = self.client.complete_json(CACHED_PROMPT, OBSERVATION_SCHEMA, jpeg, validator=validate_payload)
            self.last = to_observation(validate_payload(payload))
            self.cache_hits += 1
            return self.last
        if self.last is not None:
            # Activities are events seen in one frame; never replay them onto frames the VLM did not see.
            return self.last.model_copy(update={"scene_changed": False, "activities": []})
        return low_confidence("no cached caption")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", type=Path, required=True)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--day", default="2026-06-01")
    parser.add_argument("--start", default="02:00:00")
    parser.add_argument("--zone", default="main_gate")
    parser.add_argument("--until", type=float, default=None, help="only use the first N seconds (the captioned span)")
    args = parser.parse_args()

    run_id = args.run_id or "clip_" + "".join(c if c.isalnum() else "_" for c in args.video.stem.lower())
    frames = sample_frames(args.video)
    if args.until is not None:
        frames = [row for row in frames if row[0] <= args.until]
    if not frames:
        sys.exit("no frames sampled (missing file or opencv not installed)")

    frame_dir = ROOT / "data" / "clips" / "frames" / run_id
    frame_dir.mkdir(parents=True, exist_ok=True)
    start = datetime.fromisoformat(f"{args.day}T{args.start}")
    specs = []
    for index, (stamp, jpeg, _thumb) in enumerate(frames, start=1):
        path = frame_dir / f"{index:04d}.jpg"
        path.write_bytes(jpeg)
        clock = (start + timedelta(seconds=int(stamp))).strftime("%H:%M:%S")
        specs.append(FrameSpec(t=clock, image=str(path), zone=args.zone))
    scenario = Scenario(id=run_id, name=f"Real clip: {args.video.name}", day=args.day, frames=specs)

    config = AppConfig(ROOT)
    client = OpenRouterClient(None, ROOT / "data" / "llm_cache")
    perceiver = CachedClipPerceiver(client)
    result = run_scenario(
        scenario, config.zones, perceiver, config.rules, config.property, config.known_entities, run_id
    )

    data = ROOT / "data"
    vectors = QdrantVectorStore(str(data / "qdrant"), build_embedder(os.environ.get("EMBEDDER", "hash") == "fast"))
    indexer = Indexer(str(data / "demo.sqlite"), vectors)
    indexer.persist(result)
    indexer.conn.close()
    vectors.client.close()

    print(f"run {run_id}: {result.stats}; vlm cache hits {perceiver.cache_hits}; http calls {client.http_calls}")
    for entity in result.entities:
        print(f"  entity {entity.entity_id}: {entity.label_text} visits={entity.visit_count}")
    for alert in result.alerts:
        print(f"  ALERT {alert.severity} {alert.rule_id} at {alert.ts:%H:%M:%S}: {alert.explanation}")
    if not result.alerts:
        print("  no alerts")


if __name__ == "__main__":
    main()
