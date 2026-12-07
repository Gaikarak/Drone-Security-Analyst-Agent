# ADR-4: SQLite for exact answers, Qdrant for similarity, no torch
**Decision:** SQLite holds frames, telemetry, entities, sightings, visits, events, alerts, summaries; "how many trucks" never depends on
embeddings. Qdrant (local/in-memory) sits behind a `VectorStore` protocol. Tests use the deterministic `HashEmbedder`; containers may
prefetch `fastembed` (`BAAI/bge-small-en-v1.5`, ONNX) and fall back to the hash embedder if absent.
**Notes:** point ids are a stable hash of the frame id (local Qdrant keeps old points on recreate, so a dimension change wipes the folder).
Windows file locks: tests use `:memory:`; only the seed script and server use a path.