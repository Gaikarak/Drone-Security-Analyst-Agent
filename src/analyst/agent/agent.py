"""Offline composer. Every answer is built from tool JSON and cites frame ids or timestamps.

An optional OpenRouter pass may rephrase the grounded draft; it is discarded if it adds a number or
frame id that the draft did not contain, or drops a citation.
"""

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


def ask(indexer: Indexer, run_id: str, question: str, client: OpenRouterClient | None = None) -> Answer:
    answer = _compose(indexer, run_id, question.strip())
    if client is not None and answer.frame_ids and answer.answer != NOTHING:
        answer.answer = _rephrase(client, question, answer.answer)
    return answer


def _compose(indexer: Indexer, run_id: str, text: str) -> Answer:
    low = text.lower()
    if "how many" in low and "alert" in low:
        return _alerts(indexer, run_id, text, count_only=True)
    if "alert" in low or "guard" in low or "should we" in low or "what should" in low:
        return _alerts(indexer, run_id, text)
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
        answer=f"Objects seen: {totals}. {'; '.join(parts)}.",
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
