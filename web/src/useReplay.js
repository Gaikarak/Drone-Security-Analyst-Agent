import { useCallback, useEffect, useRef, useState } from "react";

// Replays a stored run over SSE. The server paces events; the browser buffers them,
// so the scrubber can move back over everything received so far.
export function useReplay(runId) {
  const [events, setEvents] = useState([]);
  const [status, setStatus] = useState("idle"); // idle | playing | done
  const [frozenAt, setFrozenAt] = useState(null); // null follows the live edge
  const source = useRef(null);
  const buffer = useRef([]);
  const timer = useRef(null);

  const flush = useCallback(() => {
    if (buffer.current.length) {
      const batch = buffer.current;
      buffer.current = [];
      setEvents((prev) => prev.concat(batch));
    }
  }, []);

  const stop = useCallback(() => {
    if (source.current) source.current.close();
    source.current = null;
    clearInterval(timer.current);
    flush();
  }, [flush]);

  const reset = useCallback(() => {
    stop();
    buffer.current = [];
    setEvents([]);
    setStatus("idle");
    setFrozenAt(null);
  }, [stop]);

  const start = useCallback(
    (paceMs) => {
      stop();
      buffer.current = [];
      setEvents([]);
      setFrozenAt(null);
      setStatus("playing");
      const es = new EventSource(`/stream?run_id=${encodeURIComponent(runId)}&pace_ms=${paceMs}`);
      source.current = es;
      timer.current = setInterval(flush, 80);
      es.onmessage = (message) => {
        const event = JSON.parse(message.data);
        if (event.type === "done") {
          es.close();
          source.current = null;
          clearInterval(timer.current);
          flush();
          setStatus("done");
          return;
        }
        buffer.current.push(event);
      };
      es.onerror = () => {
        es.close();
        source.current = null;
        clearInterval(timer.current);
        flush();
        setStatus((s) => (s === "playing" ? "done" : s));
      };
    },
    [runId, stop, flush],
  );

  useEffect(() => reset, [runId, reset]);

  const visibleCount = frozenAt === null ? events.length : Math.min(frozenAt, events.length);
  return { events, status, start, reset, frozenAt, setFrozenAt, visibleCount };
}