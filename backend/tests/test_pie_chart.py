"""Pie follow-ups reuse a saved table honestly or explain why they cannot."""

import pytest

from nl2sql.pie_chart import (
    MAX_PIE_SLICES,
    display_only_pie,
    measure_labels,
    pie_presentation,
    requests_pie,
)

CATEGORY = {"key": "category", "label": "Category", "type": "string"}
AMOUNT = {
    "key": "total_amount",
    "label": "Total amount",
    "type": "currency",
    "currency": "CZK",
    "fractionDigits": 2,
}
SHARE = {"key": "percentage", "label": "Percentage", "type": "number"}
COUNT = {"key": "transactions", "label": "Transactions", "type": "number"}


def table(rows, columns=(CATEGORY, AMOUNT, SHARE)):
    return {"id": "result", "title": "t", "columns": list(columns), "rows": rows}


def chart(presentation):
    assert presentation["default_view"] == "chart", presentation
    return presentation["charts"][0]


@pytest.mark.parametrize(
    "question",
    [
        "yes now make me a pi chart of this data.",
        "yes, now make a pie chart of this data",
        "Pie chart please",
        "can you show this as a pie chart?",
        "Make it a pie",
        "ok turn the results into a pie chart",
        "show me a pie graph of these results instead",
    ],
)
def test_display_only_followups(question):
    assert display_only_pie(question)[0] is True


@pytest.mark.parametrize(
    "question",
    [
        "pie chart of revenue by region for 2025",
        "make a pie chart of this data but only for March",
        "what is pi",
        "pi to five digits",
        "show this as a bar chart",
        "explain why the pie chart is empty and filter to card payments",
    ],
)
def test_new_analysis_or_not_pie(question):
    assert display_only_pie(question)[0] is False


def test_pi_alone_is_not_a_chart():
    assert not requests_pie("what is pi times two")
    assert requests_pie("a pi chart")


def test_named_measure_is_chosen():
    saved = table(
        [{"category": "A", "total_amount": 5, "transactions": 2}],
        (CATEGORY, AMOUNT, COUNT),
    )
    ok, named = display_only_pie("pie chart of transactions", measure_labels(saved))
    assert ok and named == "Transactions"
    presentation, _ = pie_presentation(
        saved, {}, intent="explicit", named_measure=named
    )
    assert chart(presentation)["series"][0]["key"] == "transactions"


def test_single_category_is_one_whole_slice():
    presentation, note = pie_presentation(
        table([{"category": "C", "total_amount": 12000.0, "percentage": 100}]),
        {},
        intent="explicit",
    )
    descriptor = chart(presentation)
    assert descriptor["type"] == "pie"
    assert descriptor["series"] == [
        {"key": "total_amount", "label": "Total amount", "unit": "CZK"}
    ]
    assert descriptor["x"]["keys"] == ["category"]
    assert descriptor["row_indices"] == [0]
    assert "100%" in note and "C" in note


def test_multiple_categories_sorted_largest_first_without_changing_rows():
    rows = [
        {"category": "A", "total_amount": 10, "percentage": 10},
        {"category": "B", "total_amount": 70, "percentage": 70},
        {"category": "C", "total_amount": 20, "percentage": 20},
    ]
    saved = table(rows)
    descriptor = chart(pie_presentation(saved, {}, intent="explicit")[0])
    assert descriptor["row_indices"] == [1, 2, 0]
    assert descriptor["input_rows"] == descriptor["output_points"] == 3
    assert saved["rows"] == rows


def test_ambiguous_measures_ask_a_focused_question():
    saved = table(
        [{"category": "A", "total_amount": 5, "transactions": 2}],
        (CATEGORY, AMOUNT, COUNT),
    )
    presentation, note = pie_presentation(saved, {}, intent="explicit")
    assert presentation["charts"] == []
    assert "Which measure" in note and "Total amount" in note and "Transactions" in note


@pytest.mark.parametrize(
    ("rows", "metadata", "phrase"),
    [
        (
            [
                {"category": "A", "total_amount": 5, "percentage": 1},
                {"category": "A", "total_amount": 6, "percentage": 1},
            ],
            {},
            "repeated",
        ),
        (
            [
                {"category": "A", "total_amount": 0, "percentage": 0},
                {"category": "B", "total_amount": 0, "percentage": 0},
            ],
            {},
            "zero",
        ),
        (
            [
                {"category": "A", "total_amount": -5, "percentage": 1},
                {"category": "B", "total_amount": 6, "percentage": 1},
            ],
            {},
            "negative",
        ),
        (
            [
                {"category": "A", "total_amount": None, "percentage": 1},
                {"category": "B", "total_amount": 6, "percentage": 1},
            ],
            {},
            "no value",
        ),
        (
            [{"category": "A", "total_amount": 5, "percentage": 1}],
            {"truncated": True},
            "row limit",
        ),
        (
            [{"category": "A", "total_amount": 5, "percentage": 1}],
            {"exact_values": [{"row": 0}]},
            "precise",
        ),
        ([], {}, "no rows"),
    ],
)
def test_unsuitable_data_keeps_the_table(rows, metadata, phrase):
    presentation, note = pie_presentation(table(rows), metadata, intent="explicit")
    assert presentation["default_view"] == "table" and presentation["charts"] == []
    assert phrase in note


def test_too_many_slices_offers_an_alternative():
    rows = [
        {"category": f"C{i}", "total_amount": i + 1, "percentage": 1}
        for i in range(MAX_PIE_SLICES + 1)
    ]
    presentation, note = pie_presentation(table(rows), {}, intent="explicit")
    assert presentation["charts"] == [] and "bar chart" in note


@pytest.mark.parametrize(
    "value", [None, {"id": "other"}, {"id": "result", "rows": "x"}]
)
def test_invalid_saved_tables_fail_safely(value):
    presentation, _ = pie_presentation(value, {}, intent="explicit")
    assert presentation["charts"] == []


def test_whitespace_only_labels_are_blank():
    rows = [
        {"category": " ", "total_amount": 1, "percentage": 1},
        {"category": "  ", "total_amount": 2, "percentage": 1},
    ]
    presentation, note = pie_presentation(table(rows), {}, intent="explicit")
    assert presentation["charts"] == [] and "blank" in note


def test_label_ending_in_punctuation_can_be_named():
    priced = {
        "key": "amount_usd",
        "label": "Total amount (USD)",
        "type": "currency",
        "currency": "USD",
    }
    saved = table(
        [{"category": "A", "amount_usd": 5, "transactions": 2}],
        (CATEGORY, priced, COUNT),
    )
    assert display_only_pie(
        "pie chart of total amount (USD)", measure_labels(saved)
    ) == (True, "Total amount (USD)")


@pytest.mark.parametrize(
    "question",
    [
        "spend by category, not as a pie",
        "which bakeries sell a pie crust",
        "how many pie orders",
    ],
)
def test_food_or_refused_pies_are_not_chart_requests(question):
    assert not requests_pie(question)
