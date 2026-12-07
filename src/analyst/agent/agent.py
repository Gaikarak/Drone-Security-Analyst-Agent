"""Offline composer. Every answer is built from tool JSON and cites frame ids or timestamps.

An optional OpenRouter pass may rephrase the grounded draft; it is discarded if it adds a number or
frame id that the draft did not contain, or drops a citation.
"""

import json
import re

from analyst.agent import tools
from analyst.agent.prompts import SYSTEM_PROMPT
from analyst.index.sql import Indexer, query_tokens
from analyst.llm.openrouter import OpenRouterClient
from analyst.models import Answer

NOTHING = "Nothing matched for that question."

_FILLER = {
    "how", "many", "times", "time", "did", "does", "do", "enter", "entered", "enters", "visit", "visited",
    "come", "came", "appear", "appeared", "show", "up", "again", "through", "was", "were", "the", "a", "an",
    "there", "in", "video", "any", "what", "which", "when", "who", "is", "are", "have", "has", "been", "seen",
    "see", "happen", "happened", "me", "tell", "about", "of", "to", "at", "on", "and", "or", "anything",
}


def ask(
    indexer: Indexer,
    run_id: str,
    question: str,
    client: OpenRouterClient | None = None,
    deep: bool = False,
) -> Answer:
    """Exact intents (counts, alerts, objects) always come from SQL. With deep=True and a client,
    open questions that the intents cannot answer go to the LLM, which sees only a read-only snapshot
    of the run and is discarded if it cites a frame or time that is not in that snapshot."""
    text = question.strip()
    answer = _compose(indexer, run_id, text)
    if client is not None and deep and _is_open(answer):
        open_answer = _open_answer(indexer, run_id, text, client)
        if open_answer is not None:
            return open_answer
    if client is not None and answer.frame_ids and answer.answer != NOTHING:
        answer.answer = _rephrase(client, question, answer.answer)
    return answer


def _is_open(answer: Answer) -> bool:
    return answer.answer == NOTHING or answer.tool_trace in (["search_frames"], ["assess_threat"])


_RISK = ("suspicious", "suspect", "intru", "threat", "unusual", "anomal", "danger", "wrong", "break-in",
         "break in", "trespass", "breach", "risk", "safe", "secure", "normal", "concern", "worry", "malicious")


def _compose(indexer: Indexer, run_id: str, text: str) -> Answer:
    low = text.lower()
    if "how many" in low and "alert" in low:
        return _alerts(indexer, run_id, text, count_only=True)
    if "alert" in low or "guard" in low or "should we" in low or "what should" in low:
        return _alerts(indexer, run_id, text)
    if any(word in low for word in _RISK):
        return _assess(indexer, run_id, text)
    if "how many" in low:
        return _count(indexer, run_id, text)
    if re.search(r"\bobjects?\b", low) or "what was in" in low or "what is in" in low:
        return _objects(indexer, run_id, text)
    if "summar" in low or "what happened" in low or "overview" in low:
        return _summary(indexer, run_id, text)
    return _search(indexer, run_id, text)


def _count(indexer: Indexer, run_id: str, text: str) -> Answer:
    needle = _subject(text)
    rows = tools.entity_timeline(indexer, run_id, needle)
    trace = ["entity_timeline"]
    if not rows:
        return Answer(question=text, answer=NOTHING, tool_trace=trace)
    sentences: list[str] = []
    frames: list[str] = []
    for row in rows:
        stamps = ", ".join(visit["t_start"][11:] for visit in row["visits"])
        ids = [visit["frame_id"] for visit in row["visits"]]
        frames.extend(ids)
        plural = "time" if row["visit_count"] == 1 else "times"
        sentences.append(
            f"{row['label_text']} ({row['entity_id']}) entered {row['visit_count']} {plural} "
            f"at {stamps} (frames {', '.join(ids)})."
        )
    return Answer(question=text, answer=" ".join(sentences), frame_ids=frames, tool_trace=trace)


def _objects(indexer: Indexer, run_id: str, text: str) -> Answer:
    counts = tools.count_objects(indexer, run_id)
    entities = tools.entity_timeline(indexer, run_id)
    trace = ["count_objects", "entity_timeline"]
    if not counts:
        return Answer(question=text, answer=NOTHING, tool_trace=trace)
    parts = []
    frames: list[str] = []
    for row in entities:
        first = row["visits"][0] if row["visits"] else None
        cite = f" first at {first['t_start'][11:]} in {first['frame_id']}" if first else ""
        parts.append(f"{row['label_text']} ({row['type']}){cite}")
        if first:
            frames.append(first["frame_id"])
    totals = ", ".join(f"{label} x{count}" for label, count in sorted(counts.items()))
    return Answer(
        question=text,
        answer=f"Objects seen: {totals}. {'; '.join(_collapse(parts))}.",
        frame_ids=frames,
        tool_trace=trace,
    )


def _alerts(indexer: Indexer, run_id: str, text: str, count_only: bool = False) -> Answer:
    alerts = tools.list_alerts(indexer, run_id)
    trace = ["list_alerts"]
    if not alerts:
        return Answer(question=text, answer="Nothing matched: there are no alerts on this run.", tool_trace=trace)
    frames: list[str] = []
    sentences = []
    for alert in alerts:
        frames.extend(fid for fid in alert["evidence_frame_ids"] if fid not in frames)
        evidence = ", ".join(alert["evidence_frame_ids"]) or "telemetry"
        sentences.append(
            f"{alert['alert_id']} {alert['severity']} {alert['rule_id']} at {alert['ts'][11:]} "
            f"(evidence {evidence})"
        )
    head = f"{len(alerts)} alert{'s' if len(alerts) != 1 else ''}: " + "; ".join(sentences) + "."
    if not count_only:
        order = {"critical": 3, "high": 2, "medium": 1, "low": 0}
        top = max(alerts, key=lambda row: order.get(row["severity"], 0))
        head += f" Recommended: {top['recommended_action']}"
    return Answer(question=text, answer=head, frame_ids=frames, tool_trace=trace)


def _summary(indexer: Indexer, run_id: str, text: str) -> Answer:
    summary = tools.get_summary(indexer, run_id, 3)
    if not summary:
        return Answer(question=text, answer=NOTHING, tool_trace=["get_summary"])
    alerts = tools.list_alerts(indexer, run_id)
    frames = [fid for alert in alerts for fid in alert["evidence_frame_ids"]]
    return Answer(question=text, answer=summary, frame_ids=list(dict.fromkeys(frames)), tool_trace=["get_summary"])


def _collapse(parts: list[str]) -> list[str]:
    """Identical entries (two people described the same way) become '2 x ...' instead of repeating."""
    counts: dict[str, int] = {}
    for part in parts:
        counts[part] = counts.get(part, 0) + 1
    return [part if n == 1 else f"{n} x {part}" for part, n in counts.items()]


def _assess(indexer: Indexer, run_id: str, text: str) -> Answer:
    """'Is anything suspicious?' Answered from the rule engine's alerts plus who was seen, never from a model."""
    alerts = tools.list_alerts(indexer, run_id)
    entities = tools.entity_timeline(indexer, run_id)
    trace = ["assess_threat"]
    if not alerts and not entities:
        return Answer(question=text, answer=NOTHING, tool_trace=trace)
    order = {"critical": 3, "high": 2, "medium": 1, "low": 0}
    frames: list[str] = []
    if alerts:
        grouped: dict[str, tuple[int, str]] = {}
        for alert in alerts:
            count, worst = grouped.get(alert["rule_id"], (0, "low"))
            grouped[alert["rule_id"]] = (count + 1, max(worst, alert["severity"], key=lambda s: order.get(s, 0)))
            frames.extend(alert["evidence_frame_ids"])
        top = max(alerts, key=lambda row: order.get(row["severity"], 0))
        rules = ", ".join(f"{rule} x{count} ({sev})" for rule, (count, sev) in grouped.items())
        lead = (
            f"The rule engine flagged {len(alerts)} alert{'s' if len(alerts) != 1 else ''}, "
            f"highest severity {top['severity']}: {rules}."
        )
        tail = f" Recommended: {top['recommended_action']}"
    else:
        lead = "No alert rules fired on this run, so nothing is flagged as suspicious."
        tail = ""
    seen = []
    for row in entities:
        first = row["visits"][0] if row["visits"] else None
        if first:
            seen.append(f"{row['label_text']} ({row['type']}) first at {first['t_start'][11:]} in {first['frame_id']}")
            frames.append(first["frame_id"])
    seen_text = f" Seen: {'; '.join(_collapse(seen))}." if seen else ""
    return Answer(
        question=text,
        answer=f"{lead}{seen_text}{tail}",
        frame_ids=list(dict.fromkeys(frames)),
        tool_trace=trace,
    )


_FRAME_ID = re.compile(r"[A-Za-z0-9_]+-\d{4}")
_CLOCK = re.compile(r"\b\d{2}:\d{2}:\d{2}\b")


def _open_answer(indexer: Indexer, run_id: str, text: str, client: OpenRouterClient) -> Answer | None:
    """Free-form answer from a read-only run snapshot. None means fall back to the offline composer."""
    context = tools.run_context(indexer, run_id)
    blob = json.dumps(context, ensure_ascii=False)
    known = {frame["frame_id"] for frame in context["frames"]}
    for alert in context["alerts"]:
        known.update(alert["evidence_frame_ids"])
    for row in context["entities"]:
        known.update(visit["frame_id"] for visit in row["visits"])
    schema = {
        "type": "object",
        "properties": {"answer": {"type": "string"}, "frame_ids": {"type": "array", "items": {"type": "string"}}},
        "required": ["answer", "frame_ids"],
        "additionalProperties": False,
    }
    prompt = (
        f"{SYSTEM_PROMPT}\nCONTEXT (JSON, the only facts you may use):\n{blob}\n"
        f"Question: {text}\nAnswer in one to four plain sentences. Put every frame id you relied on in frame_ids. "
        "If CONTEXT does not support an answer, say that nothing matched."
    )

    def grounded(payload: dict) -> None:
        answer = str(payload.get("answer", "")).strip()
        ids = payload.get("frame_ids")
        if not answer or not isinstance(ids, list):
            raise ValueError("empty answer")
        if any(item not in known for item in ids):
            raise ValueError("cited an unknown frame")
        if any(token not in known for token in _FRAME_ID.findall(answer)):
            raise ValueError("mentioned an unknown frame")
        if any(stamp not in blob for stamp in _CLOCK.findall(answer)):
            raise ValueError("mentioned a time that is not in the run")

    try:
        payload = client.complete_json(prompt, schema, None, validator=grounded)
    except (RuntimeError, ValueError):
        return None
    return Answer(
        question=text,
        answer=str(payload["answer"]).strip(),
        frame_ids=list(dict.fromkeys(payload["frame_ids"])),
        tool_trace=["run_context", "llm"],
    )


def _search(indexer: Indexer, run_id: str, text: str) -> Answer:
    needle = _subject(text)
    trace = ["search_frames"]
    if not needle:
        return Answer(question=text, answer=NOTHING, tool_trace=trace)
    found = tools.search_frames(indexer, run_id, query=needle, semantic=False)
    if not found:
        return Answer(question=text, answer=NOTHING, tool_trace=trace)
    shown = found[:6]
    cites = "; ".join(f"{row['frame_id']} at {row['ts'][11:]}: {row['caption']}" for row in shown)
    more = f" ({len(found)} matching frames in total.)" if len(found) > len(shown) else ""
    return Answer(
        question=text,
        answer=f"Found {len(found)} matching frame{'s' if len(found) != 1 else ''}. {cites}.{more}",
        frame_ids=[row["frame_id"] for row in shown],
        tool_trace=trace,
    )


def _subject(text: str) -> str:
    words = [word for word in query_tokens(text) if word not in _FILLER]
    return " ".join(words)


_CITE = re.compile(r"[A-Za-z0-9_]+-\d{4}|\d[\d:.]*")


def _rephrase(client: OpenRouterClient, question: str, draft: str) -> str:
    """Return a rewording of draft, or draft itself when the rewording is not strictly grounded."""
    schema = {
        "type": "object",
        "properties": {"answer": {"type": "string"}},
        "required": ["answer"],
        "additionalProperties": False,
    }
    prompt = f"{SYSTEM_PROMPT}\nQuestion: {question}\nGrounded draft: {draft}\nRewrite the draft more clearly."

    def grounded(payload: dict) -> None:
        if not _is_grounded(draft, str(payload.get("answer", ""))):
            raise ValueError("rephrase added or dropped facts")

    try:
        payload = client.complete_json(prompt, schema, None, validator=grounded)
    except (RuntimeError, ValueError):
        return draft
    return str(payload["answer"])


def _is_grounded(draft: str, candidate: str) -> bool:
    if not candidate.strip():
        return False
    return set(_CITE.findall(candidate)) == set(_CITE.findall(draft))
