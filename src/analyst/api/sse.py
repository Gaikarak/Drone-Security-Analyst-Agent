"""Server-sent replay of a stored run."""

import asyncio
import json

from analyst.index.sql import Indexer


async def replay(indexer: Indexer, run_id: str, pace_ms: int = 0):
    for event in indexer.stream_events(run_id):
        yield f"data: {json.dumps(event)}\n\n"
        if pace_ms > 0:
            await asyncio.sleep(pace_ms / 1000)
    yield 'data: {"type": "done"}\n\n'
