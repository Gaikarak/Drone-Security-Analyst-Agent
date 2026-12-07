"""FastAPI surface. Routes call the runtime and the indexer; they do not score alerts."""

import os
import re
from datetime import datetime
from pathlib import Path

import yaml
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from analyst.agent.agent import ask
from analyst.api.sse import replay
from analyst.config import ROOT, AppConfig
from analyst.index.sql import Indexer
from analyst.index.vector import QdrantVectorStore, build_embedder
from analyst.llm.openrouter import OpenRouterClient
from analyst.runtime import demo_paths, execute_scenario, seed_all

_SCENARIO_ID = re.compile(r"^[A-Za-z0-9_]+$")


class RunRequest(BaseModel):
    scenario_id: str


class AskRequest(BaseModel):
    run_id: str
    question: str
    rephrase: bool = False
    deep: bool = False


def create_app(
    config: AppConfig | None = None,
    db_path: str | None = None,
    vector_path: str = ":memory:",
    auto_seed: bool = False,
    prefer_fast: bool = False,
) -> FastAPI:
    cfg = config or AppConfig(ROOT)
    if db_path is None:
        sqlite_path, qdrant_path = demo_paths(cfg.root)
        db_path = str(sqlite_path)
        if vector_path == ":memory:" and auto_seed:
            vector_path = str(qdrant_path)
    vectors = QdrantVectorStore(vector_path, build_embedder(prefer_fast=prefer_fast))
    indexer = Indexer(db_path, vectors)
    if auto_seed:
        seed_all(cfg, indexer)
    indexer.ensure_vectors()

    app = FastAPI(title="Drone Security Analyst")
    app.state.config = cfg
    app.state.indexer = indexer

    @app.get("/health")
    def health() -> dict:
        mode = "openrouter" if os.environ.get("OPENROUTER_API_KEY") else "offline"
        return {"ok": True, "mode": mode, "runs": len(indexer.list_runs())}

    @app.get("/scenarios")
    def scenarios() -> list[dict]:
        rows = []
        for path in sorted(cfg.scenarios_dir.glob("s*.yaml")):
            document = yaml.safe_load(path.read_text(encoding="utf-8"))
            rows.append({"id": document["id"], "name": document["name"], "day": document["day"]})
        listed = {row["id"] for row in rows}
        for run in indexer.list_runs():
            if run["run_id"] in listed:
                continue
            first = indexer.search_frames(run["run_id"], limit=1)
            day = first[0].ts.date().isoformat() if first else ""
            rows.append({"id": run["run_id"], "name": f"Clip run: {run['run_id']}", "day": day})
        return rows

    @app.get("/runs")
    def runs() -> list[dict]:
        return indexer.list_runs()

    @app.post("/runs")
    def start_run(body: RunRequest) -> dict:
        if not _SCENARIO_ID.match(body.scenario_id):
            raise HTTPException(status_code=404, detail="Unknown scenario")
        try:
            result = execute_scenario(cfg, indexer, body.scenario_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"run_id": result.run_id, "stats": result.stats, "summary": _level3(result)}

    @app.get("/runs/{run_id}")
    def get_run(run_id: str) -> dict:
        row = indexer.get_run(run_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Unknown run")
        return row

    @app.get("/runs/{run_id}/frames")
    def frames(
        run_id: str,
        q: str = "",
        label: str | None = None,
        zone: str | None = None,
        t_from: str | None = None,
        t_to: str | None = None,
        limit: int = Query(100, ge=1, le=2000),
    ) -> list[dict]:
        _require_run(indexer, run_id)
        found = indexer.search_frames(
            run_id,
            q=q,
            t_from=_parse_ts(t_from),
            t_to=_parse_ts(t_to),
            label=label,
            zone=zone,
            limit=limit,
        )
        return [frame.model_dump(mode="json") for frame in found]

    @app.get("/runs/{run_id}/entities")
    def entities(run_id: str) -> list[dict]:
        _require_run(indexer, run_id)
        return [entity.model_dump(mode="json") for entity in indexer.list_entities(run_id)]

    @app.get("/runs/{run_id}/visits")
    def visits(run_id: str) -> list[dict]:
        _require_run(indexer, run_id)
        return [visit.model_dump(mode="json") for visit in indexer.list_visits(run_id)]

    @app.get("/runs/{run_id}/alerts")
    def alerts(run_id: str) -> list[dict]:
        _require_run(indexer, run_id)
        return [alert.model_dump(mode="json") for alert in indexer.list_alerts(run_id)]

    @app.get("/runs/{run_id}/telemetry")
    def telemetry(run_id: str) -> list[dict]:
        _require_run(indexer, run_id)
        return indexer.list_telemetry(run_id)

    @app.get("/runs/{run_id}/summary")
    def summary(run_id: str, level: int = 3) -> dict:
        _require_run(indexer, run_id)
        found = indexer.get_summary(run_id, level)
        if found is None:
            raise HTTPException(status_code=404, detail="No summary at that level")
        return found.model_dump(mode="json")

    @app.post("/ask")
    def ask_route(body: AskRequest) -> dict:
        _require_run(indexer, body.run_id)
        client = None
        key = os.environ.get("OPENROUTER_API_KEY")
        if (body.rephrase or body.deep) and key:
            client = OpenRouterClient(key, cfg.root / "data" / "llm_cache")
        return ask(indexer, body.run_id, body.question, client, deep=body.deep).model_dump()

    @app.get("/runs/{run_id}/frames/{frame_id}/image")
    def frame_image(run_id: str, frame_id: str) -> FileResponse:
        _require_run(indexer, run_id)
        allowed = [(cfg.root / "data" / name).resolve() for name in ("clips", "clip_runs")]
        for frame in indexer.search_frames(run_id, q="", limit=2000, semantic=False):
            if frame.frame_id == frame_id and frame.image_path:
                path = Path(frame.image_path).resolve()
                if path.is_file() and any(path.is_relative_to(root) for root in allowed):
                    return FileResponse(path, media_type="image/jpeg")
        raise HTTPException(status_code=404, detail="No image for that frame")

    @app.get("/stream")
    def stream(run_id: str, pace_ms: int = Query(0, ge=0, le=5000)) -> StreamingResponse:
        _require_run(indexer, run_id)
        return StreamingResponse(replay(indexer, run_id, pace_ms), media_type="text/event-stream")

    _mount_dashboard(app, cfg.root / "web" / "dist")
    return app


def _mount_dashboard(app: FastAPI, dist: Path) -> None:
    index = dist / "index.html"
    if not index.is_file():

        @app.get("/")
        def dashboard_missing() -> dict:
            return {"ok": True, "ui": "web/dist is not built"}

        return
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/")
    def dashboard() -> FileResponse:
        return FileResponse(index)


def _require_run(indexer: Indexer, run_id: str) -> None:
    if indexer.get_run(run_id) is None:
        raise HTTPException(status_code=404, detail="Unknown run")


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Bad timestamp: {value}") from exc


def _level3(result) -> str:
    for item in result.summaries:
        if item.level == 3:
            return item.text
    return ""


def main() -> None:
    import uvicorn

    prefer = os.environ.get("EMBEDDER", "hash") == "fast"
    application = create_app(auto_seed=True, prefer_fast=prefer)
    uvicorn.run(application, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))  # noqa: S104


if __name__ == "__main__":
    main()
