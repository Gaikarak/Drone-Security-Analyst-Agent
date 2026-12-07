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

export const SEVERITY = {
  critical: "bg-red-600/90 text-white",
  high: "bg-orange-500/90 text-white",
  medium: "bg-amber-400/90 text-ink-950",
  low: "bg-sky-500/90 text-white",
};