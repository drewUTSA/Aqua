import test from "node:test";
import assert from "node:assert/strict";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { readFile } from "node:fs/promises";
import { transform } from "esbuild";
import { resultControls, hasResultInsight, hasResultVisual } from "../src/components/data/resultControls.js";
import { createCsv, createTsv } from "../src/components/data/financialValues.js";
import { markExactCell } from "../src/services/precisionCells.js";
import { plotlyFixture } from "./plotly-fixture.mjs";

async function jsxModule(url) {
  const transformed = await transform(await readFile(url, "utf8"), { sourcefile: url.pathname, loader: "jsx", format: "esm" });
  const imports = new Map();
  for (const match of transformed.code.matchAll(/from\s+["']([^"']+)["']/g)) {
    const name = match[1]; imports.set(name, name === "react" ? import.meta.resolve(name) : name.endsWith(".jsx") ? await jsxModule(new URL(name, url)) : new URL(name, url).href);
  }
  const code = transformed.code.replace(/from\s+["']([^"']+)["']/g, (_, name) => `from ${JSON.stringify(imports.get(name))}`);
  return "data:text/javascript;base64," + Buffer.from(code).toString("base64");
}
const { default: AquaMessage } = await import(await jsxModule(new URL("../src/components/chat/AquaMessage.jsx", import.meta.url)));
const { default: FinancialTable } = await import(await jsxModule(new URL("../src/components/data/FinancialTable.jsx", import.meta.url)));
const scalar = (value, type = "number") => ({ id: "result", title: "Answer", columns: [{ key: "value", label: "Value", type }], rows: [{ value }] });
const renderTable = (table, preferences = {}) => renderToStaticMarkup(React.createElement(FinancialTable, { table, preferences }));
const renderMessage = (response) => renderToStaticMarkup(React.createElement(AquaMessage, { message: { id: "test", response }, onShowVisual() {}, onUnderstandResult() {} }));

test("greeting prose has no data chrome or generated SQL even if a legacy payload contains it", () => {
  const html = renderMessage({ status: "success", message: "Hi! What would you like to work on?", sql: "SELECT 'PRIVATE_QUERY'", tables: [], visualizations: [], kpis: [] });
  assert.match(html, /Hi! What would you like/);
  assert.match(html, /Copy response/);
  assert.doesNotMatch(html, /PRIVATE_QUERY|<table|<dl|Copy table|Download CSV|precision|Show visuals|Result details|Answered by/);
});

for (const [value, type, expected] of [["hello", "string", "hello"], [0, "number", "0"], [null, "number", "—"], [-42, "number", "-42"]]) {
  test(`single ${type} ${String(value)} is a labelled fact without collection tools`, () => {
    const html = renderTable(scalar(value, type));
    assert.match(html, /<dl/); assert.ok(html.includes(`>${expected}</dd>`));
    assert.doesNotMatch(html, /<table|Copy table|Download CSV|Show full precision|Sort by/);
  });
}

test("precision is offered only when display formatting actually rounds numeric source values", () => {
  assert.equal(resultControls(scalar(1.234), {}).precision, true);
  assert.equal(resultControls(scalar(1.234), { precision: "4" }).precision, false);
  assert.equal(resultControls(scalar(12), { precision: "0" }).precision, false);
  assert.equal(resultControls(scalar(-0.0001), { precision: "2" }).precision, true);
  assert.equal(resultControls(scalar(3.125, "percentage"), {}).precision, true);
  const money = scalar(2.5, "currency"); money.currency = "USD";
  assert.equal(resultControls(money, {}).precision, true);
  money.columns[0].fractionDigits = 2; assert.equal(resultControls(money, {}).precision, false);
  assert.match(renderTable(scalar(1.234)), /aria-pressed="false"[^>]*>Show full precision/);
  assert.doesNotMatch(renderTable(scalar(1000)), /Show full precision/);
});

test("exact decimal text stays exact without misleading precision toggles or numeric coercion", () => {
  const table = scalar("9007199254740993.00000001"); markExactCell(table, table.rows[0], "value");
  assert.equal(resultControls(table).precision, false);
  assert.match(renderTable(table), /9007199254740993\.00000001/);
  assert.doesNotMatch(renderTable(table), /Show full precision/);
});

test("a single textual fact does not advertise numerical result insights", () => {
  assert.equal(hasResultInsight(scalar("hello", "string")), false);
  assert.equal(hasResultInsight(scalar(72)), true);
  const empty = scalar(72); empty.rows = []; assert.equal(hasResultInsight(empty), true);
});

test("nonnumeric collections and single-row multiple fields retain useful exports", () => {
  const table = scalar("Alice", "string"); table.rows.push({ value: "Bea" });
  let html = renderTable(table); assert.match(html, /<table>/); assert.match(html, /Copy table/); assert.match(html, /Download CSV/);
  assert.doesNotMatch(html, /precision/);
  table.rows = [{ value: "Alice", team: "Service" }]; table.columns.push({ key: "team", label: "Team", type: "string" });
  html = renderTable(table); assert.match(html, /<table>/); assert.match(html, /Download CSV/); assert.doesNotMatch(html, /Sort by/);
  table.rows = []; html = renderTable(table); assert.doesNotMatch(html, /Copy table|Download CSV|Sort by|Show full precision/);
});

test("analytics retain data and safe exports while never rendering a SQL disclosure", () => {
  const { table } = plotlyFixture();
  const response = { status: "success", message: "Three categories returned.", sql: "SELECT secret FROM private_query", tables: [table], visualizations: [], kpis: [] };
  const html = renderMessage(response);
  assert.match(html, /Three categories/); assert.match(html, /<table>/); assert.match(html, /Download CSV/);
  assert.doesNotMatch(html, /SELECT|private_query|<summary[^>]*>SQL|Show visuals/);
  assert.doesNotMatch(createCsv(table) + createTsv(table), /private_query|SELECT/);
});

test("Show visuals requires a validated renderable descriptor and excludes scalar/text/precise data", () => {
  const { table, descriptor } = plotlyFixture();
  const response = { status: "success", tables: [table], presentation: { version: 1, intent: "explicit", default_view: "chart", reason: "requested_visual", charts: [descriptor] } };
  assert.equal(hasResultVisual({ response }), true); assert.match(renderMessage(response), /Show visuals/);
  assert.equal(hasResultVisual({ response: { ...response, presentation: { ...response.presentation, charts: [] } } }), false);
  assert.equal(hasResultVisual({ response: { ...response, tables: [scalar("hello", "string")] } }), false);
  table.rows[0].amount = "9007199254740993"; markExactCell(table, table.rows[0], "amount");
  assert.equal(hasResultVisual({ response }), false);
});
