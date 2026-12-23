"""Export the real-video runs to committed files and import them into a fresh demo database.

Why: data/clips and data/llm_cache are gitignored (large, key-dependent), so a Docker/Render build cannot re-run the clips.
`export` freezes the stored run rows into data/clip_runs/ (frames are copied beside them but are git-ignored,
because footage is usually not ours to redistribute); `import_runs` replays them with zero
network calls. The rows are exactly what the pipeline produced locally, so no alert is created here (rule 1).

Usage: python scripts/clip_runs.py export clip_video_36386 clip_video_32678
"""

import json
import shutil
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

BUNDLE_DIR = ROOT / "data" / "clip_runs"
BUNDLE = BUNDLE_DIR / "clip_runs.json"
TABLES = ["runs", "frames", "telemetry", "entities", "sightings", "visits", "events", "alerts", "summaries"]
KEY = {"runs": "run_id"}  # every other table filters on run_id too


def export(db_path: Path, run_ids: list[str]) -> None:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    bundle: dict[str, dict] = {}
    for run_id in run_ids:
        run: dict[str, list[dict]] = {}
        for table in TABLES:
            rows = [dict(r) for r in conn.execute(f"SELECT * FROM {table} WHERE run_id = ?", (run_id,))]
            if table == "events":  # the only table with an auto-increment id
                for row in rows:
                    row.pop("id", None)
            run[table] = rows
        target = BUNDLE_DIR / "frames" / run_id
        target.mkdir(parents=True, exist_ok=True)
        for row in run["frames"]:
            source = Path(row["image_path"])
            shutil.copyfile(source, target / source.name)
            row["image_path"] = f"data/clip_runs/frames/{run_id}/{source.name}"
        relative = {Path(row["image_path"]).name: row["image_path"] for row in run["frames"]}
        for row in run["events"]:  # replayed stream events carry the frame path too
            payload = json.loads(row["payload"])
            frame = payload.get("frame")
            if frame and frame.get("image_path"):
                frame["image_path"] = relative.get(Path(frame["image_path"]).name, "")
            row["payload"] = json.dumps(payload)
        bundle[run_id] = run
        print(f"{run_id}: {len(run['frames'])} frames, {len(run['alerts'])} alerts")
    conn.close()
    BUNDLE.write_text(json.dumps(bundle, indent=1, sort_keys=True), encoding="utf-8")
    print(f"wrote {BUNDLE}")


def import_runs(indexer, root: Path = ROOT) -> list[str]:
    """Insert the frozen runs into an already-open Indexer database, then rebuild the vector index."""
    bundle_path = root / "data" / "clip_runs" / "clip_runs.json"
    if not bundle_path.exists():
        return []
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    for run_id, run in bundle.items():
        indexer.conn.execute("DELETE FROM runs WHERE run_id = ?", (run_id,))
        for table in TABLES:
            for row in run[table]:
                if table == "frames":
                    row = {**row, "image_path": str((root / row["image_path"]).resolve())}
                if table == "events":
                    payload = json.loads(row["payload"])
                    frame = payload.get("frame")
                    if frame and frame.get("image_path"):
                        frame["image_path"] = str((root / frame["image_path"]).resolve())
                    row = {**row, "payload": json.dumps(payload)}
                cols = ", ".join(row)
                marks = ", ".join("?" for _ in row)
                indexer.conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", list(row.values()))
    indexer.conn.commit()
    indexer.rebuild_vectors()
    return list(bundle)


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] != "export":
        sys.exit(__doc__)
    export(ROOT / "data" / "demo.sqlite", sys.argv[2:])
