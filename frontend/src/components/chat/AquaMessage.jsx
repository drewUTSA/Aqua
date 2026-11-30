import React, { Suspense, lazy, useEffect, useRef, useState } from "react";
import SafeMarkdown from "./SafeMarkdown.js";
import FinancialTable from "../data/FinancialTable.jsx";
import ResultMetadata from "../data/ResultMetadata.jsx";
import { isSavedResultCandidate } from "../../features/resultCompanion/reference.js";
import { hasResultInsight, hasResultVisual } from "../data/resultControls.js";

// Only answers that carry an inline chart pay for the chart component.
const PlotlyChart = lazy(() => import("../data/PlotlyChart.jsx"));

/** A requested pie is the answer itself, so it sits in the reply, not a side pane. */
const inlineChart = (response) => {
  const chart = response.presentation?.charts?.[0];
  return chart?.type === "pie" && response.presentation.default_view === "chart" ? chart : null;
};

export default function AquaMessage({ message, hidden = false, onRetry, onRankAction, onConfirmCash, onOpenCash, onShowVisual, onUnderstandResult, preferences, chartTheme = "opal", suspended = false }) {
  const [copyStatus, setCopyStatus] = useState("");
  const copyTimer = useRef(null);
  useEffect(() => () => window.clearTimeout(copyTimer.current), []);
  const response = message.response || {};

  const copyResponse = async () => {
    try {
      await navigator.clipboard.writeText(response.message || "");
      setCopyStatus("Response copied");
      window.clearTimeout(copyTimer.current);
      copyTimer.current = window.setTimeout(() => setCopyStatus(""), 1800);
    } catch {
      setCopyStatus("Copy unavailable in this browser");
    }
  };

  if (response.status === "loading") {
    return (
      <article className={`message message--aqua${hidden ? " message--forming" : ""}`} data-message-id={message.id} aria-hidden={hidden || undefined} inert={hidden || undefined}>
        <div className="message__bubble message__bubble--aqua aqua-loading">
          <span className="status-mark" aria-hidden="true">AQUA</span>
          <span>{message.historical ? "Analysis status is shown below." : "AQUA is thinking…"}</span>
        </div>
      </article>
    );
  }

  if (response.status === "error") {
    return (
      <article className={`message message--aqua${hidden ? " message--forming" : ""}`} data-message-id={message.id} aria-hidden={hidden || undefined} inert={hidden || undefined}>
        <div className="message__bubble message__bubble--aqua error-card">
          <span className="status-mark" aria-hidden="true">AQUA</span>
          {message.previousSourceAvailable ? (
            <p><a href={`/api/v1/chats/${message.conversationId}/messages/${message.id}/previous-source`}
              target="_blank" rel="noopener noreferrer">Open saved answer from the previous data source</a></p>
          ) : <p>{response.error?.message || "AQUA couldn't complete that request. Please try again."}</p>}
          {response.error?.retryable && (
            <button type="button" className="text-action" onClick={() => onRetry(message.id)}>
              Try again
            </button>
          )}
          {onRankAction && <button type="button" className="text-action" onClick={onRankAction}>Rank groups in a new chat</button>}
        </div>
      </article>
    );
  }

  return (
    <article className={`message message--aqua${hidden ? " message--forming" : ""}`} data-answer-complete data-message-id={message.id} aria-hidden={hidden || undefined} inert={hidden || undefined}>
      <div className="message__bubble message__bubble--aqua">
        <span className="status-mark" aria-label="AQUA response">AQUA</span>
        <div className="markdown-response">
          <SafeMarkdown>{response.message || ""}</SafeMarkdown>
          {response.status === "stopped" && <p role="status">Response stopped.</p>}
        </div>
        {(response.tables?.length > 0 || response.visualizations?.length > 0 || response.kpis?.length > 0) && (
          <div className="response-data">
            <ResultMetadata response={response} preferences={preferences?.account} />
            {response.presentationError && <p role="status">{response.presentationError}</p>}
            {inlineChart(response) && !hidden && !suspended && <div className="response-chart">
              <Suspense fallback={<p className="plotly-chart__status" role="status">Preparing chart…</p>}>
                <PlotlyChart descriptor={inlineChart(response)} table={response.tables[0]} theme={chartTheme} preferences={preferences?.account}
                  devicePreferences={preferences?.device} revisionKey={message.id} />
              </Suspense></div>}
            {response.tables?.map((table, index) => <FinancialTable key={`${typeof table?.id === "string" ? table.id : "unavailable"}:${index}`} table={table} preferences={preferences?.account} />)}
            {onShowVisual && !inlineChart(response) && hasResultVisual(message) && <button type="button" className="text-action visual-result-open" onClick={() => onShowVisual(message.id)}>Show visuals</button>}
          </div>
        )}
        {(response.status !== "stopped" || response.message) && <div className="response-actions">
          {onUnderstandResult && isSavedResultCandidate(message) && hasResultInsight(response.tables[0]) && <button type="button" className="text-action" data-understand-result onClick={() => onUnderstandResult(message.id)}>Understand this result</button>}
          {onRankAction && <button type="button" className="text-action" data-rank-ties onClick={onRankAction}>Choose tie rules in a new chat</button>}
          {onConfirmCash && <button type="button" className="text-action" data-confirm-cash onClick={onConfirmCash}>Confirm and calculate</button>}
            {onOpenCash && <button type="button" className="text-action" data-open-blank-cash aria-haspopup="dialog" onClick={onOpenCash}>Open cash calculator</button>}
          <button type="button" className="text-action" onClick={copyResponse}>
            {copyStatus === "Response copied" ? "Copied" : "Copy response"}
          </button>
          <span className="action-feedback" role="status" aria-live="polite">{copyStatus}</span>
          {response.model && <span className="answered-by">Answered by {response.model}</span>}
        </div>}
      </div>
    </article>
  );
}
