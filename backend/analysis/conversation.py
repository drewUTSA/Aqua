"""Small local conversation replies, after normal durable analysis admission.

Whole messages only: a greeting followed by a task must use the normal planner.
No context, dataset, account data or external provider is consulted here.
"""

import re


def greeting_response(question: str) -> dict | None:
    if not isinstance(question, str) or len(question) > 80:
        return None
    greeting = re.fullmatch(
        r"\s*(?:hi|hello|hey|good morning|good afternoon|good evening)"
        r"(?:[ ,]+aqua)?[.!?]*\s*",
        question,
        flags=re.IGNORECASE,
    )
    if greeting is None:
        return None
    return {
        "status": "success",
        "sql": "",
        "model": "",
        "message": (
            "Hi! What would you like to work on?\n\n"
            "I can help you explore your connected data, compare results, "
            "or work through a calculation."
        ),
        "tables": [],
        "visualizations": [],
        "kpis": [],
        "error": None,
    }
