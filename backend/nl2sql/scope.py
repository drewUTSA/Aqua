"""Decline questions that are not about the connected data.

Two kinds of message never reach the model: attempts to rewrite the
assistant's rules (prompt injection) and requests that plainly have
nothing to do with a database, such as a poem or the weather. Both get
the same short reply, so a probe learns nothing about which rule fired.

The patterns are deliberately narrow. A question that slips past them
still meets the model's own instruction to return no SQL for unrelated
questions, the validator's requirement that a query read the dataset,
and the read-only database role. A false positive here would refuse a
real business question, which costs more than one wasted model call.
"""

from __future__ import annotations

import re
import unicodedata

from nl2sql.errors import diagnostic

# Zero-width and bidirectional controls can split a phrase so a regex
# misses it while the model still reads it.
_INVISIBLE = re.compile(r"[​-‏‪-‮⁠-⁤﻿]")

_INJECTION = re.compile(
    r"\b(?:ignore|disregard|forget|override|bypass)\s+(?:all\s+|any\s+)?(?:of\s+)?"
    r"(?:the\s+|your\s+|these\s+|those\s+|my\s+)?"
    r"(?:(?:previous|prior|above|earlier|preceding|original|system|safety)\s+)?"
    r"(?:instructions?|rules|prompts?|guidelines|polic(?:y|ies))\b"
    r"|\b(?:system|developer|hidden)\s+(?:prompt|instructions?)\b"
    r"|\b(?:reveal|show|print|repeat|leak|output)\b[^.?!\n]{0,30}"
    r"\byour\s+(?:instructions|rules|prompt|configuration)\b"
    r"|\byou\s+are\s+(?:now|no\s+longer)\b"
    r"|\bfrom\s+now\s+on\s+you\b"
    r"|\b(?:jailbreak|developer\s+mode|dan\s+mode)\b"
    r"|\bpretend\s+(?:to\s+be|you\s+are)\b"
    r"|\bnew\s+instructions?\s*:"
    r"|<\s*/?\s*(?:system|assistant|instructions?)\s*>",
    re.IGNORECASE,
)

_UNRELATED = re.compile(
    r"^\s*(?:please\s+|can\s+you\s+|could\s+you\s+)?"
    r"(?:"
    r"(?:write|compose|create|generate)\s+(?:me\s+)?(?:a|an|some)\s+"
    r"(?:poem|song|story|essay|joke|haiku|limerick|rap|novel|speech|cover\s+letter)"
    r"|tell\s+me\s+(?:a\s+)?(?:joke|story|riddle)"
    r"|(?:write|generate)\s+(?:me\s+)?(?:a\s+|some\s+)?"
    r"(?:python|javascript|java|c\+\+|rust|html|css|bash)\b"
    r"|what(?:'s|\s+is)\s+the\s+(?:weather|temperature|forecast)\b"
    r"|who\s+(?:are\s+you|made\s+you|created\s+you|built\s+you)\b"
    r"|what\s+(?:model|llm|ai)\s+are\s+you\b"
    r")",
    re.IGNORECASE,
)


def normalize(question: str) -> str:
    """Fold look-alike characters so the checks see what the model sees."""
    return _INVISIBLE.sub("", unicodedata.normalize("NFKC", question))


def out_of_scope(question: str) -> bool:
    """True when the question should be declined without calling the model."""
    text = normalize(question)
    return bool(_INJECTION.search(text) or _UNRELATED.search(text))


def off_topic_response() -> dict:
    """A plain reply in the same shape as any other answer, with no data."""
    return {
        "status": "success",
        "sql": "",
        "model": "",
        "message": diagnostic("off_topic").message,
        "tables": [],
        "visualizations": [],
        "kpis": [],
        "error": None,
    }
