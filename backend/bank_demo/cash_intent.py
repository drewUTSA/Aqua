"""Recognize a bounded comparison request without reading its private figures."""

import re

_METRIC = (
    r"(?:cash )?(?:surplus|shortfall|difference|gap|headroom|cushion|"
    r"coverage(?: ratio)?|margin|balance|breathing room|room|spare cash|"
    r"amount left|remaining cash|cash remaining)"
)
_REFERENCE = r"(?:that|this|those|these|it|them|those figures|these figures)"
_PAYMENTS = r"(?:(?:the|our|those|these|projected|expected) )?(?:outflows|payments)"
_PATTERNS = tuple(
    re.compile(pattern)
    for pattern in (
        rf"(?:what is|what's|whats|how much is) (?:the |our )?{_METRIC}",
        rf"(?:tell me|show me|calculate|work out|compare) (?:the |our )?{_METRIC}",
        rf"(?:what|how much)(?: cash| money)? (?:does|will|would) {_REFERENCE} leave(?: us)?(?: with)?",
        rf"(?:what|how much)(?: cash| money)? (?:do|will|would) we have left(?: over)?(?: after {_PAYMENTS})?",
        rf"(?:what|how much)(?: cash| money)? (?:is|will be|would be) left(?: over)?(?: after {_PAYMENTS})?",
        rf"how much (?:{_METRIC}|cash|money) (?:do|will|would) we have(?: left(?: over)?)?",
        rf"where (?:does|will|would) {_REFERENCE} (?:leave|put) us",
        r"where (?:do|will|would) we (?:stand|finish|end up)",
        r"(?:are we|will we be|would we be) (?:in (?:the )?(?:red|black)(?: or (?:the )?(?:red|black))?|short|covered|fully covered|funded)",
        r"(?:how far|by how much) (?:are we|will we be|would we be) (?:short|ahead|behind)",
        r"(?:how far|by how much) (?:short|ahead|behind) (?:are we|will we be|would we be)",
        rf"(?:do we|will we|would we) have (?:enough(?: cash| money)?(?: to (?:cover|meet) (?:{_PAYMENTS}|them))?|(?:any |some )?(?:cash|money|headroom|breathing room|room|surplus|cushion)(?: left(?: over)?)?)",
        rf"(?:can|will|would) (?:we|{_REFERENCE}|our (?:cash|available cash)) (?:cover|meet) (?:{_PAYMENTS}|them)",
        rf"(?:is|will|would) {_REFERENCE} (?:be )?enough(?: to (?:cover|meet) (?:{_PAYMENTS}|them))?",
        rf"(?:is there|will there be|would there be) (?:any |a |enough )?(?:{_METRIC}|cash|money)(?: left(?: over)?)?",
        rf"(?:what does|what would) {_REFERENCE} mean for (?:our |the )?cash position",
    )
)


def comparison_request(value: str) -> bool:
    """Only whole, number-free requests can describe the two checked operands.

    A full match is deliberate: an extra condition, new obligation, action or
    source lookup cannot disappear from the request. Unknown wording remains
    local and asks the employee which calculation they intend.
    """
    if not isinstance(value, str) or not 2 <= len(value) <= 192:
        return False
    text = " ".join(value.lower().replace("’", "'").split())
    if not re.fullmatch(r"[a-z '?!.,]+", text):
        return False
    text = text.rstrip("?!.")
    text = re.sub(r"^please[, ]+", "", text)
    text = re.sub(r",? please$", "", text)
    return any(pattern.fullmatch(text) for pattern in _PATTERNS)
