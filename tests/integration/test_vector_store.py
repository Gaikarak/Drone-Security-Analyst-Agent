from analyst.index.sql import Indexer
from analyst.index.vector import HashEmbedder, QdrantVectorStore, point_id
from analyst.runtime import execute_scenario


def test_point_ids_are_stable():
    assert point_id("s01-0001") == point_id("s01-0001") != point_id("s01-0002")


def test_vector_search_filters_by_run_and_zone():
    store = QdrantVectorStore(":memory:", HashEmbedder())
    store.upsert_many(
        [
            ("a-1", "blue Ford F150 at main_gate", {"run_id": "a", "zone": "main_gate"}),
            ("a-2", "person at garage", {"run_id": "a", "zone": "garage"}),
            ("b-1", "blue Ford F150 at main_gate", {"run_id": "b", "zone": "main_gate"}),
        ]
    )
    assert store.count() == 3
    assert store.search("blue Ford F150", "a") == ["a-1"]
    assert store.search("blue Ford F150", "a", zone="garage") == []
    assert store.search("zebra helicopter", "a") == []  # below the score floor


def test_vectors_rebuild_from_sqlite_when_qdrant_is_empty(config, tmp_path):
    db = str(tmp_path / "x.sqlite")
    first = Indexer(db, QdrantVectorStore(":memory:", HashEmbedder()))
    execute_scenario(config, first, "s01_truck_twice")
    first.conn.close()
    fresh = QdrantVectorStore(":memory:", HashEmbedder())
    second = Indexer(db, fresh)
    assert fresh.count() == 0
    second.ensure_vectors()
    assert fresh.count() == 2
    payload = fresh.client.scroll("frames", limit=5)[0][0].payload
    assert payload["entity_ids"] == ["e1"] and payload["zone"] == "main_gate"


def test_collection_with_other_dimension_is_recreated(tmp_path):
    path = str(tmp_path / "q")

    class Tiny(HashEmbedder):
        dim = 16

    first = QdrantVectorStore(path, Tiny())
    first.upsert("f", "x", {"run_id": "r"})
    first.client.close()
    second = QdrantVectorStore(path, HashEmbedder())
    assert second.count() == 0
    second.upsert("f", "x", {"run_id": "r"})
    assert second.count() == 1