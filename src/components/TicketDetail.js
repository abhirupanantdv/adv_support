import { useEffect, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import AttachmentPanel from "@/components/AttachmentPanel";
import EmailThread from "@/components/EmailThread";
import TicketQr from "@/components/TicketQr";
import { useTickets } from "@/components/TicketsProvider";
import { postCancellation, postResolutionDecision } from "@/lib/erpClient";
import { IconBack, Mark, MissingTicket, PageSkeleton, StatusPill, priorityTone } from "@/components/ui";

export default function TicketDetail() {
  const { id } = useParams();
  const location = useLocation();
  const uploadWarning = location.state?.uploadWarning || "";
  const { tickets, hydrated, now, copyId, reloadTickets, sendMessage } = useTickets();
  const ticket = tickets.find((item) => item.id === id) ?? null;
  const [lookup, setLookup] = useState("");
  const [gateError, setGateError] = useState("");
  const [busy, setBusy] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [rejectReason, setRejectReason] = useState("");
  const [cancelling, setCancelling] = useState(false);
  const [cancelReason, setCancelReason] = useState("");

  useEffect(() => {
    if (!hydrated || ticket || lookup === id || lookup === `pending:${id}`) return undefined;
    setLookup(`pending:${id}`);
    reloadTickets()
      .catch(() => {})
      .finally(() => setLookup(id));
    return undefined;
  }, [hydrated, id, lookup, reloadTickets, ticket]);

  if (!ticket && lookup !== id) return <PageSkeleton />;
  if (!ticket) return <MissingTicket />;

  const status = ticket.status || ticket.erpStatus;
  const description = ticket.description?.trim() || "";
  const fileCount = ticket.attachments?.length || 0;
  const canDecide = status === "Resolved" && ticket.resolutionDecision !== "Approved";
  const canCancel = !["Closed", "Cancelled", "Resolved"].includes(status) && ticket.cancellationState !== "Pending Approval";

  async function runGate(action) {
    setBusy(true);
    setGateError("");
    try {
      await action();
      setRejecting(false);
      setCancelling(false);
      setRejectReason("");
      setCancelReason("");
      await reloadTickets();
    } catch (error) {
      setGateError(error.message || "The ticket could not be updated.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex h-full min-h-0 flex-col pt-16">
      <div className="hide-scroll flex min-h-0 flex-1 flex-col overflow-y-auto lg:flex-row lg:overflow-hidden">
        <aside className="hide-scroll order-2 w-full shrink-0 overflow-y-auto bg-mist lg:order-1 lg:h-full lg:w-[300px] lg:border-r lg:border-ink/10">
          <div className="space-y-5 p-4">
            <section data-tour="ticket-request" aria-label="Request">
              <h2 className="text-sm font-semibold">Description</h2>
              <p className={`mt-2 whitespace-pre-wrap text-sm leading-6 ${description ? "text-ink" : "text-mute"}`}>
                {description || "No description was stored with this ticket."}
              </p>
              <TicketQr ticket={ticket} className="mt-3 w-full max-w-32" />
            </section>
            <FactList
              title="Classification"
              facts={[
                { label: "Type", value: ticket.ticketType },
                { label: "Project", value: ticket.project },
                { label: "Category", value: ticket.category },
                { label: "Sub Category", value: ticket.subCategoryLabel || ticket.subCategory },
                { label: "Priority", value: ticket.priority, mark: priorityTone(ticket.priority) },
                { label: "Impact", value: ticket.impact },
              ]}
            />
            <FactList
              title="People"
              facts={[
                { label: "Raised by", value: raisedBy(ticket) },
                { label: "Manager", value: ticket.managerName || ticket.contactPerson },
                { label: "Email", value: ticket.contactEmail, href: mailHref(ticket.contactEmail) },
                { label: "Phone", value: ticket.contactMobile, href: phoneHref(ticket.contactMobile) },
              ]}
            />
            <FactList
              title="Record"
              facts={[
                { label: "Status", value: status },
                { label: "Customer", value: ticket.customer },
                { label: "Site", value: ticket.customerSite },
                { label: "Equipment", value: ticket.customerEquipment },
                { label: "Opened", value: formatStamp(ticket.createdAt) },
                { label: "Updated", value: formatStamp(ticket.updatedAt) },
              ]}
            />
          </div>
        </aside>

        <section data-tour="ticket-thread" aria-label="Conversation" className="chat-sheet order-1 flex min-h-[32rem] min-w-0 flex-1 flex-col lg:order-2 lg:h-full lg:min-h-0">
          <header className="flex h-16 shrink-0 items-center gap-3 border-b border-ink/10 px-4">
            <Link to="/tickets" className="inline-flex shrink-0 items-center gap-1.5 text-sm text-mute hover:text-ink">
              <IconBack className="size-4" />
              <span className="sr-only sm:not-sr-only">Tickets</span>
            </Link>
            <button
              type="button"
              data-tour="ticket-number"
              onClick={() => copyId(ticket.id)}
              className="shrink-0 rounded-full bg-mist px-2.5 py-1 font-mono text-xs text-mute hover:text-ink"
              title="Copy ticket number"
            >
              {ticket.id}
            </button>
            <h1 className="min-w-0 flex-1 truncate text-base font-medium">{ticket.subject}</h1>
            <span data-tour="ticket-status" className="shrink-0">
              <StatusPill status={status} />
            </span>
          </header>
          {uploadWarning ? <p className="shrink-0 border-b border-ink/10 px-4 py-2 text-sm text-ink">{uploadWarning}</p> : null}
          {canDecide || canCancel || ticket.cancellationState === "Pending Approval" ? (
            <div className="shrink-0 space-y-3 border-b border-ink/10 px-4 py-3">
              {ticket.cancellationState === "Pending Approval" ? (
                <p className="text-sm text-mute">Cancellation is waiting for a manager.</p>
              ) : null}
              {canDecide ? (
                <div className="flex flex-wrap items-center gap-2">
                  <button type="button" disabled={busy} onClick={() => runGate(() => postResolutionDecision(ticket.id, "Approved"))} className="rounded-full bg-ink px-3 py-1.5 text-sm text-paper disabled:opacity-50">
                    Approve resolution
                  </button>
                  <button type="button" disabled={busy} onClick={() => setRejecting((open) => !open)} className="rounded-full px-3 py-1.5 text-sm ring-1 ring-ink/15 disabled:opacity-50">
                    Reject resolution
                  </button>
                </div>
              ) : null}
              {rejecting ? (
                <form
                  className="space-y-2"
                  onSubmit={(event) => {
                    event.preventDefault();
                    runGate(() => postResolutionDecision(ticket.id, "Rejected", rejectReason.trim()));
                  }}
                >
                  <textarea value={rejectReason} onChange={(event) => setRejectReason(event.target.value)} required rows={3} placeholder="What is still wrong?" className="w-full rounded-xl border border-ink/15 bg-paper px-3 py-2 text-sm" />
                  <button type="submit" disabled={busy || !rejectReason.trim()} className="rounded-full bg-ink px-3 py-1.5 text-sm text-paper disabled:opacity-50">
                    Send rejection
                  </button>
                </form>
              ) : null}
              {canCancel ? (
                <button type="button" disabled={busy} onClick={() => setCancelling((open) => !open)} className="rounded-full px-3 py-1.5 text-sm ring-1 ring-ink/15 disabled:opacity-50">
                  Request cancellation
                </button>
              ) : null}
              {cancelling ? (
                <form
                  className="space-y-2"
                  onSubmit={(event) => {
                    event.preventDefault();
                    runGate(() => postCancellation(ticket.id, cancelReason.trim()));
                  }}
                >
                  <textarea value={cancelReason} onChange={(event) => setCancelReason(event.target.value)} required rows={3} placeholder="Why should this ticket be cancelled?" className="w-full rounded-xl border border-ink/15 bg-paper px-3 py-2 text-sm" />
                  <button type="submit" disabled={busy || !cancelReason.trim()} className="rounded-full bg-ink px-3 py-1.5 text-sm text-paper disabled:opacity-50">
                    Submit cancellation
                  </button>
                </form>
              ) : null}
              {gateError ? <p className="text-sm text-danger">{gateError}</p> : null}
            </div>
          ) : null}
          <EmailThread ticket={ticket} now={now} onSend={sendMessage} variant="desk" />
        </section>

        <aside className="order-3 flex max-h-80 w-full shrink-0 flex-col bg-[#F6EFE6] dark:bg-[#2C241C] lg:h-full lg:max-h-none lg:w-[300px] lg:border-l lg:border-ink/10">
          <header className="flex h-16 shrink-0 items-center justify-between border-b border-ink/10 px-4">
            <h2 className="text-sm font-semibold">Files</h2>
            <span className="text-xs tabular-nums text-mute">{fileCount === 1 ? "1 file" : `${fileCount} files`}</span>
          </header>
          <div data-tour="ticket-attachments" className="hide-scroll min-h-0 flex-1 overflow-y-auto px-4 py-4">
            <AttachmentPanel items={ticket.attachments} hideHeader />
          </div>
        </aside>
      </div>
    </div>
  );
}

function FactList({ title, facts }) {
  const rows = facts.filter((fact) => fact.value?.trim());
  if (!rows.length) return null;
  return (
    <section className="border-t border-ink/10 pt-5">
      <h2 className="text-sm font-semibold">{title}</h2>
      <dl className="mt-4 space-y-4">
        {rows.map((fact) => (
          <div key={fact.label}>
            <dt className="text-xs text-mute">{fact.label}</dt>
            <dd className="mt-1 text-sm font-medium">
              {fact.mark ? <Mark tone={fact.mark}>{fact.value}</Mark> : <FactValue fact={fact} />}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

function FactValue({ fact }) {
  const className = "break-words font-medium";
  if (!fact.href) return <span className={className}>{fact.value}</span>;
  return (
    <a href={fact.href} className={`${className} underline-offset-2 hover:underline`}>
      {fact.value}
    </a>
  );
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

function raisedBy(ticket) {
  const name = ticket.reportedByName?.trim();
  const email = ticket.reportedBy?.trim();
  if (name && email && name.toLowerCase() !== email.toLowerCase()) return `${name} (${email})`;
  return name || email || "";
}

function mailHref(value) {
  const email = value?.trim();
  return email && email.includes("@") ? `mailto:${email}` : "";
}

function phoneHref(value) {
  const phone = value?.trim();
  return phone ? `tel:${phone.replace(/[^\d+]/g, "")}` : "";
}
