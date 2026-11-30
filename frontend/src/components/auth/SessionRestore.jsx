import React, { useLayoutEffect } from "react";
import "../../styles/session-restore.css";

// Pending identity is neither a signed-out account nor permission to show data.
// Keep this surface free of account details and sign-in forms until confirmed.
export default function SessionRestore({ auth }) {
  const unavailable = auth.status === "unavailable";
  useLayoutEffect(() => {
    document.title = unavailable ? "Your workspace is waiting | AQUA" : "Opening your workspace | AQUA";
  }, [unavailable]);
  return <main className="session-restore" aria-busy={!unavailable} data-testid="session-restore">
    <div className={`session-restore__content${unavailable ? " session-restore__content--error" : ""}`}>
      <span className="session-restore__brand" aria-hidden="true">AQUA</span>
      {unavailable ? <>
        <h1>Your workspace is waiting</h1>
        <p role="alert">{auth.error || "We couldn’t confirm your connection. Try again to reopen your workspace."}</p>
        <button type="button" onClick={() => void auth.refresh()}>Check connection again</button>
      </> : <p role="status">Opening your workspace…</p>}
    </div>
  </main>;
}
