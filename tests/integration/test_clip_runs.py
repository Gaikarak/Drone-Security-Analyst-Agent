"""The two real-video runs ship as frozen rows and load without a key, a cache or a network.

The source footage belongs to a third party, so the frames are not redistributed."""

import sys

import pytest
from fastapi.testclient import TestClient

from analyst.api.main import create_app
from analyst.config import ROOT, AppConfig
from analyst.index.sql import Indexer
from analyst.index.vector import QdrantVectorStore, build_embedder

sys.path.insert(0, str(ROOT / "scripts"))
from clip_runs import import_runs  # noqa: E402


@pytest.fixture()
def indexer(tmp_path):
    vectors = QdrantVectorStore(":memory:", build_embedder(False))
    return Indexer(str(tmp_path / "t.sqlite"), vectors)


def test_import_restores_both_clip_runs(indexer):
    assert sorted(import_runs(indexer, ROOT)) == ["clip_video_32678", "clip_video_36386"]
    fence = {a.rule_id for a in indexer.list_alerts("clip_video_32678")}
    cars = {a.rule_id for a in indexer.list_alerts("clip_video_36386")}
    assert fence == {"INTRUSION_ATTEMPT"}
    assert cars == {"AFTER_HOURS_VEHICLE", "GARAGE_NIGHT_ANOMALY"}
    assert len(indexer.list_entities("clip_video_36386")) == 2
    assert indexer.vectors.count() > 0


def test_clip_frames_without_the_source_video_return_404(tmp_path):
    app = create_app(AppConfig(), db_path=str(tmp_path / "t.sqlite"), vector_path=":memory:", auto_seed=True)
    import_runs(app.state.indexer, ROOT)
    client = TestClient(app)
    assert any(s["id"] == "clip_video_32678" for s in client.get("/scenarios").json())
    frames = client.get("/runs/clip_video_32678/frames").json()
    first = frames[0]["frame_id"] if isinstance(frames, list) else frames["frames"][0]["frame_id"]
    reply = client.get(f"/runs/clip_video_32678/frames/{first}/image")
    assert reply.status_code == 404  # no frame file in the repository
