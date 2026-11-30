"""Redraw the previous saved result as a pie without a model or analytical query.

Runs after durable admission, like greetings and saved cash replies. The saved
result is read only from the same owner's chat, for the same dataset and grant
version the job was admitted under, so a revoked or changed grant never
reaches an older answer through this path. Delivery checks ownership again.
"""

from typing import Any

from nl2sql.pie_chart import (
    display_only_pie,
    measure_labels,
    pie_presentation,
    requests_pie,
)
from workspace.database import one

# How far back a "this data" referent may reach; mirrors the model context window.
_LOOKBACK_MESSAGES = 16


def _previous_result(conn, job: dict, sequence: int) -> dict[str, Any] | None:
    found = one(
        conn,
        """
        SELECT v.response
        FROM app.analysis_requests current_request
        JOIN app.analysis_requests r ON r.user_id=current_request.user_id AND r.chat_id=current_request.chat_id
        JOIN app.messages m ON m.user_id=r.user_id AND m.chat_id=r.chat_id AND m.id=r.input_message_id
        JOIN LATERAL (
            SELECT response FROM app.visual_results
            WHERE user_id=r.user_id AND chat_id=r.chat_id AND request_id=r.id
            ORDER BY revision DESC LIMIT 1
        ) v ON true
        WHERE current_request.user_id=%s AND current_request.id=%s
          AND r.id<>current_request.id AND r.state='complete'
          AND r.dataset_key=%s AND r.grant_version=%s
          AND m.sequence<%s AND m.sequence>=%s
          AND v.response->>'status'='success'
          AND jsonb_typeof(v.response->'tables')='array'
          AND jsonb_array_length(v.response->'tables')=1
          AND (v.response->'bank_cash_reply') IS DISTINCT FROM 'true'::jsonb
        ORDER BY m.sequence DESC
        LIMIT 1
        """,
        (
            job["user_id"],
            job["request_id"],
            job["dataset_key"],
            job["grant_version"],
            sequence,
            sequence - _LOOKBACK_MESSAGES,
        ),
    )
    return found["response"] if found else None


def chart_followup_response(
    conn, job: dict, sequence: int, question: str
) -> dict | None:
    """A complete reply for a display-only pie follow-up, else None for normal analysis."""
    if not job.get("request_id") or sequence <= 1 or not requests_pie(question):
        return None
    previous = _previous_result(conn, job, sequence)
    table = previous["tables"][0] if previous else None
    if not isinstance(table, dict):
        table, previous = None, {}
    is_display_only, named = display_only_pie(
        question, measure_labels(table) if table else ()
    )
    if not is_display_only:
        return None
    presentation, note = pie_presentation(
        table, previous.get("result_metadata"), intent="explicit", named_measure=named
    )
    response = {
        "status": "success",
        # Kept internally so later follow-ups still have the analytical context;
        # employee delivery strips it like every other saved answer.
        "sql": previous.get("sql", ""),
        "model": "",
        "message": note,
        "tables": [table] if table else [],
        "visualizations": [],
        "kpis": [],
        "error": None,
        "presentation": presentation,
    }
    if isinstance(previous.get("result_metadata"), dict):
        response["result_metadata"] = previous["result_metadata"]
    return response
