import { useCallback, useEffect, useMemo, useState } from "react";
import { api, hhmmss, post } from "./api.js";
import { useReplay } from "./useReplay.js";
import { ActivityLog, AlertFeed, ChatPanel, EntityTimeline, SearchPanel, TelemetryStrip } from "./panels.jsx";

const SPEEDS = [
  { label: "Slow", ms: 120 },
  { label: "Normal", ms: 30 },
  { label: "Fast", ms: 4 },
  { label: "Instant", ms: 0 },
];

export default function App() {
  const [scenarios, setScenarios] = useState([]);
  const [runId, setRunId] = useState("");
  const [data, setData] = useState({ run: null, alerts: [], frames: [], entities: [], visits: [], telemetry: [], summary: "" });
  const [error, setError] = useState("");
  const [speed, setSpeed] = useState(SPEEDS[1].ms);
  const [focusFrame, setFocusFrame] = useState(null);
  const replay = useReplay(runId);

  useEffect(() => {
    api("/scenarios")
      .then((rows) => {
        setScenarios(rows);
        const preferred = rows.find((row) => row.id === "s02_loiter_gate") || rows[0];
        if (preferred) setRunId(preferred.id);
      })
      .catch((e) => setError(String(e)));
  }, []);

  const load = useCallback(async (id) => {
    if (!id) return;
    try {
      const base = `/runs/${id}`;
      const [run, alerts, frames, entities, visits, telemetry, summary] = await Promise.all([
        api(base),
        api(`${base}/alerts`),
        api(`${base}/frames?limit=2000`),
        api(`${base}/entities`),
        api(`${base}/visits`),
        api(`${base}/telemetry`),
        api(`${base}/summary`).catch(() => ({ text: "" })),
      ]);
      setData({ run, alerts, frames, entities, visits, telemetry, summary: summary.text });
      setError("");
    } catch (e) {
      setError(String(e));
    }
  }, []);

  useEffect(() => {
    load(runId);
  }, [runId, load]);

  const replaying = replay.status !== "idle";
  const shown = replay.events.slice(0, replay.visibleCount);

  // Everything below is derived from either the stored run (idle) or the events replayed so far.
  const view = useMemo(() => {
    if (!replaying) {
      return {
        clock: null,
        alerts: data.alerts,
        frames: data.frames,
        telemetry: data.telemetry[data.telemetry.length - 1] || null,
        battery: data.telemetry.map((t) => t.battery),
        cutoff: null,
      };
    }
    const alerts = new Map();
    const frames = [];
    const tele = [];
    let clock = null;
    for (const ev of shown) {
      if (ev.type === "alert") alerts.set(ev.alert.alert_id, ev.alert);
      else if (ev.type === "frame") frames.push(ev.frame);
      else if (ev.type === "telemetry") tele.push(ev.telemetry);
      const ts = ev.frame?.ts || ev.telemetry?.ts || ev.alert?.ts;
      if (ts) clock = ts;
    }
    return {
      clock,
      alerts: [...alerts.values()],
      frames,
      telemetry: tele[tele.length - 1] || null,
      battery: tele.map((t) => t.battery),
      cutoff: clock,
    };
  }, [replaying, shown, data]);

  const scenario = scenarios.find((s) => s.id === runId);
  const stats = data.run?.stats;

  const rerun = async () => {
    replay.reset();
    try {
      await post("/runs", { scenario_id: runId });
      await load(runId);
    } catch (e) {
      setError(String(e));
    }
  };

  return (
    <div className="mx-auto flex min-h-full max-w-[1500px] flex-col gap-3 p-3">
      <header className="panel flex flex-wrap items-center gap-3 px-3 py-2">
        <div className="mr-2">
          <h1 className="text-base font-semibold text-slate-100">Drone Security Analyst</h1>
          <p className="text-xs text-slate-400">Rules decide alerts. Models only describe.</p>
        </div>
        <label className="flex items-center gap-2 text-sm">
          <span className="text-slate-400">Scenario</span>
          <select className="field" value={runId} onChange={(e) => setRunId(e.target.value)} aria-label="Scenario">
            {scenarios.map((s) => (
              <option key={s.id} value={s.id}>
                {s.id.slice(0, 3).toUpperCase()} · {s.name}
              </option>
            ))}
          </select>
        </label>
        <div className="flex items-center gap-2">
          <select className="field" value={speed} onChange={(e) => setSpeed(Number(e.target.value))} aria-label="Replay speed">
            {SPEEDS.map((s) => (
              <option key={s.label} value={s.ms}>{s.label}</option>
            ))}
          </select>
          <button className="btn" onClick={() => replay.start(speed)} disabled={!runId}>
            {replaying ? "Restart" : "Replay"}
          </button>
          {replay.status === "playing" && (
            <button
              className="btn"
              onClick={() => replay.setFrozenAt(replay.frozenAt === null ? replay.events.length : null)}
            >
              {replay.frozenAt === null ? "Pause view" : "Follow live"}
            </button>
          )}
          {replaying && <button className="btn" onClick={replay.reset}>Stop</button>}
          <button className="btn" onClick={rerun} title="Re-run the scenario through the pipeline">Re-run</button>
        </div>
        <div className="ml-auto text-right font-mono text-xs text-slate-400">
          <div>{scenario ? `${scenario.day} ${view.clock ? hhmmss(view.clock) : "stored run"}` : ""}</div>
          {stats && (
            <div>
              gate {stats.processed}/{stats.frames} frames processed ({(stats.pass_rate * 100).toFixed(1)}%)
            </div>
          )}
        </div>
      </header>

      {replaying && (
        <div className="panel flex items-center gap-3 px-3 py-2">
          <span className="w-16 text-xs uppercase tracking-wider text-slate-400">{replay.status}</span>
          <input
            type="range"
            aria-label="Replay scrubber"
            className="flex-1 accent-sky-500"
            min={0}
            max={Math.max(replay.events.length, 1)}
            value={replay.visibleCount}
            onChange={(e) => replay.setFrozenAt(Number(e.target.value))}
          />
          <span className="w-28 text-right font-mono text-xs text-slate-400">
            {replay.visibleCount} / {replay.events.length} events
          </span>
        </div>
      )}

      {error && <div role="alert" className="rounded border border-red-700 bg-red-950 px-3 py-2 text-sm text-red-200">{error}</div>}

      <div className="panel px-3 py-2 text-sm text-slate-300" data-testid="summary">
        <span className="mr-2 text-xs font-semibold uppercase tracking-wider text-slate-400">Run summary</span>
        {data.summary || "No summary for this run."}
      </div>

      <TelemetryStrip telemetry={view.telemetry} battery={view.battery} />

      <div className="grid gap-3 lg:grid-cols-3">
        <div className="flex min-w-0 flex-col gap-3">
          <AlertFeed alerts={view.alerts} onFrame={setFocusFrame} />
          <EntityTimeline entities={data.entities} visits={data.visits} cutoff={view.cutoff} />
        </div>
        <ActivityLog frames={view.frames} focus={focusFrame} />
        <div className="flex min-w-0 flex-col gap-3">
          <SearchPanel runId={runId} day={scenario?.day} onFrame={setFocusFrame} />
          <ChatPanel runId={runId} onFrame={setFocusFrame} />
        </div>
      </div>
    </div>
  );
}