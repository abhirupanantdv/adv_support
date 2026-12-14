import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import EmailThread from "@/components/EmailThread";
import ResolutionChoice from "@/components/ResolutionChoice";
import { useTickets } from "@/components/TicketsProvider";
import { IconChat, StatusPill, primaryBtn } from "@/components/ui";
import { byUpdated } from "@/lib/tickets";

export default function SupportChat({ open, onOpenChange }) {
  const { tickets, now, sendMessage } = useTickets();
  const ordered = useMemo(() => [...tickets].sort(byUpdated), [tickets]);
  const [selectedId, setSelectedId] = useState("");
  const selected = ordered.find((ticket) => ticket.id === selectedId) || null;

  useEffect(() => {
    if (!open) return undefined;
    function onKey(event) {
      if (event.key === "Escape") onOpenChange(false);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onOpenChange]);

  useEffect(() => {
    if (!open || selectedId || !ordered[0]) return;
    setSelectedId(ordered[0].id);
  }, [open, ordered, selectedId]);

  return (
    <>
      {open ? (
        <section
          id="support-chat"
          role="dialog"
          aria-label="Support chat"
          className="fixed bottom-24 right-5 z-40 flex h-[min(36rem,calc(100dvh-8rem))] w-[min(46rem,calc(100vw-2.5rem))] flex-col overflow-hidden rounded-2xl border border-ink/10 bg-white shadow-[0_24px_70px_rgba(9,31,43,0.28)] sm:flex-row"
        >
          <aside className="hide-scroll flex max-h-44 w-full shrink-0 flex-col overflow-y-auto border-b border-ink/10 bg-mist sm:max-h-none sm:w-[240px] sm:border-b-0 sm:border-r">
            <div className="sticky top-0 z-[1] border-b border-ink/10 bg-mist px-4 py-3">
              <h2 className="text-sm font-semibold">Tickets</h2>
              <p className="mt-0.5 text-xs text-mute">Choose one to talk about it.</p>
            </div>
            {ordered.length ? (
              <ul className="flex flex-col p-2">
                {ordered.map((ticket) => {
                  const active = ticket.id === selected?.id;
                  return (
                    <li key={ticket.id}>
                      <button
                        type="button"
                        aria-current={active ? "true" : undefined}
                        onClick={() => setSelectedId(ticket.id)}
                        className={`w-full rounded-xl px-3 py-2.5 text-left transition ${active ? "bg-white shadow-sm" : "hover:bg-white/70"}`}
                      >
                        <span className="block font-mono text-[11px] text-mute">{ticket.id}</span>
                        <span className="mt-0.5 block line-clamp-2 text-sm font-medium leading-5">{ticket.subject}</span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            ) : (
              <div className="px-4 py-6">
                <p className="text-sm leading-6 text-mute">No tickets yet. Open one, then come back to chat about it.</p>
                <Link to="/tickets/new" className={`${primaryBtn} mt-4`} onClick={() => onOpenChange(false)}>
                  New ticket
                </Link>
              </div>
            )}
          </aside>
          <div className="chat-sheet flex min-h-0 min-w-0 flex-1 flex-col">
            {selected ? (
              <>
                <header className="flex h-16 shrink-0 items-center gap-3 border-b border-ink/10 px-4">
                  <h2 className="min-w-0 flex-1 truncate text-sm font-medium">{selected.subject}</h2>
                  <StatusPill status={selected.status || selected.erpStatus} />
                </header>
                <EmailThread ticket={selected} now={now} onSend={sendMessage} variant="desk" preface={<ResolutionChoice ticket={selected} />} />
              </>
            ) : (
              <p className="m-auto max-w-xs px-6 text-center text-sm leading-6 text-mute">
                Pick a ticket on the left. The conversation stays about that request.
              </p>
            )}
          </div>
        </section>
      ) : null}
      <button
        type="button"
        data-tour="chat-fab"
        aria-expanded={open}
        aria-controls="support-chat"
        onClick={() => onOpenChange(!open)}
        className="fixed bottom-5 right-5 z-40 grid size-14 place-items-center rounded-full bg-accent text-white shadow-[0_12px_30px_rgba(8,126,131,0.35)] ring-4 ring-white/70 transition hover:bg-accent-ink"
        aria-label={open ? "Close support chat" : "Chat with us"}
        title={open ? "Close support chat" : "Chat with us"}
      >
        {open ? <CloseIcon /> : <IconChat className="size-6" />}
      </button>
    </>
  );
}

function CloseIcon() {
  return (
    <svg viewBox="0 0 24 24" className="size-6" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
      <path d="M6 6l12 12M18 6 6 18" strokeLinecap="round" />
    </svg>
  );
}
