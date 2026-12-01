import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import DocumentTitle from "@/components/DocumentTitle";
import Logo from "@/components/Logo";
import { fetchTicketStatus } from "@/lib/erpClient";

const REFRESH_MS = 15000;

export default function TicketPass() {
  const { token } = useParams();
  const [ticket, setTicket] = useState(null);
  const [phase, setPhase] = useState("loading");

  useEffect(() => {
    let cancelled = false;
    let timer = 0;

    async function load(quiet) {
      try {
        const next = await fetchTicketStatus(token);
        if (cancelled) return;
        setTicket(next);
        setPhase(next ? "ready" : "missing");
      } catch {
        if (cancelled || quiet) return;
        setPhase("error");
      }
    }

    setPhase("loading");
    setTicket(null);
    load(false);
    timer = window.setInterval(() => {
      if (document.visibilityState === "visible") load(true);
    }, REFRESH_MS);
    const onVisible = () => {
      if (document.visibilityState === "visible") load(true);
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [token]);

  const title = ticket?.id ? `${ticket.id} — Status` : "Ticket status — AnantDV";

  return (
    <div className="flex min-h-dvh flex-col">
      <DocumentTitle title={title} />
      <header className="flex h-16 shrink-0 items-center justify-between gap-4 bg-brand px-5 text-white sm:px-8">
        <Logo className="h-8 w-auto sm:h-9" />
        <p className="text-xs uppercase tracking-[0.18em] text-white/60">Ticket status</p>
      </header>
      <main className="flex flex-1 justify-center px-4 py-8 sm:px-6 sm:py-12">
        {phase === "loading" ? <PassSkeleton /> : null}
        {phase === "error" ? <PassNotice title="The status page didn't load." body="Check the connection, then try this link again." /> : null}
        {phase === "missing" ? (
          <PassNotice title="This status link isn't available." body="The code may be incomplete, or the ticket is no longer on the desk." />
        ) : null}
        {phase === "ready" && ticket ? <PassCard ticket={ticket} /> : null}
      </main>
    </div>
  );
}

function PassCard({ ticket }) {
  const tone = statusTone(ticket.status);
  const dot = tone === "closed" ? "bg-white/45" : tone === "wait" ? "bg-amber" : "bg-cyan";
  const facts = [
    ["Type", ticket.ticketType],
    ["Category", ticket.category],
    ["Sub category", ticket.subCategory],
    ["Priority", ticket.priority],
    ["Impact", ticket.impact],
    ["Customer", ticket.customer],
    ["Site", ticket.customerSite],
    ["Equipment", ticket.equipment],
    ["Opened", formatStamp(ticket.createdAt)],
    ["Updated", formatStamp(ticket.updatedAt)],
  ].filter(([, value]) => String(value || "").trim());
  const description = ticket.description?.trim() || "";

  return (
    <article className="w-full max-w-lg overflow-hidden rounded-[1.75rem] border border-ink/10 bg-surface shadow-[0_24px_60px_rgba(9,31,43,0.1)]">
      <div className="bg-brand px-6 pb-7 pt-6 text-white">
        <div className="flex items-center justify-between gap-3">
          <p className="text-xs uppercase tracking-[0.18em] text-white/55">Service ticket</p>
          <p className="font-mono text-xs text-white/80">{ticket.id}</p>
        </div>
        <h1 className="mt-5 font-display text-[2rem] leading-[1.15] tracking-tight text-balance">{ticket.subject}</h1>
        <div className="mt-6 flex items-center gap-3">
          <span className={`size-2.5 shrink-0 rounded-full ${dot} ${tone === "open" ? "motion-safe:animate-pulse" : ""}`} aria-hidden="true" />
          <div>
            <p className="text-[11px] uppercase tracking-[0.16em] text-white/50">Current status</p>
            <p className="mt-0.5 text-xl font-medium" aria-live="polite">
              {ticket.status || "Not set"}
            </p>
          </div>
        </div>
        <p className="mt-3 text-sm leading-6 text-white/70">{statusNote(ticket.status)}</p>
      </div>

      <div className="px-6 py-6">
        {description ? (
          <section>
            <h2 className="text-xs font-medium uppercase tracking-[0.16em] text-mute">What was reported</h2>
            <p className="mt-3 whitespace-pre-wrap text-[15px] leading-7 text-ink">{description}</p>
          </section>
        ) : null}
        {facts.length ? (
          <dl className={`${description ? "mt-7 border-t border-ink/10 pt-6" : ""} grid grid-cols-2 gap-x-5 gap-y-5`}>
            {facts.map(([label, value]) => (
              <div key={label} className={String(value).length > 32 ? "col-span-2" : ""}>
                <dt className="text-xs text-mute">{label}</dt>
                <dd className="mt-1 break-words text-sm font-medium text-ink">{value}</dd>
              </div>
            ))}
          </dl>
        ) : null}
      </div>

      <footer className="flex items-center justify-between gap-3 border-t border-ink/10 px-6 py-4 text-xs text-mute">
        <span className="inline-flex items-center gap-2">
          <span className="size-1.5 rounded-full bg-cyan" aria-hidden="true" />
          Stays current
        </span>
        <span>{formatStamp(ticket.updatedAt) ? `Updated ${formatStamp(ticket.updatedAt)}` : "AnantDV Support"}</span>
      </footer>
    </article>
  );
}

function PassSkeleton() {
  return (
    <div className="w-full max-w-lg overflow-hidden rounded-[1.75rem] border border-ink/10 bg-surface" aria-hidden="true">
      <div className="bg-brand px-6 py-8">
        <div className="h-3 w-24 rounded-full bg-white/15" />
        <div className="mt-6 h-8 w-4/5 rounded-xl bg-white/15" />
        <div className="mt-6 h-4 w-32 rounded-full bg-white/15" />
      </div>
      <div className="space-y-4 px-6 py-6">
        <div className="h-3 w-28 rounded-full bg-ink/10" />
        <div className="h-4 w-full rounded-full bg-ink/10" />
        <div className="h-4 w-2/3 rounded-full bg-ink/10" />
      </div>
    </div>
  );
}

function PassNotice({ title, body }) {
  return (
    <article className="w-full max-w-lg rounded-[1.75rem] border border-ink/10 bg-surface px-6 py-10 text-center shadow-[0_24px_60px_rgba(9,31,43,0.08)] sm:px-10">
      <p className="text-xs uppercase tracking-[0.18em] text-mute">Ticket status</p>
      <h1 className="mt-3 font-display text-4xl tracking-tight text-balance">{title}</h1>
      <p className="mt-3 text-sm leading-7 text-mute">{body}</p>
    </article>
  );
}

function statusTone(status) {
  const value = (status || "").toLowerCase();
  if (/(closed|resolved|cancelled|canceled)/.test(value)) return "closed";
  if (/(wait|hold|pending)/.test(value)) return "wait";
  return "open";
}

function statusNote(status) {
  const value = (status || "").toLowerCase();
  if (/(closed|resolved)/.test(value)) return "This request is finished.";
  if (/cancel/.test(value)) return "This request was cancelled.";
  if (/(wait|hold|pending)/.test(value)) return "Waiting on the next update.";
  if (/(progress|working|assigned)/.test(value)) return "The desk is working on this.";
  if (!value) return "The desk has not set a status yet.";
  return "This is the status stored on the ticket.";
}

function formatStamp(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(date);
}
