"""What does the user mean by a message to the Orchestrator? One prompt box takes four kinds of message: a new request (software to build), feedback on a phase, a change request to the
project, or an error to debug. A small model decides (`messages`/`parse`); when it cannot (no model, no answer, an unclear answer) simple rules do (`by_rules`). The user can always say it
themselves by starting the message with /request, /feedback, /change or /debug."""
from __future__ import annotations

import json
import re

INTENTS = ("request", "feedback", "change", "debug")
SLASH = re.compile(r"^\s*/(request|feedback|change|debug)\b[:\s]*", re.I)
ERROR_WORDS = re.compile(
    r"(\bTraceback \(most recent call last\)|\bat .+\(.+:\d+:\d+\)|\b(Type|Reference|Syntax|Module|Import|Key|Value|Name|Attribute|Runtime)Error\b|\bError:|\bException\b|MODULE_NOT_FOUND|ENOENT|EADDRINUSE|ECONNREFUSED|"
    r"\bcannot find\b|\bcan't find\b|\bnot found\b|\bnot working\b|\bdoesn'?t work\b|\bdoes not work\b|\bfailed\b|\bfails\b|\bcrash(es|ed)?\b|\bundefined\b|\b404\b|\b500\b|\bstack ?trace\b|\bexit code\b|\bsegfault\b)", re.I)


def slash(text: str) -> tuple[str | None, str]:
    """(intent, the message without the command) when the message starts with /request, /feedback, /change or /debug; else (None, the message)."""
    m = SLASH.match(text)
    return (m.group(1).lower(), text[m.end():].strip()) if m else (None, text.strip())


def looks_like_error(text: str) -> bool:
    t = text.strip()
    if text.lstrip().lower().startswith("launch failed"):
        return True
    return len(t) >= 12 and bool(ERROR_WORDS.search(t))


def by_rules(text: str, has_request: bool, statuses: dict[int, str]) -> str:
    """The simple answer: no request yet means it is the request; an error text is for the debugger; a phase waiting for review or stopped means feedback for it; a finished project means a change."""
    if not has_request:
        return "request"
    if looks_like_error(text):
        return "debug"
    if any(s in ("review", "failed", "running") for s in statuses.values()):
        return "feedback"
    if statuses and all(s == "approved" for s in statuses.values()):
        return "change"
    return "feedback"


SYSTEM = """You sort one message that a user typed into a software-development assistant. Answer with JSON only: {"intent": "request" | "feedback" | "change" | "debug"}.
- request: describes new software to build (what it should do). Only when the project has no request yet, or the message is clearly about a different product.
- feedback: an opinion or correction about a phase's document or result that is waiting for review ("make the requirements shorter", "add a glossary", "this design misses login").
- change: a change or new feature for the project as it is now ("also support subtraction", "when / is opened show index.html", "use PostgreSQL instead").
- debug: an error message, stack trace, log output, or a report that something does not work and has to be investigated and fixed.
Answer with the single best intent."""


def messages(text: str, has_request: bool, statuses: dict[int, str], names: dict[int, str]) -> list[dict]:
    state = "no request yet" if not has_request else "; ".join(f"{n}. {names.get(n, n)}: {s}" for n, s in sorted(statuses.items()))
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": f"Project state: {state}\n\nMessage:\n{text.strip()[:1500]}"}]


def parse(reply: str) -> str | None:
    """The intent in a model's answer, or None when there is none to trust."""
    t = reply.strip()
    a, b = t.find("{"), t.rfind("}")
    if a >= 0 < b:
        try:
            v = json.loads(t[a:b + 1]).get("intent")
            if isinstance(v, str) and v.strip().lower() in INTENTS:
                return v.strip().lower()
        except (ValueError, AttributeError):
            pass
    words = [w for w in re.findall(r"[a-z]+", t.lower()) if w in INTENTS]
    return words[0] if len(set(words)) == 1 else None


def pick_model(models: list[dict], chosen: str = "") -> str | None:
    """The model that sorts messages: the one the user set, else the smallest installed model that is not an embedding model (a basic model is enough)."""
    names = {m["name"] for m in models}
    if chosen and chosen in names:
        return chosen
    usable = [m for m in models if "embed" not in m["name"].lower() and not m.get("embedding")]
    return min(usable, key=lambda m: m.get("size") or 1 << 60)["name"] if usable else None
