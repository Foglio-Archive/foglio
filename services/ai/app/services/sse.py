"""text/event-stream framing: one JSON object per data line, blank line between events."""

import json

HEARTBEAT = ": ping\n\n"  # comment line, ignored by SSE parsers


def event(name: str, data: dict) -> str:
    # json.dumps escapes newlines, so a payload is always a single data line (UTF-8 kept).
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False, separators=(',', ':'))}\n\n"


def chunks(text: str, size: int = 40) -> list[str]:
    """Split verified text into delta pieces at spaces/newlines where possible."""
    out, rest = [], text
    while len(rest) > size:
        cut = max(rest.rfind(" ", 0, size), rest.rfind("\n", 0, size))
        cut = cut + 1 if cut > 0 else size
        out.append(rest[:cut])
        rest = rest[cut:]
    return [*out, rest] if rest else out
