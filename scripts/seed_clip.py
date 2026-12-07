"""Sample a short clip at 1 fps, gate static frames, and caption the rest with free OpenRouter models.

* Needs OPENROUTER_API_KEY and `pip install opencv-python-headless` (neither is a project requirement).
* Hard cap: --max-calls uncached HTTP calls (default 12). A second run reads data/llm_cache and makes zero calls.
* Without a key the committed fixture (data/clip_observations.fixture.json) is copied so the demo still loads.

Usage: python scripts/seed_clip.py --video data/clips/driveway.mp4
"""

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from analyst.llm.openrouter import FREE_MODELS, BudgetError, OfflineError, OpenRouterClient  # noqa: E402
from analyst.perception.vlm import (  # noqa: E402
    OBSERVATION_SCHEMA,
    PROMPT,
    to_observation,
    validate_payload,
)

DIFF_THRESHOLD = 6.0  # mean absolute grey difference on a 32x32 thumbnail, 0-255


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", type=Path, default=None)
    parser.add_argument("--max-calls", type=int, default=12)
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "clip_observations.json")
    args = parser.parse_args()

    out = args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    fixture = ROOT / "data" / "clip_observations.fixture.json"
    key = os.environ.get("OPENROUTER_API_KEY")

    frames = sample_frames(args.video)
    if not frames or not (key or _all_cached(frames)):
        if not out.exists() and fixture.exists():
            shutil.copyfile(fixture, out)
        print("No key or no frames: kept the committed captions (no network calls made).")
        return

    client = OpenRouterClient(key, ROOT / "data" / "llm_cache", budget=40, models=FREE_MODELS)
    sent = 0
    cache_hits = 0
    captions = []
    previous = None
    for stamp, jpeg, thumb in frames:
        if previous is not None and mean_abs_diff(previous, thumb) < DIFF_THRESHOLD:
            continue
        previous = thumb
        prompt = f"{PROMPT} Previous caption: none."
        cached = client.is_cached(prompt, jpeg)
        if not cached and client.http_calls >= args.max_calls:
            print(f"hard cap of {args.max_calls} uncached calls reached; stopping")
            break
        try:
            payload = client.complete_json(prompt, OBSERVATION_SCHEMA, jpeg, validator=validate_payload)
            observation = to_observation(validate_payload(payload))
            caption, labels, confidence = observation.caption, [d.label for d in observation.detections], 0.6
        except (OfflineError, BudgetError) as exc:
            print(f"stopping at t={stamp:.0f}s: {exc}")
            break
        except (RuntimeError, ValueError) as exc:
            caption, labels, confidence = f"Unparsed vision response ({type(exc).__name__})", [], 0.2
        sent += 1
        cache_hits += int(cached)
        captions.append({"t": stamp, "caption": caption, "labels": labels, "confidence": confidence})
        print(f"t={stamp:.0f}s cached={cached} http_calls={client.http_calls}")

    document = {
        "source": str(args.video),
        "gate": {"frames_in": len(frames), "frames_sent": sent, "cache_hits": cache_hits},
        "http_calls": client.http_calls,
        "captions": captions,
    }
    out.write_text(json.dumps(document, indent=2), encoding="utf-8")
    print(f"wrote {out}: {document['gate']}")


def _all_cached(frames) -> bool:
    client = OpenRouterClient(None, ROOT / "data" / "llm_cache", models=FREE_MODELS)
    return all(client.is_cached(f"{PROMPT} Previous caption: none.", jpeg) for _, jpeg, _ in frames)


def mean_abs_diff(left: list[int], right: list[int]) -> float:
    return sum(abs(a - b) for a, b in zip(left, right, strict=True)) / len(left)


def sample_frames(path: Path | None) -> list[tuple[float, bytes, list[int]]]:
    if path is None or not path.exists():
        return []
    try:
        import cv2
    except ImportError:
        print("opencv is not installed; cannot sample video")
        return []
    capture = cv2.VideoCapture(str(path))
    fps = capture.get(cv2.CAP_PROP_FPS) or 1
    step = max(round(fps), 1)
    frames: list[tuple[float, bytes, list[int]]] = []
    index = 0
    ok, frame = capture.read()
    while ok:
        if index % step == 0:
            small = cv2.resize(frame, (640, 360))
            encoded, buffer = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 70])
            thumb = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (32, 32))
            if encoded:
                frames.append((index / fps, buffer.tobytes(), [int(v) for v in thumb.flatten()]))
        index += 1
        ok, frame = capture.read()
    capture.release()
    return frames


if __name__ == "__main__":
    main()
