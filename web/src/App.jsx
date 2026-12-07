import { useCallback, useEffect, useMemo, useState } from "react";
import { api, hhmmss, post } from "./api.js";
import { useReplay } from "./useReplay.js";
import {
  ActivityLog,
  AlertFeed,
  ChatPanel,
  EntityTimeline,
  Feed,
  SearchPanel,
  TelemetryHud,
  ThreatStatus,
  Timeline,
} from "./panels.jsx";

const SPEEDS = [
  { label: "Real-time", ms: 1000 },
  { label: "Slow", ms: 250 },
  { label: "Normal", ms: 60 },
  { label: "Fast", ms: 10 },
  { label: "Instant", ms: 0 },
];

const TABS = [
  { id: "analyst", label: "Analyst" },
  { id: "search", label: "Search" },
  { id: "log", label: "Log" },
];

function DroneMark() {
  return (
    <svg viewBox="0 0 32 32" className="h-9 w-9 text-hud drop-shadow-[0_0_8px_rgba(34,211,238,0.8)]" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <circle cx="7" cy="7" r="4" />
      <circle cx="25" cy="7" r="4" />
      <circle cx="7" cy="25" r="4" />
      <circle cx="25" cy="25" r="4" />
      <path d="M10 10l12 12M22 10L10 22" />
      <rect x="12.5" y="12.5" width="7" height="7" rx="1.5" fill="currentColor" fillOpacity="0.25" />
    </svg>
  );
}

export default function App() {
  const [scenarios, setScenarios] = useState([]);
  const [runId, setRunId] = useState("");
  const [data, setData] = useState({ run: null, alerts: [], frames: [], entities: [], visits: [], telemetry: [], summary: "" });
  const [error, setError] = useState("");
  const [speed, setSpeed] = useState(SPEEDS[2].ms);
  const [focusFrame, setFocusFrame] = useState(null);
  const [tab, setTab] = useState("analyst");
  const [mode, setMode] = useState("offline");
  const replay = useReplay(runId);

  useEffect(() => {
    api("/scenarios")
      .then((rows) => {
        setScenarios(rows);
        const preferred = rows.find((row) => row.id === "s02_loiter_gate") || rows[0];
        if (preferred) setRunId(preferred.id);
      })
      .catch((e) => setError(String(e)));
    api("/health").then((h) => setMode(h.mode)).catch(() => {});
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
    setFocusFrame(null);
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

  // Pinned frame wins; at rest, open on the first piece of alert evidence; while replaying, follow the live edge.
  const pinned = focusFrame ? data.frames.find((f) => f.frame_id === focusFrame) || null : null;
  const restingFrame =
    !replaying && data.alerts.length ? data.frames.find((f) => f.frame_id === data.alerts[0].evidence_frame_ids[0]) : null;
  const current = pinned || restingFrame || view.frames[view.frames.length - 1] || null;

  const step = useCallback(
    (delta) => {
      const list = view.frames;
      if (!list.length) return;
      const at = list.findIndex((f) => f.frame_id === current?.frame_id);
      const next = list[Math.min(list.length - 1, Math.max(0, (at < 0 ? list.length - 1 : at) + delta))];
      setFocusFrame(next.frame_id);
    },
    [view.frames, current],
  );

  useEffect(() => {
    const onKey = (e) => {
      if (["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName)) return;
      if (e.key === "ArrowRight") step(1);
      else if (e.key === "ArrowLeft") step(-1);
      else if (e.key === "Escape") setFocusFrame(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [step]);

  const showFrame = (id) => {
    setFocusFrame(id);
  };

  const scenario = scenarios.find((s) => s.id === runId);
  const stats = data.run?.stats;
  const llmAvailable = mode === "openrouter";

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
    <div className="flex min-h-screen flex-col gap-3 p-3 lg:h-screen">
      <header className="panel flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2.5">
        <div className="flex items-center gap-3">
          <DroneMark />
          <div>
            <h1 className="font-mono text-lg font-bold leading-none tracking-[0.25em] text-white">SENTINEL</h1>
            <p className="mt-1 font-mono text-[10px] uppercase tracking-[0.2em] text-hud/80">Drone security analyst</p>
          </div>
        </div>

        <label className="flex items-center gap-2">
          <span className="label">Mission</span>
          <select className="field max-w-[320px]" value={runId} onChange={(e) => setRunId(e.target.value)} aria-label="Scenario">
            {scenarios.map((s) => (
              <option key={s.id} value={s.id}>
                {s.id.slice(0, 3).toUpperCase()} · {s.name}
              </option>
            ))}
          </select>
        </label>

        <div className="flex flex-wrap items-center gap-2">
          <button className="btn btn-primary" onClick={() => replay.start(speed)} disabled={!runId}>
            {replaying ? "↻ Restart" : "▶ Play"}
          </button>
          <select className="field" value={speed} onChange={(e) => setSpeed(Number(e.target.value))} aria-label="Replay speed">
            {SPEEDS.map((s) => (
              <option key={s.label} value={s.ms}>{s.label}</option>
            ))}
          </select>
          {replay.status === "playing" && (
            <button className="btn" onClick={() => replay.setFrozenAt(replay.frozenAt === null ? replay.events.length : null)}>
              {replay.frozenAt === null ? "❚❚ Hold" : "● Follow"}
            </button>
          )}
          {replaying && <button className="btn" onClick={replay.reset}>■ Stop</button>}
          <button className="btn" onClick={rerun} title="Re-run the scenario through the pipeline">Re-run</button>
        </div>

        <div className="ml-auto flex items-center gap-4">
          <div className="text-right font-mono">
            <div className="text-xl font-bold leading-none tracking-widest text-hud-glow">
              {hhmmss(view.clock || current?.ts)}
            </div>
            <div className="mt-1 text-[10px] uppercase tracking-widest text-slate-500">
              {scenario?.day || ""}
              {stats ? ` · gate ${stats.processed}/${stats.frames} (${(stats.pass_rate * 100).toFixed(0)}%)` : ""}
            </div>
          </div>
          <span
            className={`flex items-center gap-1.5 rounded-sm border px-2 py-1 font-mono text-[10px] uppercase tracking-widest ${
              llmAvailable ? "border-hud-ok/50 text-hud-ok" : "border-slate-600 text-slate-400"
            }`}
            title={llmAvailable ? "OpenRouter free models enabled" : "No OPENROUTER_API_KEY: answers are built offline"}
          >
            <span className="h-1.5 w-1.5 rounded-full bg-current" />
            {llmAvailable ? "LLM link" : "Offline"}
          </span>
        </div>
      </header>

      {error && <div role="alert" className="rounded border border-hud-crit/60 bg-hud-crit/10 px-3 py-2 text-sm text-hud-crit">{error}</div>}

      <div className="grid min-h-0 flex-1 gap-3 lg:grid-cols-[320px_minmax(0,1fr)_380px]">
        <aside className="flex min-h-0 min-w-0 flex-col gap-3 overflow-y-auto pr-0.5">
          <ThreatStatus alerts={view.alerts} />
          <AlertFeed alerts={view.alerts} onFrame={showFrame} />
          <EntityTimeline entities={data.entities} visits={data.visits} cutoff={view.cutoff} onFrame={showFrame} />
        </aside>

        <main className="flex min-h-0 min-w-0 flex-col gap-3">
          <Feed
            runId={runId}
            frame={current}
            alerts={view.alerts}
            pinned={Boolean(pinned)}
            onUnpin={() => setFocusFrame(null)}
            replaying={replay.status === "playing"}
          />
          <Timeline
            frames={view.frames}
            alerts={view.alerts}
            currentId={current?.frame_id}
            onPick={showFrame}
            replay={replay}
            replaying={replaying}
          />
          <TelemetryHud telemetry={view.telemetry} battery={view.battery} />
          <div className="panel px-3 py-2 text-sm leading-relaxed text-slate-300" data-testid="summary">
            <span className="label mr-2">Run summary</span>
            {data.summary || "No summary for this run."}
          </div>
        </main>

        <aside className="panel flex min-h-[460px] min-w-0 flex-col lg:min-h-0">
          <div role="tablist" className="flex border-b border-hud/15">
            {TABS.map((t) => (
              <button key={t.id} role="tab" aria-selected={tab === t.id} className="tab" onClick={() => setTab(t.id)}>
                {t.label}
                {t.id === "log" ? ` (${view.frames.length})` : ""}
              </button>
            ))}
          </div>
          <div className="min-h-0 flex-1">
            {tab === "analyst" && <ChatPanel runId={runId} onFrame={showFrame} llmAvailable={llmAvailable} />}
            {tab === "search" && <SearchPanel runId={runId} day={scenario?.day} onFrame={showFrame} />}
            {tab === "log" && <ActivityLog frames={view.frames} focus={current?.frame_id} onFrame={showFrame} />}
          </div>
        </aside>
      </div>
    </div>
  );
}
