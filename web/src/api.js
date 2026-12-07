export async function api(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) {
    throw new Error(`${response.status} ${await response.text()}`);
  }
  return response.json();
}

export function post(path, body) {
  return api(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export const hhmmss = (iso) => (iso ? iso.slice(11, 19) : "--:--:--");

export const frameImageUrl = (runId, frameId) =>
  `/runs/${encodeURIComponent(runId)}/frames/${encodeURIComponent(frameId)}/image`;

export const ZONES = ["main_gate", "garage", "perimeter_fence", "warehouse", "dock"];

// Full class names so Tailwind can see them.
export const SEV = {
  critical: { rank: 3, badge: "bg-hud-crit text-white", bar: "bg-hud-crit", text: "text-hud-crit", tick: "bg-hud-crit" },
  high: { rank: 2, badge: "bg-orange-500 text-white", bar: "bg-orange-500", text: "text-orange-400", tick: "bg-orange-500" },
  medium: { rank: 1, badge: "bg-hud-warn text-ink-950", bar: "bg-hud-warn", text: "text-hud-warn", tick: "bg-hud-warn" },
  low: { rank: 0, badge: "bg-hud text-ink-950", bar: "bg-hud", text: "text-hud", tick: "bg-hud" },
};
