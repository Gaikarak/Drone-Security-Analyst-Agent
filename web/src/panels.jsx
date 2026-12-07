import { useEffect, useMemo, useRef, useState } from "react";
import { api, frameImageUrl, hhmmss, post, SEV, ZONES } from "./api.js";

export function FrameChip({ id, onFrame }) {
  return (
    <button className="chip hover:border-hud hover:bg-hud/15" onClick={() => onFrame?.(id)} title="Show this frame in the feed">
      {id}
    </button>
  );
}

// ---------------------------------------------------------------- threat level

const LEVELS = [
  { min: 3, label: "CRITICAL", cls: "text-hud-crit border-hud-crit/70", note: "Immediate response" },
  { min: 2, label: "HIGH", cls: "text-orange-400 border-orange-400/70", note: "Guard action advised" },
  { min: 1, label: "ELEVATED", cls: "text-hud-warn border-hud-warn/70", note: "Review recommended" },
  { min: 0, label: "LOW", cls: "text-hud border-hud/70", note: "Informational" },
];

export function ThreatStatus({ alerts }) {
  const top = alerts.reduce((max, a) => Math.max(max, (SEV[a.severity] || SEV.low).rank), -1);
  const level =
    top < 0
      ? { label: "NOMINAL", cls: "text-hud-ok border-hud-ok/60", note: "No alert rules fired" }
      : LEVELS.find((l) => top >= l.min);
  const counts = ["critical", "high", "medium", "low"].map((s) => [s, alerts.filter((a) => a.severity === s).length]);
  return (
    <section className="panel flex items-center gap-4 p-3" aria-label="Threat level">
      <div className={`relative flex h-16 w-16 shrink-0 items-center justify-center rounded-full border-2 ${level.cls}`}>
        <span className={`absolute inset-0 rounded-full border ${level.cls} ${top >= 2 ? "animate-ping-soft" : ""}`} />
        <svg viewBox="0 0 24 24" className="h-7 w-7" fill="none" stroke="currentColor" strokeWidth="1.6">
          <path d="M12 3l8 3v5c0 5-3.4 8.3-8 10-4.6-1.7-8-5-8-10V6l8-3z" />
          {top >= 0 && <path d="M12 8v5M12 16v.5" strokeLinecap="round" />}
          {top < 0 && <path d="M8.5 12l2.5 2.5 4.5-5" strokeLinecap="round" strokeLinejoin="round" />}
        </svg>
      </div>
      <div className="min-w-0">
        <div className="label">Threat level</div>
        <div className={`font-mono text-xl font-bold tracking-widest ${level.cls.split(" ")[0]}`} data-testid="threat-level">
          {level.label}
        </div>
        <div className="text-xs text-slate-500">{level.note}</div>
        <div className="mt-1 flex gap-2 font-mono text-[11px]">
          {counts.map(([s, n]) => (
            <span key={s} className={n ? SEV[s].text : "text-slate-600"}>
              {s.slice(0, 4).toUpperCase()} {n}
            </span>
          ))}
        </div>
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- alerts + entities

export function AlertFeed({ alerts, onFrame }) {
  const ordered = [...alerts].sort((a, b) => b.ts.localeCompare(a.ts));
  return (
    <section className="panel min-w-0" aria-label="Alerts">
      <h2 className="panel-title">Alerts ({ordered.length})</h2>
      <div className="max-h-[360px] space-y-2 overflow-y-auto overflow-x-hidden p-2.5">
        {ordered.length === 0 && <p className="p-1 text-sm text-slate-500">No alerts. Rules are watching.</p>}
        {ordered.map((a) => {
          const sev = SEV[a.severity] || SEV.low;
          return (
            <article
              key={a.alert_id}
              className="relative cursor-pointer overflow-hidden rounded border border-hud/15 bg-ink-800/80 p-2.5 pl-3.5 transition hover:border-hud/50"
              data-testid="alert"
              onClick={() => a.evidence_frame_ids[0] && onFrame(a.evidence_frame_ids[0])}
            >
              <span className={`absolute inset-y-0 left-0 w-1 ${sev.bar}`} />
              <div className="flex items-center gap-2">
                <span className={`rounded-sm px-1.5 py-0.5 font-mono text-[10px] font-bold uppercase ${sev.badge}`}>{a.severity}</span>
                <span className="break-all font-mono text-xs text-slate-100">{a.rule_id}</span>
                {a.status === "escalated" && <span className="chip">escalated</span>}
                <span className="ml-auto font-mono text-[11px] text-slate-400">{hhmmss(a.ts)}</span>
              </div>
              <p className="mt-1.5 break-words text-xs leading-relaxed text-slate-300">{a.explanation}</p>
              <p className="mt-1 text-xs text-hud-glow">▸ {a.recommended_action}</p>
              {a.evidence_frame_ids.length > 0 && (
                <div className="mt-1.5 flex flex-wrap items-center gap-1" onClick={(e) => e.stopPropagation()}>
                  {a.evidence_frame_ids.map((id) => (
                    <FrameChip key={id} id={id} onFrame={onFrame} />
                  ))}
                </div>
              )}
            </article>
          );
        })}
      </div>
    </section>
  );
}

export function EntityTimeline({ entities, visits, cutoff, onFrame }) {
  const rows = entities
    .map((e) => ({ e, own: visits.filter((v) => v.entity_id === e.entity_id && (!cutoff || v.t_start <= cutoff)) }))
    .filter(({ own }) => own.length > 0 || !cutoff);
  return (
    <section className="panel" aria-label="Entity timeline">
      <h2 className="panel-title">Tracked entities ({rows.length})</h2>
      <div className="max-h-[260px] space-y-2 overflow-auto p-2.5">
        {rows.length === 0 && <p className="p-1 text-sm text-slate-500">Nothing tracked yet.</p>}
        {rows.map(({ e, own }) => (
          <div key={e.entity_id} className="rounded border border-hud/15 bg-ink-800/80 p-2.5" data-testid="entity">
            <div className="flex items-center gap-2">
              <span className={`h-2 w-2 rounded-full ${e.known ? "bg-hud-ok" : "bg-hud"} shadow-[0_0_8px_currentColor]`} />
              <span className="text-sm font-medium text-slate-100">{e.label_text}</span>
              <span className="chip">{e.entity_id}</span>
              {e.known && <span className="chip !border-hud-ok/40 !text-hud-ok">known</span>}
              <span className="ml-auto font-mono text-[11px] text-slate-400">{own.length || e.visit_count} visit(s)</span>
            </div>
            <ul className="mt-1.5 space-y-0.5 font-mono text-[11px] text-slate-400">
              {own.map((v) => (
                <li key={v.id}>
                  <button className="text-left hover:text-hud-glow" onClick={() => onFrame(v.frame_id)}>
                    {hhmmss(v.t_start)}–{hhmmss(v.t_end)} · {v.zone}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- feed viewport

const ZONE_POS = {
  main_gate: [50, 13],
  perimeter_fence: [86, 38],
  warehouse: [72, 82],
  garage: [28, 82],
  dock: [14, 38],
};

function ZoneRadar({ zone, alert }) {
  const color = alert ? "#ff3b5c" : "#22d3ee";
  return (
    <svg viewBox="0 0 100 100" className="absolute inset-0 m-auto h-full max-h-[460px] w-full" aria-hidden="true">
      <defs>
        <linearGradient id="sweepGrad" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#22d3ee" stopOpacity="0" />
          <stop offset="1" stopColor="#22d3ee" stopOpacity="0.45" />
        </linearGradient>
      </defs>
      {[45, 30, 15].map((r) => (
        <circle key={r} cx="50" cy="50" r={r} fill="none" stroke="#22d3ee" strokeOpacity="0.22" strokeWidth="0.3" />
      ))}
      <path d="M50 5V95M5 50H95" stroke="#22d3ee" strokeOpacity="0.15" strokeWidth="0.25" />
      <g className="animate-sweep" style={{ transformOrigin: "50px 50px" }}>
        <path d="M50 50 L50 5 A45 45 0 0 1 82 18 Z" fill="url(#sweepGrad)" />
      </g>
      {ZONES.map((name) => {
        const [x, y] = ZONE_POS[name];
        const active = name === zone;
        return (
          <g key={name}>
            <circle cx={x} cy={y} r={active ? 2.6 : 1.4} fill={active ? color : "#22d3ee"} fillOpacity={active ? 1 : 0.5} />
            {active && <circle cx={x} cy={y} r="3" fill="none" stroke={color} strokeWidth="0.5" className="animate-ping-soft" />}
            <text x={x} y={y + (y < 50 ? -4 : 6)} textAnchor="middle" fontSize="3" fontFamily="monospace" fill={active ? color : "#64748b"}>
              {name.toUpperCase()}
            </text>
          </g>
        );
      })}
      <circle cx="50" cy="50" r="1.2" fill="#22d3ee" />
    </svg>
  );
}

function Bracket({ pos }) {
  const base = "pointer-events-none absolute z-10 h-5 w-5 border-hud/80";
  const sides = {
    tl: "left-2 top-2 border-l-2 border-t-2",
    tr: "right-2 top-2 border-r-2 border-t-2",
    bl: "bottom-2 left-2 border-b-2 border-l-2",
    br: "bottom-2 right-2 border-b-2 border-r-2",
  };
  return <span className={`${base} ${sides[pos]}`} />;
}

export function Feed({ runId, frame, alerts, pinned, onUnpin, replaying }) {
  const [broken, setBroken] = useState(false);
  useEffect(() => {
    setBroken(false);
  }, [frame?.frame_id]);
  const hasImage = Boolean(frame?.image_path) && !broken;
  const hits = frame ? alerts.filter((a) => a.evidence_frame_ids.includes(frame.frame_id)) : [];
  const worst = hits.reduce((best, a) => ((SEV[a.severity]?.rank ?? 0) > (SEV[best?.severity]?.rank ?? -1) ? a : best), null);
  return (
    <section className="panel scanlines relative flex min-h-[300px] flex-1 flex-col overflow-hidden" aria-label="Live feed">
      <div className="relative flex-1 bg-black/70">
        <div className="scanbar" />
        {!frame && (
          <div className="absolute inset-0 flex items-center justify-center font-mono text-sm tracking-[0.3em] text-hud/70 animate-blink">
            AWAITING FEED
          </div>
        )}
        {frame && hasImage && (
          <img
            key={frame.frame_id}
            src={frameImageUrl(runId, frame.frame_id)}
            alt={frame.caption || frame.frame_id}
            className="absolute inset-0 h-full w-full object-contain"
            onError={() => setBroken(true)}
          />
        )}
        {frame && !hasImage && <ZoneRadar zone={frame.zone} alert={hits.length > 0} />}

        <Bracket pos="tl" />
        <Bracket pos="tr" />
        <Bracket pos="bl" />
        <Bracket pos="br" />
        <svg className="pointer-events-none absolute inset-0 z-10 h-full w-full" aria-hidden="true">
          <line x1="50%" y1="46%" x2="50%" y2="54%" stroke="#22d3ee" strokeOpacity="0.45" />
          <line x1="46%" y1="50%" x2="54%" y2="50%" stroke="#22d3ee" strokeOpacity="0.45" />
        </svg>
        {hits.length > 0 && <div className="pointer-events-none absolute inset-0 z-10 animate-alertpulse" />}

        <div className="absolute left-4 top-4 z-10 flex flex-wrap items-center gap-2 font-mono text-[11px] uppercase tracking-wider">
          <span className={`flex items-center gap-1.5 ${replaying ? "text-hud-crit" : "text-hud-glow"}`}>
            <span className={`h-2 w-2 rounded-full bg-current ${replaying ? "animate-blink" : ""}`} />
            {replaying ? "Live replay" : "Stored run"}
          </span>
          {frame && <span className="rounded-sm bg-black/60 px-1.5 py-0.5 text-slate-300">{frame.frame_id}</span>}
          {frame?.zone && <span className="rounded-sm bg-black/60 px-1.5 py-0.5 text-hud-glow">{frame.zone}</span>}
          {frame?.gated && <span className="rounded-sm bg-black/60 px-1.5 py-0.5 text-slate-400">gated · carried</span>}
        </div>
        <div className="absolute right-4 top-4 z-10 text-right font-mono">
          <div className="text-2xl font-bold tracking-widest text-hud-glow drop-shadow-[0_0_8px_rgba(34,211,238,0.7)]">
            {hhmmss(frame?.ts)}
          </div>
          <div className="text-[11px] text-slate-400">{frame?.ts?.slice(0, 10)}</div>
        </div>

        {worst && (
          <div className="absolute inset-x-0 top-14 z-10 mx-auto flex w-fit items-center gap-2 rounded border border-hud-crit/70 bg-black/75 px-3 py-1 font-mono text-xs uppercase tracking-widest text-hud-crit">
            <span className="animate-blink">▲</span> {worst.severity} · {worst.rule_id}
          </div>
        )}
        {pinned && (
          <button
            className="absolute bottom-24 right-4 z-20 rounded border border-hud/50 bg-black/70 px-2 py-1 font-mono text-[10px] uppercase tracking-wider text-hud-glow hover:bg-hud/20"
            onClick={onUnpin}
          >
            Pinned · release (Esc)
          </button>
        )}

        <div className="absolute inset-x-0 bottom-0 z-10 bg-gradient-to-t from-black/90 via-black/60 to-transparent px-4 pb-3 pt-8">
          <p className="max-w-3xl text-sm leading-snug text-slate-100">{frame?.caption || ""}</p>
          {frame?.objects?.length > 0 && (
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {frame.objects.map((o, i) => (
                <span key={i} className="chip bg-black/60">
                  {o.label}
                  {o.attrs?.color ? ` · ${o.attrs.color}` : ""}
                  {o.attrs?.make ? ` · ${o.attrs.make}` : ""}
                </span>
              ))}
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- timeline

export function Timeline({ frames, alerts, currentId, onPick, replay, replaying }) {
  const buckets = useMemo(() => {
    const cap = 220;
    const size = Math.max(1, Math.ceil(frames.length / cap));
    const rank = new Map();
    for (const a of alerts) {
      for (const id of a.evidence_frame_ids) rank.set(id, Math.max(rank.get(id) ?? -1, SEV[a.severity]?.rank ?? 0));
    }
    const out = [];
    for (let i = 0; i < frames.length; i += size) {
      const group = frames.slice(i, i + size);
      const hot = group.reduce((m, f) => Math.max(m, rank.get(f.frame_id) ?? -1), -1);
      const alertFrame = group.find((f) => (rank.get(f.frame_id) ?? -1) === hot && hot >= 0);
      const rep = alertFrame || group[Math.floor(group.length / 2)];
      out.push({ rep, hot, gated: group.every((f) => f.gated), ids: new Set(group.map((f) => f.frame_id)) });
    }
    return out;
  }, [frames, alerts]);
  const tone = ["bg-hud", "bg-hud-warn", "bg-orange-500", "bg-hud-crit"];
  return (
    <section className="panel p-3" aria-label="Timeline">
      <div className="mb-1.5 flex items-center justify-between font-mono text-[10px] uppercase tracking-widest text-slate-500">
        <span>{frames.length ? hhmmss(frames[0].ts) : "--:--:--"}</span>
        <span>Mission timeline · click a tick or use ← →</span>
        <span>{frames.length ? hhmmss(frames[frames.length - 1].ts) : "--:--:--"}</span>
      </div>
      <div className="flex h-9 items-end gap-px" role="group" aria-label="Frame ticks">
        {buckets.length === 0 && <div className="h-px flex-1 bg-hud/20" />}
        {buckets.map((b) => {
          const current = b.ids.has(currentId);
          const color = b.hot >= 0 ? tone[b.hot] : b.gated ? "bg-slate-600" : "bg-hud/60";
          return (
            <button
              key={b.rep.frame_id}
              onClick={() => onPick(b.rep.frame_id)}
              title={`${hhmmss(b.rep.ts)} ${b.rep.frame_id}`}
              className={`min-w-[2px] flex-1 rounded-t-sm transition-all ${color} ${
                current ? "h-9 !bg-white shadow-[0_0_10px_#fff]" : b.hot >= 0 ? "h-7" : "h-4 hover:h-6"
              }`}
            />
          );
        })}
      </div>
      {replaying && (
        <div className="mt-2.5 flex items-center gap-3">
          <span className="label w-16">{replay.status}</span>
          <input
            type="range"
            aria-label="Replay scrubber"
            className="flex-1 accent-cyan-400"
            min={0}
            max={Math.max(replay.events.length, 1)}
            value={replay.visibleCount}
            onChange={(e) => replay.setFrozenAt(Number(e.target.value))}
          />
          <span className="w-32 text-right font-mono text-[11px] text-slate-400">
            {replay.visibleCount}/{replay.events.length} events
          </span>
        </div>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- telemetry

export function TelemetryHud({ telemetry, battery }) {
  if (!telemetry) {
    return (
      <section className="panel flex items-center gap-2 px-3 py-2 font-mono text-[11px] uppercase tracking-widest text-slate-500" aria-label="Telemetry">
        <span className="h-2 w-2 rounded-full bg-slate-600" /> No telemetry link in this run
      </section>
    );
  }
  const low = telemetry.battery < 15;
  const points = battery.length > 1 ? battery : [];
  const path = points
    .map((v, i) => `${(i / (points.length - 1)) * 100},${30 - (Math.max(0, Math.min(100, v)) / 100) * 28}`)
    .join(" ");
  const cell = (label, value, warn) => (
    <div className="px-3 py-1.5">
      <div className="label">{label}</div>
      <div className={`font-mono text-sm ${warn ? "text-hud-crit" : "text-slate-100"}`}>{value}</div>
    </div>
  );
  return (
    <section className="panel flex flex-wrap items-center divide-x divide-hud/10" aria-label="Telemetry">
      <div className="flex items-center gap-3 px-3 py-1.5">
        <div className="h-3 w-24 overflow-hidden rounded-sm border border-hud/40">
          <div className={`h-full ${low ? "bg-hud-crit" : "bg-hud"}`} style={{ width: `${Math.max(0, Math.min(100, telemetry.battery))}%` }} />
        </div>
        <div>
          <div className="label">Battery</div>
          <div className={`font-mono text-sm ${low ? "text-hud-crit" : "text-slate-100"}`}>{Math.round(telemetry.battery)}%</div>
        </div>
      </div>
      {cell("Altitude", `${Math.round(telemetry.alt)} m`, telemetry.alt > 120)}
      <div className="flex items-center gap-2 px-3 py-1.5">
        <svg viewBox="0 0 24 24" className="h-6 w-6 text-hud" style={{ transform: `rotate(${telemetry.heading}deg)` }} aria-hidden="true">
          <path d="M12 2l4 10-4-2-4 2z" fill="currentColor" />
          <circle cx="12" cy="14" r="7" fill="none" stroke="currentColor" strokeOpacity="0.4" />
        </svg>
        <div>
          <div className="label">Heading</div>
          <div className="font-mono text-sm text-slate-100">{Math.round(telemetry.heading)}°</div>
        </div>
      </div>
      {cell("Zone", telemetry.zone || "OUTSIDE", !telemetry.zone)}
      {cell("State", telemetry.dock_state)}
      {cell("Fix", `${telemetry.lat.toFixed(5)}, ${telemetry.lon.toFixed(5)}`)}
      {points.length > 1 && (
        <svg viewBox="0 0 100 30" className="ml-auto mr-3 h-8 w-32" role="img" aria-label="Battery trend">
          <polyline points={path} fill="none" stroke="#22d3ee" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
        </svg>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- right-hand tabs

export function ActivityLog({ frames, focus, onFrame }) {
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
    <section className="flex h-full min-h-0 flex-col" aria-label="Activity log">
      <div className="flex items-center border-b border-hud/10 px-3 py-2 font-mono text-[11px] uppercase tracking-widest text-slate-500">
        <span>{frames.length} frames</span>
        <label className="ml-auto flex items-center gap-1.5 normal-case tracking-normal">
          <input type="checkbox" checked={hideGated} onChange={(e) => setHideGated(e.target.checked)} className="accent-cyan-400" />
          hide gated
        </label>
      </div>
      <div ref={box} className="min-h-0 flex-1 overflow-auto font-mono text-xs">
        {shown.length === 0 && <p className="p-3 text-slate-500">No frames yet.</p>}
        {shown.map((f) => (
          <button
            key={f.frame_id}
            data-frame={f.frame_id}
            onClick={() => onFrame(f.frame_id)}
            className={`block w-full border-b border-hud/5 px-3 py-1.5 text-left hover:bg-hud/10 ${
              focus === f.frame_id ? "bg-hud/15" : ""
            } ${f.gated ? "text-slate-500" : "text-slate-200"}`}
          >
            <span className="text-hud-glow/80">{hhmmss(f.ts)}</span> <span className="text-slate-500">{f.frame_id}</span>
            {f.gated && <span className="ml-1 text-[10px] uppercase text-slate-600">gated</span>}
            <div className="font-sans text-[13px]">{f.caption || "(no caption)"}</div>
          </button>
        ))}
        {rows.length > shown.length && <p className="p-2 text-center text-slate-500">newest {shown.length} of {rows.length}</p>}
      </div>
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
    <section className="flex h-full min-h-0 flex-col" aria-label="Search">
      <form onSubmit={submit} className="space-y-2 p-3">
        <input className="field w-full" placeholder="Search captions, e.g. red car or smoke" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search text" />
        <div className="grid grid-cols-2 gap-2">
          <select className="field" value={label} onChange={(e) => setLabel(e.target.value)} aria-label="Label">
            <option value="">any object</option>
            <option value="person">person</option>
            <option value="vehicle">vehicle</option>
            <option value="truck">truck</option>
          </select>
          <select className="field" value={zone} onChange={(e) => setZone(e.target.value)} aria-label="Zone">
            <option value="">any zone</option>
            {ZONES.map((z) => (
              <option key={z} value={z}>{z}</option>
            ))}
          </select>
          <input type="time" step="1" className="field" value={from} onChange={(e) => setFrom(e.target.value)} aria-label="From time" />
          <input type="time" step="1" className="field" value={to} onChange={(e) => setTo(e.target.value)} aria-label="To time" />
        </div>
        <p className="text-[11px] text-slate-500">Object and zone filters only match frames where that object was detected.</p>
        <button className="btn btn-primary w-full" type="submit">Search index</button>
      </form>
      {error && <p className="px-3 pb-2 text-sm text-hud-crit">{error}</p>}
      {rows && (
        <div className="min-h-0 flex-1 overflow-auto border-t border-hud/10 font-mono text-xs" data-testid="search-results">
          <p className="px-3 py-1.5 text-slate-400">{rows.length} result(s)</p>
          {rows.map((f) => (
            <button key={f.frame_id} className="block w-full border-t border-hud/5 px-3 py-1.5 text-left hover:bg-hud/10" onClick={() => onFrame(f.frame_id)}>
              <span className="text-hud-glow/80">{hhmmss(f.ts)}</span> {f.frame_id}
              <div className="font-sans text-[13px] text-slate-300">{f.caption}</div>
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

const SUGGESTIONS = [
  "Is anything suspicious?",
  "What objects were seen?",
  "Was there a car?",
  "What should the guard do?",
  "Summarize this run",
];

export function ChatPanel({ runId, onFrame, llmAvailable }) {
  const [messages, setMessages] = useState([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [deep, setDeep] = useState(false);
  const end = useRef(null);

  useEffect(() => {
    setDeep(llmAvailable);
  }, [llmAvailable]);
  useEffect(() => {
    setMessages([]);
  }, [runId]);
  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [messages, busy]);

  const send = async (question) => {
    const asked = (question ?? text).trim();
    if (!asked || busy) return;
    setText("");
    setBusy(true);
    setMessages((m) => [...m, { role: "user", text: asked }]);
    try {
      const reply = await post("/ask", { run_id: runId, question: asked, deep: deep && llmAvailable });
      setMessages((m) => [...m, { role: "analyst", text: reply.answer, frames: reply.frame_ids, trace: reply.tool_trace }]);
    } catch (e) {
      setMessages((m) => [...m, { role: "analyst", text: `Error: ${e}`, frames: [], trace: [] }]);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="flex h-full min-h-0 flex-col" aria-label="Ask the analyst">
      <div className="flex items-center gap-2 border-b border-hud/10 px-3 py-2 text-xs">
        <label className={`flex items-center gap-2 font-mono uppercase tracking-wider ${llmAvailable ? "text-hud-glow" : "text-slate-600"}`}>
          <input type="checkbox" className="accent-cyan-400" checked={deep && llmAvailable} disabled={!llmAvailable} onChange={(e) => setDeep(e.target.checked)} />
          Deep analysis (LLM)
        </label>
        <span className="ml-auto text-slate-500">{llmAvailable ? "free model, grounded" : "offline: no API key"}</span>
      </div>
      <div className="min-h-0 flex-1 space-y-2.5 overflow-auto p-3 text-sm" data-testid="chat">
        {messages.length === 0 && (
          <div>
            <p className="mb-2 text-xs text-slate-500">Ask in plain language. Answers cite frames you can click.</p>
            <div className="flex flex-wrap gap-1.5">
              {SUGGESTIONS.map((s) => (
                <button key={s} className="chip hover:border-hud hover:bg-hud/15" onClick={() => send(s)}>{s}</button>
              ))}
            </div>
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={m.role === "user" ? "text-right" : ""}>
            <div
              className={`inline-block max-w-[95%] rounded border px-2.5 py-1.5 text-left ${
                m.role === "user" ? "border-hud/40 bg-hud/10 text-slate-100" : "border-hud/15 bg-ink-800/90 text-slate-200"
              }`}
            >
              {m.text}
              {m.role === "analyst" && m.trace?.length > 0 && (
                <div className="mt-1.5 font-mono text-[10px] uppercase tracking-widest text-slate-500">
                  {m.trace.includes("llm") ? "LLM · validated against run data" : "Exact · from indexed data"}
                </div>
              )}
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
        {busy && <div className="font-mono text-xs uppercase tracking-widest text-hud animate-blink">Analyzing run data…</div>}
        <div ref={end} />
      </div>
      <form
        className="flex gap-2 border-t border-hud/10 p-2"
        onSubmit={(e) => {
          e.preventDefault();
          send();
        }}
      >
        <input className="field flex-1" placeholder="Ask about this run" value={text} onChange={(e) => setText(e.target.value)} aria-label="Question" />
        <button className="btn btn-primary" type="submit" disabled={busy}>Ask</button>
      </form>
    </section>
  );
}
