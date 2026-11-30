"""Completely consume a bounded numeric population before grouped ranking."""

from dataclasses import dataclass
from decimal import Decimal
import re


@dataclass(frozen=True)
class RowFilter:
    field: str
    operator: str
    value: str


_NUMBER = r"[+-]?(?:[0-9]{1,12}(?:\.[0-9]{1,8})?|\.[0-9]{1,8})"
_OPERATORS = {
    "greater than or equal to": ">=",
    "less than or equal to": "<=",
    "at least": ">=",
    "at most": "<=",
    "greater than": ">",
    "less than": "<",
    "equal to": "=",
    "equals": "=",
    "exceeds": ">",
    "above": ">",
    "below": "<",
    "over": ">",
    "under": "<",
    ">=": ">=",
    "<=": "<=",
    ">": ">",
    "<": "<",
    "=": "=",
}
_OP = "|".join(re.escape(word) for word in _OPERATORS)
_TERM = re.compile(
    r"(?P<field>[a-z][a-z0-9 _-]*?) (?:is )?"
    rf"(?:between (?P<low>{_NUMBER}) and (?P<high>{_NUMBER})"
    rf"|(?P<operator>{_OP}) (?P<value>{_NUMBER}))(?=$| and )"
)
_PREFIX = re.compile(
    r"(?:from|using|in) (?:the )?(?P<source>[a-z][a-z0-9 _-]*?) "
    r"where (?P<filters>.+?), (?P<ranking>.+)"
)
_FIELD_CONTROL = re.compile(
    r"\b(?:and|or|unless|where|between|above|below|over|under|equals|exceeds|"
    r"greater|less|at least|at most|equal to|after|before|except|not|if|then)\b"
)


def filtered_question(question: str) -> tuple[str, tuple[RowFilter, ...]] | None:
    """No recognized prefix means ordinary parsing; partial filters never pass."""
    if len(question) > 640 or not question.isascii():
        return None
    text = " ".join(question.lower().split())
    prefix = _PREFIX.fullmatch(text)
    if not prefix:
        return question, ()
    remaining = prefix["filters"]
    filters = []
    for _ in range(3):
        match = _TERM.match(remaining)
        if not match:
            return None
        field = match["field"].removeprefix("the ")
        if _FIELD_CONTROL.search(field):
            return None
        if match["low"] is not None:
            low, high = Decimal(match["low"]), Decimal(match["high"])
            if low > high:
                return None
            filters.extend(
                (
                    RowFilter(field, ">=", format(low, "f")),
                    RowFilter(field, "<=", format(high, "f")),
                )
            )
        else:
            filters.append(
                RowFilter(
                    field,
                    _OPERATORS[match["operator"]],
                    format(Decimal(match["value"]), "f"),
                )
            )
        remaining = remaining[match.end() :]
        if not remaining:
            return f"From {prefix['source']}, {prefix['ranking']}", tuple(filters)
        if not remaining.startswith(" and "):
            return None
        remaining = remaining[5:]
    return None
