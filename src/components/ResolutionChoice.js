import { useState } from "react";
import { useTickets } from "@/components/TicketsProvider";
import { postCancellation, postResolutionDecision } from "@/lib/erpClient";

export function needsResolutionChoice(ticket) {
  const status = ticket?.status || ticket?.erpStatus;
  return status === "Resolved";
}

export function canRequestCancellation(ticket) {
  const status = ticket?.status || ticket?.erpStatus;
  return !["Closed", "Cancelled", "Resolved"].includes(status) && ticket?.cancellationState !== "Pending Approval";
}

export function ThreadNotices({ ticket }) {
  const pending = ticket?.cancellationState === "Pending Approval";
  const decide = needsResolutionChoice(ticket);
  const cancel = canRequestCancellation(ticket);
  if (!pending && !decide && !cancel) return null;
  return (
    <div className="flex flex-col items-center gap-2 px-2">
      {pending ? <p className={alertPill}>Cancellation is waiting for a manager.</p> : null}
      {decide ? <ResolutionChoice ticket={ticket} /> : null}
      {cancel ? <CancellationChoice ticket={ticket} /> : null}
    </div>
  );
}

export default function ResolutionChoice({ ticket }) {
  const { reloadTickets } = useTickets();
  const [reopening, setReopening] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  if (!needsResolutionChoice(ticket)) return null;

  async function choose(decision, note = "") {
    setBusy(true);
    setError("");
    try {
      await postResolutionDecision(ticket.id, decision, note);
      setReopening(false);
      setReason("");
      await reloadTickets();
    } catch (caught) {
      setError(caught.message || "The ticket could not be updated.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={choiceCard}>
      <p className="shrink-0 whitespace-nowrap text-[11px] text-[#8E8E93]">This ticket is resolved.</p>
      {reopening ? (
        <form
          className="flex min-w-0 flex-1 items-center gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            choose("Rejected", reason.trim());
          }}
        >
          <input
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            required
            placeholder="What is still wrong?"
            className="h-7 min-w-0 flex-1 rounded-full border border-ink/15 bg-white px-3 text-xs"
          />
          <button type="submit" disabled={busy || !reason.trim()} className={choiceBtn}>
            Reopen
          </button>
        </form>
      ) : (
        <>
          <button type="button" disabled={busy} onClick={() => choose("Approved")} className={choiceBtn}>
            Close
          </button>
          <button type="button" disabled={busy} onClick={() => setReopening(true)} className={choiceBtn}>
            Reopen
          </button>
        </>
      )}
      {error ? <p className="shrink-0 text-xs text-danger">{error}</p> : null}
    </div>
  );
}

function CancellationChoice({ ticket }) {
  const { reloadTickets } = useTickets();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event) {
    event.preventDefault();
    const note = reason.trim();
    if (!note || busy) return;
    setBusy(true);
    setError("");
    try {
      await postCancellation(ticket.id, note);
      setOpen(false);
      setReason("");
      await reloadTickets();
    } catch (caught) {
      setError(caught.message || "The ticket could not be updated.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={choiceCard}>
      <p className="shrink-0 whitespace-nowrap text-[11px] text-[#8E8E93]">Cancel this ticket?</p>
      {open ? (
        <form className="flex min-w-0 flex-1 items-center gap-2" onSubmit={submit}>
          <input
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            required
            placeholder="Why should this ticket be cancelled?"
            className="h-7 min-w-0 flex-1 rounded-full border border-ink/15 bg-white px-3 text-xs"
          />
          <button type="submit" disabled={busy || !reason.trim()} className={choiceBtn}>
            Submit
          </button>
        </form>
      ) : (
        <button type="button" disabled={busy} onClick={() => setOpen(true)} className={choiceBtn}>
          Request cancellation
        </button>
      )}
      {error ? <p className="shrink-0 text-xs text-danger">{error}</p> : null}
    </div>
  );
}

const alertPill = "text-center text-[11px] leading-4 text-[#8E8E93]";
const choiceCard = "flex w-full flex-wrap items-center justify-center gap-x-3 gap-y-1 px-3 py-1";
const choiceBtn = "shrink-0 text-[13px] font-semibold text-[#007AFF] disabled:opacity-40";
