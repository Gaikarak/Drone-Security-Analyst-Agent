"""Vector store behind a small protocol. Tests use HashEmbedder and an in-memory Qdrant."""

import hashlib
import logging
import math
import shutil
from typing import Protocol

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchValue,
    PointStruct,
    VectorParams,
)

log = logging.getLogger(__name__)


class Embedder(Protocol):
    dim: int
    min_score: float

    def embed(self, text: str) -> list[float]: ...


class HashEmbedder:
    """Token hashing. Deterministic, so tests never download a model."""

    dim = 128
    min_score = 0.45

    def embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dim
        tokens = [tok for tok in "".join(ch.lower() if ch.isalnum() else " " for ch in text).split() if tok]
        if not tokens:
            tokens = ["empty"]
        for token in tokens:
            digest = hashlib.sha256(token.encode()).digest()
            index = int.from_bytes(digest[:2], "big") % self.dim
            sign = 1.0 if digest[2] % 2 == 0 else -1.0
            vector[index] += sign
        norm = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [value / norm for value in vector]


class FastEmbedEmbedder:
    """Small ONNX embedder. No PyTorch."""

    min_score = 0.75

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5") -> None:
        from fastembed import TextEmbedding

        self._model = TextEmbedding(model_name)
        self.dim = len(self.embed("warmup"))

    def embed(self, text: str) -> list[float]:
        vector = next(iter(self._model.embed([text or "empty"])))
        return [float(value) for value in vector]


def build_embedder(prefer_fast: bool = False) -> Embedder:
    """fastembed when asked for and available, otherwise the hash embedder."""
    if prefer_fast:
        try:
            return FastEmbedEmbedder()
        except Exception as exc:  # noqa: BLE001 - any load failure falls back
            log.warning("fastembed unavailable (%s); using HashEmbedder", exc)
    return HashEmbedder()


def point_id(frame_id: str) -> int:
    """Stable 63-bit id so reopening a persisted store never collides or duplicates."""
    return int.from_bytes(hashlib.sha1(frame_id.encode()).digest()[:8], "big") >> 1


class VectorStore(Protocol):
    def upsert(self, frame_id: str, text: str, payload: dict) -> int: ...

    def upsert_many(self, items: list[tuple[str, str, dict]]) -> None: ...

    def search(self, query: str, run_id: str, zone: str | None = None, limit: int = 20) -> list[str]: ...

    def count(self) -> int: ...


class QdrantVectorStore:
    def __init__(self, location: str, embedder: Embedder, collection: str = "frames") -> None:
        self.client = QdrantClient(":memory:") if location == ":memory:" else QdrantClient(path=location)
        self.embedder = embedder
        self.collection = collection
        names = {item.name for item in self.client.get_collections().collections}
        if collection in names and self._existing_dim() != embedder.dim:
            # Local mode keeps old points when a collection is recreated, so wipe the folder instead.
            log.warning("vector dimension changed; rebuilding the local Qdrant store at %s", location)
            self.client.close()
            shutil.rmtree(location, ignore_errors=True)
            self.client = QdrantClient(path=location)
            names = set()
        if collection not in names:
            self.client.create_collection(
                collection_name=collection,
                vectors_config=VectorParams(size=embedder.dim, distance=Distance.COSINE),
            )

    def _existing_dim(self) -> int | None:
        params = self.client.get_collection(self.collection).config.params.vectors
        return getattr(params, "size", None)

    def _point(self, frame_id: str, text: str, payload: dict) -> PointStruct:
        body = dict(payload)
        body["frame_id"] = frame_id
        return PointStruct(id=point_id(frame_id), vector=self.embedder.embed(text or ""), payload=body)

    def upsert(self, frame_id: str, text: str, payload: dict) -> int:
        point = self._point(frame_id, text, payload)
        self.client.upsert(collection_name=self.collection, points=[point])
        return int(point.id)

    def upsert_many(self, items: list[tuple[str, str, dict]]) -> None:
        for start in range(0, len(items), 200):
            chunk = items[start : start + 200]
            self.client.upsert(
                collection_name=self.collection,
                points=[self._point(fid, text, payload) for fid, text, payload in chunk],
            )

    def count(self) -> int:
        return int(self.client.count(collection_name=self.collection, exact=True).count)

    def search(self, query: str, run_id: str, zone: str | None = None, limit: int = 20) -> list[str]:
        """Payload filter first (run, zone), then vector score above the embedder's floor."""
        must = [FieldCondition(key="run_id", match=MatchValue(value=run_id))]
        if zone:
            must.append(FieldCondition(key="zone", match=MatchValue(value=zone)))
        response = self.client.query_points(
            collection_name=self.collection,
            query=self.embedder.embed(query),
            query_filter=Filter(must=must),
            limit=limit,
            score_threshold=self.embedder.min_score,
        )
        found: list[str] = []
        for point in response.points:
            frame_id = (point.payload or {}).get("frame_id")
            if isinstance(frame_id, str):
                found.append(frame_id)
        return found
