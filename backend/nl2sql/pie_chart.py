"""Pie charts drawn from an already authorized result table.

A pie claims that its slices are the whole of something, so it is offered only
when the saved rows can honestly be that whole: one measure, distinct category
labels, every value present and non-negative, a positive total and no
truncation. Anything else keeps the table and explains why, instead of
inventing, dropping or rounding slices to make a pie fit.

Recognising a display-only follow-up ("yes now make me a pi chart of this
data") is deliberately a closed grammar. Any extra words that could change the
population or the metric send the question to the normal analysis instead.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from typing import Any

MAX_PIE_SLICES = 12
_MEASURE_TYPES = frozenset({"number", "currency", "percentage"})

# "pie" alone can be food, so a bare pie must read as a display ("as a pie",
# "make it a pie") at the end of a clause.
_PIE = re.compile(
    r"\b(?:pie|pi)[\s-]*(?:charts?|graphs?|plots?|diagrams?)\b"
    r"|\b(?:a|an)\s+pie\b(?=\s*(?:$|[.!?,;]|(?:of|for|from|with|instead|please|now|too)\b))",
    re.I,
)
_NOT_PIE = re.compile(
    r"\b(?:not|no|without|don't|do not|never|instead of)\b(?:\s+\w+){0,3}\s+(?:pie|pi)\b",
    re.I,
)

# Leading acknowledgements and courtesies a follow-up may open with.
_LEAD = (
    r"(?:(?:yes|yeah|yep|ok|okay|sure|great|perfect|cool|nice|thanks|thank you|"
    r"now|and|also|then|so|please|kindly|"
    r"(?:can|could|would|will) you|(?:can|could|may) i (?:get|have|see)|"
    r"i(?:'d| would) like|i want|let me see|let's see|lets see)\s+)*"
)
_VERB = (
    r"(?:(?:make|show|draw|create|give|plot|render|display|turn|convert|put|"
    r"generate|build|do|visuali[sz]e|chart|graph)\s+)?"
)
_REFERENT = (
    r"(?:(?:it|this|that|these|those|them|the same|the above|"
    r"(?:this|that|these|those|the|the same|the above|the previous|the last|my|our)\s+"
    r"(?:data|result|results|table|numbers|figures|breakdown|answer|values|query))\s+)?"
)
_KIND = r"(?:(?:as|into|in)\s+)?(?:(?:a|an|the)\s+)?(?:pie|pi)(?:[\s-]*(?:chart|graph|plot|diagram))?\s*"
_TAIL = (
    r"(?:(?:of|for|from|with|using|showing|on)\s+"
    r"(?:it|this|that|these|those|them|"
    r"(?:this|that|these|those|the|the same|the above|the previous|the last|my|our)\s+"
    r"(?:data|result|results|table|numbers|figures|breakdown|answer|values|query))\s*)?"
)
_TRAIL = r"(?:(?:instead|too|please|now|thanks|thank you)\s*)*"
_DISPLAY_ONLY = re.compile(
    rf"{_LEAD}{_VERB}(?:(?:me|us)\s+)?{_REFERENT}{_KIND}{_TAIL}{_TRAIL}", re.I
)


def requests_pie(question: str) -> bool:
    """True when the question names a pie (including the "pi chart" spelling)."""
    if not isinstance(question, str):
        return False
    # "pi" alone is a number, so it only counts when a chart word follows it.
    return bool(_PIE.search(question)) and not _NOT_PIE.search(question)


def _normalized(question: str) -> str:
    text = re.sub(r"[.!?,;:]+", " ", question.strip().lower())
    return re.sub(r"\s+", " ", text.replace("’", "'")).strip()


def display_only_pie(
    question: str, measure_labels: tuple[str, ...] = ()
) -> tuple[bool, str | None]:
    """Whether the question only asks to redraw the previous result as a pie.

    A measure the user names ("pie chart of total amount") is returned so the
    caller can choose it; any other extra words make this a new analysis.
    """
    if (
        not isinstance(question, str)
        or len(question) > 200
        or not requests_pie(question)
    ):
        return False, None
    text = _normalized(question)
    named = None
    for label in sorted(measure_labels, key=len, reverse=True):
        candidate = _normalized(label)
        # Lookarounds, not \b: a label can end in punctuation, as in "Amount (USD)".
        if candidate and re.search(rf"(?<!\w){re.escape(candidate)}(?!\w)", text):
            named = label
            text = re.sub(
                rf"(?<!\w)(?:the\s+)?{re.escape(candidate)}(?!\w)",
                "the data",
                text,
                count=1,
            )
            break
    return bool(_DISPLAY_ONLY.fullmatch(text + " ")), named


def _value(cell: Any) -> Decimal | None:
    if isinstance(cell, bool) or cell is None:
        return None
    if isinstance(cell, (int, float, Decimal, str)):
        try:
            value = Decimal(str(cell))
        except InvalidOperation:
            return None
        return value if value.is_finite() else None
    return None


def _measure_keys(table: Mapping[str, Any]) -> list[dict]:
    return [
        column
        for column in table.get("columns", [])
        if column.get("type") in _MEASURE_TYPES
        and column.get("key") != "id"
        and not str(column.get("key", "")).endswith("_id")
    ]


_SHARE_NAME = re.compile(r"percent|pct|share|ratio|proportion", re.I)


def _is_share(column: Mapping[str, Any]) -> bool:
    """Shares are often typed as plain numbers, so the name is checked too."""
    if column.get("type") == "percentage":
        return True
    return bool(
        _SHARE_NAME.search(f"{column.get('key', '')} {column.get('label', '')}")
    )


def measure_labels(table: Mapping[str, Any]) -> tuple[str, ...]:
    return tuple(
        str(column.get("label") or column.get("key")) for column in _measure_keys(table)
    )


def _fallback(intent: str, reason: str) -> dict[str, Any]:
    return {
        "version": 1,
        "intent": intent,
        "default_view": "table",
        "reason": reason,
        "charts": [],
    }


def pie_presentation(
    table: Mapping[str, Any] | None,
    metadata: Mapping[str, Any] | None,
    *,
    intent: str,
    named_measure: str | None = None,
) -> tuple[dict[str, Any], str]:
    """Return a pie presentation, or a table fallback with a plain explanation."""
    if not isinstance(table, Mapping) or table.get("id") != "result":
        return _fallback(intent, "unsupported_shape"), (
            "There is no table in this chat that I can turn into a pie chart yet. "
            "Ask the data question first, then ask for a pie chart."
        )
    rows = table.get("rows") or []
    if not rows:
        return (
            _fallback(intent, "no_rows"),
            "That result has no rows, so there is nothing to put in a pie chart.",
        )
    metadata = metadata or {}
    if metadata.get("truncated"):
        return _fallback(intent, "point_limit"), (
            "That result was cut off at the row limit, so a pie chart would treat a partial list as the whole. "
            "Ask for fewer categories, such as the top 10, and I can chart that."
        )
    if metadata.get("exact_values"):
        return _fallback(intent, "precision_limit"), (
            "That result has values too precise to chart without rounding, so I kept the exact table."
        )
    measures = _measure_keys(table)
    if named_measure is not None:
        measures = [
            c for c in measures if str(c.get("label") or c.get("key")) == named_measure
        ]
    elif len(measures) > 1:
        # A percentage column is usually a derived share of the main measure.
        base = [c for c in measures if not _is_share(c)]
        measures = base if base else measures
    if not measures:
        return _fallback(intent, "unsupported_shape"), (
            "That result has no numeric measure to size the slices, so I kept it as a table."
        )
    if len(measures) > 1:
        names = " or ".join(
            f"**{c.get('label') or c.get('key')}**" for c in measures[:3]
        )
        return (
            _fallback(intent, "ambiguous_units"),
            f"Which measure should the pie chart show: {names}?",
        )
    measure = measures[0]
    labels = [
        column
        for column in table.get("columns", [])
        if column.get("type") == "string" and column is not measure
    ][:2]
    if not labels:
        return _fallback(intent, "invalid_axis"), (
            "That result has no category column to name the slices. A bar or line chart may fit better."
        )
    if len(rows) > MAX_PIE_SLICES:
        return _fallback(intent, "point_limit"), (
            f"That result has {len(rows)} categories, more than a readable pie can show ({MAX_PIE_SLICES}). "
            "A bar chart, or the top categories only, would read better."
        )
    measure_key, label_keys = measure["key"], [column["key"] for column in labels]
    values, names = [], []
    for row in rows:
        if not isinstance(row, Mapping):
            return (
                _fallback(intent, "invalid_axis"),
                "That result could not be read safely as a chart.",
            )
        names.append(tuple(row.get(key) for key in label_keys))
        values.append(_value(row.get(measure_key)))
    if any(value is None for value in values):
        return _fallback(intent, "unsupported_shape"), (
            "Some categories have no value, so a pie chart would misstate the shares. The table shows every row."
        )
    if any(value < 0 for value in values):
        return _fallback(intent, "unsupported_shape"), (
            "Some values are negative, and a pie chart cannot show negative shares. A bar chart would show them honestly."
        )
    if sum(values) <= 0:
        return (
            _fallback(intent, "unsupported_shape"),
            "Every value is zero, so there are no shares to chart.",
        )
    stripped = [
        tuple(name.strip() if isinstance(name, str) else "" for name in pair)
        for pair in names
    ]
    if any(not all(pair) for pair in stripped) or len(set(stripped)) != len(stripped):
        return _fallback(intent, "invalid_axis"), (
            "Some category names are blank or repeated, so the slices would be ambiguous. The table shows every row."
        )
    order = sorted(range(len(rows)), key=lambda index: values[index], reverse=True)
    unit = (
        (measure.get("currency") or table.get("currency"))
        if measure.get("type") == "currency"
        else None
    )
    series = [
        {
            "key": measure_key,
            "label": str(measure.get("label") or measure_key)[:80],
            "unit": unit,
        }
    ]
    descriptor_x = {
        "keys": label_keys,
        "kind": "category",
        "timezone": None,
        "calendar_parts": [],
    }
    signature = {
        "source": (
            (metadata.get("source") or {}).get("id")
            if isinstance(metadata.get("source"), Mapping)
            else None
        ),
        "type": "pie",
        "x": descriptor_x,
        "series": series,
        "slices": [[list(names[index]), str(values[index])] for index in order],
    }
    label_names = " and ".join(
        str(column.get("label") or column["key"]) for column in labels
    )
    chart = {
        "id": "result-chart",
        "type": "pie",
        "title": f"{series[0]['label']} by {label_names}"[:160],
        "tableId": "result",
        "x": descriptor_x,
        "series": series,
        "row_indices": order,
        "missing": "gap",
        "reduction": "none",
        "input_rows": len(rows),
        "output_points": len(rows),
        "downsampled": False,
        "compatibility_key": hashlib.sha256(
            json.dumps(signature, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
        "approximate": False,
    }
    presentation = {
        "version": 1,
        "intent": intent,
        "default_view": "chart",
        "reason": "requested_visual" if intent == "explicit" else "visual_followup",
        "charts": [chart],
    }
    if len(rows) == 1:
        note = (
            f"Here is **{series[0]['label']}** by {label_names}. This result has one category, "
            f"{' · '.join(names[0])}, so it fills the whole pie (100%)."
        )
    else:
        note = f"Here is **{series[0]['label']}** by {label_names} as a pie chart, {len(rows)} slices."
    return presentation, note
