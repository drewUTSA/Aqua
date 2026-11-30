import { displayTable } from "./displayTable.js";
import { numberOptions } from "../../services/preferenceFormatting.js";
import { validatePresentation } from "../../services/presentationContract.js";
import { visualResult } from "../../services/visualResults.js";

const numericTypes = new Set(["currency", "percentage", "number"]);

/** A single fact reads as an answer; collections retain table actions. */
export function resultControls(value, preferences) {
  const table = displayTable(value);
  if (!table) return { scalar: false, exportable: false, precision: false };
  const scalar = table.rows.length === 1 && table.columns.length === 1;
  const precision = table.columns.some(column => {
    if (!numericTypes.has(column.type)) return false;
    const fallback = column.fractionDigits ?? (column.type === "currency" && (column.currency || table.currency) ? 0 : column.type === "percentage" ? 1 : 2);
    const { digits } = numberOptions(preferences, fallback);
    const format = new Intl.NumberFormat("en-US", { useGrouping: false, maximumFractionDigits: digits });
    // Exact decimal strings are already rendered intact. Never coerce them.
    return table.rows.some(row => typeof row[column.key] === "number"
      && Number(format.format(row[column.key])) !== row[column.key]);
  });
  return { scalar, exportable: table.rows.length > 0 && !scalar, precision };
}

export function hasResultInsight(value) {
  const table = displayTable(value);
  if (!table) return false;
  return !resultControls(table).scalar || numericTypes.has(table.columns[0].type);
}

/** Offer a chart only when the existing guarded renderer has one to show. */
export function hasResultVisual(message) {
  const result = visualResult(message, []);
  if (!result?.descriptor) return false;
  try {
    validatePresentation({ version: 1, intent: "explicit", default_view: "chart", reason: "requested_visual", charts: [result.descriptor] },
      { ...result.response, tables: [result.table] });
    return true;
  } catch { return false; }
}
