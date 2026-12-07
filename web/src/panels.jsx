import { useEffect, useRef, useState } from "react";
import { api, hhmmss, post, SEVERITY } from "./api.js";

export function FrameChip({ id, onFrame }) {
  return (
    <button className="chip hover:border-sky-500 hover:text-sky-300" onClick={() => onFrame?.(id)} title="Show in activity log">
      {id}
    </button>
  );
}

export function AlertFeed({ alerts, onFrame }) {
  const ordered = [...alerts].sort((a, b) => a.ts.localeCompare(b.ts));
  return (
    <section className="panel min-w-0" aria-label="Alerts">
      <h2 className="panel-title">Alerts ({ordered.length})</h2>
      <div className="max-h-[420px] space-y-2 overflow-y-auto overflow-x-hidden p-3">
        {ordered.length === 0 && <p className="text-sm text-slate-500">No alerts.</p>}
        {ordered.map((a) => (
          <article key={a.alert_id} className="rounded border border-ink-700 bg-ink-800 p-2.5" data-testid="alert">
            <div className="flex items-center gap-2">
              <span className={`rounded px-1.5 py-0.5 text-[11px] font-bold uppercase ${SEVERITY[a.severity] || SEVERITY.low}`}>
                {a.severity}
              </span>
              <span className="break-all font-mono text-sm text-slate-100">{a.rule_id}</span>
              {a.status === "escalated" && <span className="chip">escalated</span>}
              <span className="ml-auto font-mono text-xs text-slate-400">{hhmmss(a.ts)}</span>
            </div>
            <p className="mt-1.5 break-words text-sm text-slate-300">{a.explanation}</p>
            <p className="mt-1 text-sm text-sky-300">Action: {a.recommended_action}</p>
            {a.evidence_frame_ids.length > 0 && (
              <div className="mt-2 flex flex-wrap items-center gap-1">
                <span className="text-xs text-slate-500">Evidence</span>
                {a.evidence_frame_ids.map((id) => (
                  <FrameChip key={id} id={id} onFrame={onFrame} />
                ))}
              </div>
            )}
          </article>
        ))}
      </div>
    </section>
  );
}

export function ActivityLog({ frames, focus }) {
  const [hideGated, setHideGated] = useState(false);
  const box = useRef(null);
  const rows = hideGated ? frames.filter((f) => !f.gated) : frames;
  const shown = rows.slice(-150).reverse();

  useEffect(() => {
    if (!focus || !box.current) return;
    const el = box.current.querySelector(`[data-frame="${CSS.escape(focus)}"]`);
    if (el) el.scrollIntoView({ block: "center" });
  }, [focus, frames]);

  return (
    <section className="panel flex min-h-[320px] flex-col" aria-label="Activity log">
      <h2 className="panel-title flex items-center">
        <span>Activity log ({frames.length} frames)</span>
        <label className="ml-auto flex items-center gap-1 normal-case tracking-normal">
          <input type="checkbox" checked={hideGated} onChange={(e) => setHideGated(e.target.checked)} />
          hide gated
        </label>
      </h2>
      <div ref={box} className="max-h-[780px] flex-1 overflow-auto font-mono text-xs">
        {shown.length === 0 && <p className="p-3 text-slate-500">No frames yet.</p>}
        {shown.map((f) => (
          <div
            key={f.frame_id}
            data-frame={f.frame_id}
            className={`border-b border-ink-800 px-3 py-1.5 ${focus === f.frame_id ? "bg-sky-900/40" : ""} ${f.gated ? "text-slate-500" : "text-slate-200"}`}
          >
            <span className="text-slate-400">{hhmmss(f.ts)}</span> <span className="text-slate-500">{f.frame_id}</span>
            {f.gated && <span className="ml-1 text-[10px] uppercase text-slate-500">gated</span>}
            <div>{f.caption || "(no caption)"}</div>
          </div>
        ))}
        {rows.length > shown.length && (
          <p className="p-2 text-center text-slate-500">showing newest {shown.length} of {rows.length}</p>
        )}
      </div>
    </section>
  );
}

export function EntityTimeline({ entities, visits, cutoff }) {
  const rows = entities
    .map((e) => {
      const own = visits.filter((v) => v.entity_id === e.entity_id && (!cutoff || v.t_start <= cutoff));
      return { e, own };
    })
    .filter(({ own }) => own.length > 0 || !cutoff);
  return (
    <section className="panel" aria-label="Entity timeline">
      <h2 className="panel-title">Entities ({rows.length})</h2>
      <div className="max-h-[300px] space-y-2 overflow-auto p-3">
        {rows.length === 0 && <p className="text-sm text-slate-500">No entities.</p>}
        {rows.map(({ e, own }) => (
          <div key={e.entity_id} className="rounded border border-ink-700 bg-ink-800 p-2.5" data-testid="entity">
            <div className="flex items-center gap-2">
              <span className="font-medium text-slate-100">{e.label_text}</span>
              <span className="chip">{e.entity_id}</span>
              {e.known && <span className="chip text-emerald-300">known</span>}
              <span className="ml-auto text-xs text-slate-400">{own.length || e.visit_count} visit(s)</span>
            </div>
            <ul className="mt-1.5 space-y-0.5 font-mono text-xs text-slate-300">
              {own.map((v) => (
                <li key={v.id}>
                  {hhmmss(v.t_start)}–{hhmmss(v.t_end)} · {v.zone} · {v.frame_id}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </section>
  );
}

export function TelemetryStrip({ telemetry, battery }) {
  const cell = (label, value, warn) => (
    <div className="px-3 py-1.5">
      <div className="text-[10px] uppercase tracking-wider text-slate-500">{label}</div>
      <div className={`font-mono text-sm ${warn ? "text-red-400" : "text-slate-100"}`}>{value}</div>
    </div>
  );
  const points = battery.length > 1 ? battery : [];
  const path = points
    .map((v, i) => `${(i / (points.length - 1)) * 100},${30 - (Math.max(0, Math.min(100, v)) / 100) * 28}`)
    .join(" ");
  return (
    <section className="panel flex flex-wrap items-center divide-x divide-ink-700" aria-label="Telemetry">
      {telemetry ? (
        <>
          {cell("Zone", telemetry.zone || "OUTSIDE", !telemetry.zone)}
          {cell("Battery", `${Math.round(telemetry.battery)}%`, telemetry.battery < 15)}
          {cell("Altitude", `${Math.round(telemetry.alt)} m`, telemetry.alt > 120)}
          {cell("Heading", `${Math.round(telemetry.heading)}°`)}
          {cell("State", telemetry.dock_state)}
          {cell("Fix", `${telemetry.lat.toFixed(5)}, ${telemetry.lon.toFixed(5)}`)}
          {cell("At", hhmmss(telemetry.ts))}
          {points.length > 1 && (
            <svg viewBox="0 0 100 30" className="ml-auto mr-3 h-8 w-32" role="img" aria-label="Battery trend">
              <polyline points={path} fill="none" stroke="#38bdf8" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
            </svg>
          )}
        </>
      ) : (
        <div className="px-3 py-2 text-sm text-slate-500">No telemetry in this scenario.</div>
      )}
    </section>
  );
}

export function SearchPanel({ runId, day, onFrame }) {
  const [q, setQ] = useState("");
  const [label, setLabel] = useState("");
  const [zone, setZone] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [rows, setRows] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    setRows(null);
  }, [runId]);

  const submit = async (event) => {
    event.preventDefault();
    const params = new URLSearchParams({ limit: "50" });
    if (q.trim()) params.set("q", q.trim());
    if (label) params.set("label", label);
    if (zone) params.set("zone", zone);
    if (from && day) params.set("t_from", `${day}T${from.length === 5 ? `${from}:00` : from}`);
    if (to && day) params.set("t_to", `${day}T${to.length === 5 ? `${to}:00` : to}`);
    try {
      setRows(await api(`/runs/${runId}/frames?${params}`));
      setError("");
    } catch (e) {
      setError(String(e));
    }
  };

  return (
    <section className="panel" aria-label="Search">
      <h2 className="panel-title">Search the index</h2>
      <form onSubmit={submit} className="space-y-2 p-3">
        <input className="field w-full" placeholder="text, e.g. F150 or smoke" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search text" />
        <div className="grid grid-cols-2 gap-2">
          <select className="field" value={label} onChange={(e) => setLabel(e.target.value)} aria-label="Label">
            <option value="">any label</option>
            <option value="person">person</option>
            <option value="vehicle">vehicle</option>
            <option value="truck">truck</option>
          </select>
          <select className="field" value={zone} onChange={(e) => setZone(e.target.value)} aria-label="Zone">
            <option value="">any zone</option>
            {["main_gate", "garage", "perimeter_fence", "warehouse", "dock"].map((z) => (
              <option key={z} value={z}>{z}</option>
            ))}
          </select>
          <input type="time" step="1" className="field" value={from} onChange={(e) => setFrom(e.target.value)} aria-label="From time" />
          <input type="time" step="1" className="field" value={to} onChange={(e) => setTo(e.target.value)} aria-label="To time" />
        </div>
        <button className="btn w-full" type="submit">Search</button>
      </form>
      {error && <p className="px-3 pb-2 text-sm text-red-300">{error}</p>}
      {rows && (
        <div className="max-h-56 overflow-auto border-t border-ink-700 font-mono text-xs" data-testid="search-results">
          <p className="px-3 py-1.5 text-slate-400">{rows.length} result(s)</p>
          {rows.map((f) => (
            <button key={f.frame_id} className="block w-full border-t border-ink-800 px-3 py-1.5 text-left hover:bg-ink-800" onClick={() => onFrame(f.frame_id)}>
              <span className="text-slate-400">{hhmmss(f.ts)}</span> {f.frame_id}
              <div className="text-slate-300">{f.caption}</div>
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

const SUGGESTIONS = [
  "How many times did the F150 enter?",
  "What objects were in the video?",
  "Any alerts? What should the guard do?",
  "Summarize this run",
];

export function ChatPanel({ runId, onFrame }) {
  const [messages, setMessages] = useState([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef(null);

  useEffect(() => {
    setMessages([]);
  }, [runId]);
  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [messages]);

  const send = async (question) => {
    const asked = (question ?? text).trim();
    if (!asked || busy) return;
    setText("");
    setBusy(true);
    setMessages((m) => [...m, { role: "user", text: asked }]);
    try {
      const reply = await post("/ask", { run_id: runId, question: asked });
      setMessages((m) => [...m, { role: "analyst", text: reply.answer, frames: reply.frame_ids, trace: reply.tool_trace }]);
    } catch (e) {
      setMessages((m) => [...m, { role: "analyst", text: `Error: ${e}`, frames: [] }]);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="panel flex flex-col" aria-label="Ask the analyst">
      <h2 className="panel-title">Ask the analyst</h2>
      <div className="max-h-72 min-h-[120px] space-y-2 overflow-auto p-3 text-sm" data-testid="chat">
        {messages.length === 0 && (
          <div className="flex flex-wrap gap-1.5">
            {SUGGESTIONS.map((s) => (
              <button key={s} className="chip hover:border-sky-500" onClick={() => send(s)}>{s}</button>
            ))}
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={m.role === "user" ? "text-right" : ""}>
            <div className={`inline-block max-w-[95%] rounded px-2.5 py-1.5 text-left ${m.role === "user" ? "bg-sky-900/60" : "bg-ink-800"}`}>
              {m.text}
              {m.frames?.length > 0 && (
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {m.frames.map((id) => (
                    <FrameChip key={id} id={id} onFrame={onFrame} />
                  ))}
                </div>
              )}
            </div>
          </div>
        ))}
        <div ref={end} />
      </div>
      <form
        className="flex gap-2 border-t border-ink-700 p-2"
        onSubmit={(e) => {
          e.preventDefault();
          send();
        }}
      >
        <input className="field flex-1" placeholder="Ask about this run" value={text} onChange={(e) => setText(e.target.value)} aria-label="Question" />
        <button className="btn" type="submit" disabled={busy}>Ask</button>
      </form>
    </section>
  );
}