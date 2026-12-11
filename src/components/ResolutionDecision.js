import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import DocumentTitle from "@/components/DocumentTitle";
import Logo from "@/components/Logo";
import { fetchResolutionLink, submitResolutionLink } from "@/lib/erpClient";

export default function ResolutionDecision() {
  const { token } = useParams();
  const [ticket, setTicket] = useState(null);
  const [phase, setPhase] = useState("loading");
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    fetchResolutionLink(token)
      .then((next) => {
        if (cancelled) return;
        setTicket(next);
        setPhase(next ? "ready" : "missing");
      })
      .catch(() => {
        if (!cancelled) setPhase("error");
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  async function submit(decision) {
    setBusy(true);
    setError("");
    try {
      const result = await submitResolutionLink(token, decision, reason.trim());
      setTicket((current) => ({
        ...(current || {}),
        status: result.status || current?.status,
        resolutionDecision: result.resolutionDecision || decision,
      }));
      setPhase("done");
    } catch (caught) {
      setError(caught.message || "The decision was not saved.");
    } finally {
      setBusy(false);
    }
  }

  const title = ticket?.id ? `${ticket.id} — Resolution` : "Resolution — AnantDV";

  return (
    <div className="flex min-h-dvh flex-col">
      <DocumentTitle title={title} />
      <header className="flex h-16 shrink-0 items-center justify-between gap-4 bg-brand px-5 text-white sm:px-8">
        <Logo className="h-9 w-auto sm:h-10" />
        <p className="text-xs uppercase tracking-[0.18em] text-white/60">Resolution</p>
      </header>
      <main className="mx-auto flex w-full max-w-lg flex-1 flex-col px-4 py-8">
        {phase === "loading" ? <p className="text-sm text-mute">Loading the ticket…</p> : null}
        {phase === "error" ? <p className="text-sm">The resolution page didn't load. Try the link again.</p> : null}
        {phase === "missing" ? <p className="text-sm">This resolution link isn't valid.</p> : null}
        {phase === "done" ? (
          <p className="text-sm">
            {ticket?.resolutionDecision === "Approved"
              ? `${ticket.id} is approved and can be closed.`
              : `${ticket?.id || "This ticket"} is back with the service desk on the same ticket number.`}
          </p>
        ) : null}
        {phase === "ready" && ticket ? (
          <div className="space-y-4">
            <div>
              <p className="font-mono text-xs text-mute">{ticket.id}</p>
              <h1 className="mt-1 text-xl font-medium">{ticket.subject}</h1>
              <p className="mt-2 text-sm text-mute">Status: {ticket.status}</p>
            </div>
            <p className="whitespace-pre-wrap text-sm leading-6">{ticket.resolution || "No resolution text was stored."}</p>
            {ticket.resolutionDecision === "Approved" || ticket.status !== "Resolved" ? (
              <p className="text-sm">This resolution has already been decided.</p>
            ) : (
              <>
                <button type="button" disabled={busy} onClick={() => submit("Approved")} className="rounded-full bg-ink px-4 py-2 text-sm text-paper disabled:opacity-50">
                  Approve resolution
                </button>
                <form
                  className="space-y-2"
                  onSubmit={(event) => {
                    event.preventDefault();
                    submit("Rejected");
                  }}
                >
                  <textarea value={reason} onChange={(event) => setReason(event.target.value)} required rows={4} placeholder="What is still wrong?" className="w-full rounded-xl border border-ink/15 px-3 py-2 text-sm" />
                  <button type="submit" disabled={busy || !reason.trim()} className="rounded-full px-4 py-2 text-sm ring-1 ring-ink/15 disabled:opacity-50">
                    Reject and reopen this ticket
                  </button>
                </form>
              </>
            )}
            {error ? <p className="text-sm text-danger">{error}</p> : null}
          </div>
        ) : null}
      </main>
    </div>
  );
}
