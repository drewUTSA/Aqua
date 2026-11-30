import test from "node:test";
import assert from "node:assert/strict";
import { buildPlotlyFigure } from "../src/services/plotlyFigure.js";
import { validatePresentation, MAX_PIE_SLICES } from "../src/services/presentationContract.js";
import { finishVisualView, emptyVisualView } from "../src/services/visualResults.js";

const KEY = "a".repeat(64);

function pie(rows, order = rows.map((_, index) => index)) {
  const table = {
    id: "result", title: "Category totals",
    columns: [{ key: "category", label: "Category", type: "string" }, { key: "total_amount", label: "Total amount", type: "currency", currency: "CZK", fractionDigits: 2 }],
    rows
  };
  const descriptor = {
    id: "result-chart", type: "pie", title: "Total amount by Category", tableId: "result",
    x: { keys: ["category"], kind: "category", timezone: null, calendar_parts: [] },
    series: [{ key: "total_amount", label: "Total amount", unit: "CZK" }],
    row_indices: order, missing: "gap", reduction: "none", input_rows: rows.length, output_points: rows.length,
    downsampled: false, compatibility_key: KEY, approximate: false
  };
  const presentation = { version: 1, intent: "explicit", default_view: "chart", reason: "requested_visual", charts: [descriptor] };
  return { table, descriptor, presentation, response: { status: "success", tables: [table] } };
}

test("a single category renders as one whole slice with exact hover values", () => {
  const { descriptor, table, presentation, response } = pie([{ category: "C", total_amount: 12000 }]);
  assert.equal(validatePresentation(presentation, response), presentation);
  const figure = buildPlotlyFigure(descriptor, table);
  assert.equal(figure.data[0].type, "pie");
  assert.deepEqual(figure.data[0].values, [12000]);
  assert.deepEqual(figure.data[0].labels, ["C"]);
  assert.deepEqual(figure.data[0].customdata[0], ["C", "12000", "CZK"]);
  assert.equal(figure.data[0].sort, false);
});

test("slices follow the server order, largest first, without changing table rows", () => {
  const rows = [{ category: "A", total_amount: 10 }, { category: "B", total_amount: 70 }, { category: "C", total_amount: 20 }];
  const { descriptor, table, presentation, response } = pie(rows, [1, 2, 0]);
  validatePresentation(presentation, response);
  assert.deepEqual(buildPlotlyFigure(descriptor, table).data[0].labels, ["B", "C", "A"]);
  assert.deepEqual(table.rows.map((row) => row.category), ["A", "B", "C"]);
});

test("negative, missing, zero-total, duplicate and oversized pies are rejected", () => {
  const cases = [
    [{ category: "A", total_amount: -1 }, { category: "B", total_amount: 3 }],
    [{ category: "A", total_amount: null }, { category: "B", total_amount: 3 }],
    [{ category: "A", total_amount: 0 }, { category: "B", total_amount: 0 }],
    [{ category: "A", total_amount: 1 }, { category: "A", total_amount: 3 }],
    Array.from({ length: MAX_PIE_SLICES + 1 }, (_, index) => ({ category: `C${index}`, total_amount: index + 1 }))
  ];
  for (const rows of cases) {
    const { presentation, response } = pie(rows);
    assert.throws(() => validatePresentation(presentation, response), /presentation_invalid/);
  }
});

test("a pie descriptor with two series or a date axis is invalid", () => {
  const { presentation, response, descriptor } = pie([{ category: "A", total_amount: 1 }, { category: "B", total_amount: 2 }]);
  const twoSeries = structuredClone(presentation);
  twoSeries.charts[0].series.push({ key: "category", label: "Category", unit: null });
  assert.throws(() => validatePresentation(twoSeries, response), /presentation_invalid/);
  assert.equal(buildPlotlyFigure({ ...descriptor, x: { ...descriptor.x, kind: "date" } }, response.tables[0]), null);
});

test("a completed pie reply does not also open the side pane", () => {
  const view = { ...emptyVisualView(), pending: { seen: [], intent: "explicit", dismissed: false } };
  const message = { id: "m1", response: { status: "success" } };
  const next = finishVisualView(view, message, { intent: "explicit", descriptor: { type: "pie" } });
  assert.equal(next.open, false);
  assert.equal(next.pending, null);
});

test("pie requests are inline and never open or retarget the side pane", async () => {
  const { inlineVisualRequest } = await import("../src/services/visualResults.js");
  for (const question of ["yes now make me a pi chart of this data.", "Pie chart please", "make it a pie", "show revenue as a pie chart"])
    assert.equal(inlineVisualRequest(question), true, question);
  for (const question of ["make a bar chart", "not as a pie, a bar chart", "how many pie orders", "what is pi"])
    assert.equal(inlineVisualRequest(question), false, question);
  const view = { ...emptyVisualView(), selected: "old", open: false, pending: { seen: [], intent: "explicit", inline: true, dismissed: false } };
  const declined = finishVisualView(view, { id: "m2", response: { status: "success" } }, { intent: "explicit", descriptor: null });
  assert.equal(declined.open, false);
  assert.equal(declined.selected, "old");
  assert.equal(declined.pending, null);
});
