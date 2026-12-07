"""Build the offline demo database (SQLite run + Qdrant folder). No API key and no network needed.

Only data/demo.sqlite* and data/qdrant are replaced; the clip fixture and data/llm_cache are kept.
"""

import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from clip_runs import import_runs

from analyst.config import AppConfig
from analyst.index.sql import Indexer
from analyst.index.vector import QdrantVectorStore, build_embedder
from analyst.runtime import seed_all


def main() -> None:
    config = AppConfig(ROOT)
    data = ROOT / "data"
    data.mkdir(parents=True, exist_ok=True)
    for stale in data.glob("demo.sqlite*"):
        stale.unlink()
    shutil.rmtree(data / "qdrant", ignore_errors=True)
    fixture = data / "clip_observations.fixture.json"
    if fixture.exists() and not (data / "clip_observations.json").exists():
        shutil.copyfile(fixture, data / "clip_observations.json")
    prefer_fast = os.environ.get("EMBEDDER", "hash") == "fast"
    vectors = QdrantVectorStore(str(data / "qdrant"), build_embedder(prefer_fast))
    indexer = Indexer(str(data / "demo.sqlite"), vectors)
    ids = seed_all(config, indexer)
    clips = import_runs(indexer, ROOT)  # frozen real-video runs; no network, no VLM
    print(f"seeded {len(ids)} runs + {len(clips)} clip runs into {data / 'demo.sqlite'} (vectors: {vectors.count()} points)")
    indexer.conn.close()
    vectors.client.close()


if __name__ == "__main__":
    main()
