import { useState } from "react";
import { useTickets } from "@/components/TicketsProvider";
import { postResolutionDecision } from "@/lib/erpClient";

export function needsResolutionChoice(ticket) {
  const status = ticket?.status || ticket?.erpStatus;
  return status === "Resolved";
}

export default function ResolutionChoice({ ticket, framed = true }) {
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
    <div className={framed ? "shrink-0 space-y-3 border-b border-ink/10 px-4 py-3" : "space-y-3"}>
      <p className="text-sm text-mute">This ticket is resolved. Close it, or reopen it if the matter is not finished.</p>
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={busy}
          onClick={() => choose("Approved")}
          className="rounded-full bg-ink px-3 py-1.5 text-sm text-paper disabled:opacity-50"
        >
          Close
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => setReopening((open) => !open)}
          className="rounded-full px-3 py-1.5 text-sm ring-1 ring-ink/15 disabled:opacity-50"
        >
          Reopen
        </button>
      </div>
      {reopening ? (
        <form
          className="space-y-2"
          onSubmit={(event) => {
            event.preventDefault();
            choose("Rejected", reason.trim());
          }}
        >
          <textarea
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            required
            rows={3}
            placeholder="What is still wrong?"
            className="w-full rounded-xl border border-ink/15 bg-paper px-3 py-2 text-sm"
          />
          <button
            type="submit"
            disabled={busy || !reason.trim()}
            className="rounded-full bg-ink px-3 py-1.5 text-sm text-paper disabled:opacity-50"
          >
            Reopen this ticket
          </button>
        </form>
      ) : null}
      {error ? <p className="text-sm text-danger">{error}</p> : null}
    </div>
  );
}
