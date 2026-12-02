import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { formatWhen, matchesFilter } from "@/lib/tickets";
import { useTickets } from "@/components/TicketsProvider";
import { IconPlus, IconSearch, IconTickets, PageFrame, PriorityPill, StatusPill, fieldClass, primaryBtn } from "@/components/ui";
import { MediaThumb } from "@/components/MediaPreview";

function statusFilters(statuses, tickets) {
  const fromDesk = statuses.filter(Boolean);
  const seen = new Set(fromDesk);
  const extra = [];
  for (const ticket of tickets) {
    if (ticket.status && !seen.has(ticket.status)) {
      seen.add(ticket.status);
      extra.push(ticket.status);
    }
  }
  return ["all", ...fromDesk, ...extra];
}

function filterLabel(id) {
  return id === "all" ? "All" : id;
}

const VIEW_KEY = "cove.ticket.view";

function storedView() {
  try {
    return window.localStorage.getItem(VIEW_KEY) === "cards" ? "cards" : "list";
  } catch {
    return "list";
  }
}

function IconChevron({ className }) {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
      <path d="m6 9 6 6 6-6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function IconList({ className }) {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
      <path d="M9 7h11M9 12h11M9 17h11" strokeLinecap="round" />
      <path d="M5 7h.01M5 12h.01M5 17h.01" strokeLinecap="round" />
    </svg>
  );
}

function IconCards({ className }) {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
      <rect x="4" y="4" width="7" height="7" rx="1.5" />
      <rect x="13" y="4" width="7" height="7" rx="1.5" />
      <rect x="4" y="13" width="7" height="7" rx="1.5" />
      <rect x="13" y="13" width="7" height="7" rx="1.5" />
    </svg>
  );
}

const VIEWS = [
  { id: "list", label: "List", icon: IconList },
  { id: "cards", label: "Cards", icon: IconCards },
];

function ViewSwitch({ view, onView }) {
  return (
    <div data-tour="ticket-view" role="group" aria-label="Ticket layout" className="inline-flex shrink-0 rounded-full border border-ink/15 bg-mist p-1">
      {VIEWS.map((option) => {
        const on = view === option.id;
        const Icon = option.icon;
        return (
          <button
            key={option.id}
            type="button"
            aria-pressed={on}
            aria-label={option.label}
            onClick={() => onView(option.id)}
            className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-sm font-medium transition ${
              on ? "bg-accent text-white" : "text-mute hover:text-ink"
            }`}
          >
            <Icon className="size-4" />
            <span className="sr-only sm:not-sr-only">{option.label}</span>
          </button>
        );
      })}
    </div>
  );
}

function StatusFilter({ filters, filter, tickets, query, onFilter }) {
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  const rootRef = useRef(null);
  const currentCount = tickets.filter((ticket) => matchesFilter(ticket, filter, query)).length;

  useEffect(() => {
    setOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!open) return undefined;
    function onPointer(event) {
      if (!rootRef.current?.contains(event.target)) setOpen(false);
    }
    function onKey(event) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <div ref={rootRef} data-tour="ticket-filters" className="relative w-full shrink-0 sm:w-80">
      <button
        type="button"
        aria-expanded={open}
        aria-controls="status-filter-list"
        aria-haspopup="listbox"
        onClick={() => setOpen((value) => !value)}
        className={`${fieldClass} flex items-center justify-between gap-3 bg-mist py-2.5 text-left`}
      >
        <span className="min-w-0 truncate">
          <span className="text-mute">Status</span>
          <span className="mx-2 text-ink/25" aria-hidden="true">
            ·
          </span>
          <span className="font-medium">{filterLabel(filter)}</span>
        </span>
        <span className="inline-flex shrink-0 items-center gap-2">
          <span className="tabular-nums text-mute">{currentCount}</span>
          <IconChevron className={`size-4 text-mute transition ${open ? "rotate-180" : ""}`} />
        </span>
      </button>
      {open ? (
        <div
          data-status-menu
          className="absolute right-0 z-20 mt-2 max-h-64 w-full overflow-y-auto overscroll-contain rounded-2xl bg-surface p-1.5 shadow-[0_18px_50px_rgba(9,31,43,0.18)] ring-1 ring-ink/10 dark:shadow-[0_18px_50px_rgba(0,0,0,0.45)]"
        >
          <ul id="status-filter-list" role="listbox" aria-label="Filter by status">
            {filters.map((id) => {
              const count = tickets.filter((ticket) => matchesFilter(ticket, id, query)).length;
              const on = filter === id;
              return (
                <li key={id}>
                  <button
                    type="button"
                    role="option"
                    aria-selected={on}
                    onClick={() => {
                      onFilter(id);
                      setOpen(false);
                    }}
                    className={`flex w-full items-center justify-between gap-4 rounded-xl px-3 py-2.5 text-left text-sm transition ${
                      on ? "bg-mist font-medium text-ink" : "text-mute hover:bg-mist/70 hover:text-ink"
                    }`}
                  >
                    <span className="min-w-0 truncate">{filterLabel(id)}</span>
                    <span className={`shrink-0 tabular-nums ${on ? "text-ink" : "text-mute"}`}>{count}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

export default function TicketList() {
  const { tickets, statuses, hydrated, now, refreshTickets } = useTickets();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const requested = params.get("status");
  const requestedQuery = params.get("q") ?? "";
  const filters = statusFilters(statuses, tickets);
  const filter = filters.includes(requested) ? requested : "all";
  const [query, setQuery] = useState(requestedQuery);
  const [view, setView] = useState(storedView);

  function onView(next) {
    setView(next);
    try {
      window.localStorage.setItem(VIEW_KEY, next);
    } catch {
      /* Storage can be unavailable in private mode. */
    }
  }

  useEffect(() => {
    setQuery(requestedQuery);
  }, [requestedQuery]);

  function onFilter(nextFilter) {
    const search = new URLSearchParams();
    if (nextFilter !== "all") search.set("status", nextFilter);
    if (query.trim()) search.set("q", query.trim());
    const qs = search.toString();
    navigate(qs ? `/tickets?${qs}` : "/tickets", { replace: true });
  }

  const filtered = tickets.filter((ticket) => matchesFilter(ticket, filter, query));

  return (
    <PageFrame>
      <div className="cove-in flex flex-wrap items-end justify-between gap-4">
        <div data-tour="tickets-heading">
          <h1 className="font-display text-4xl tracking-tight sm:text-5xl">Your tickets</h1>
          <p className="mt-2 text-sm text-mute">
            {!hydrated
              ? "Loading tickets from the service desk."
              : query
                ? `${filtered.length} of ${tickets.length}`
                : `${tickets.length} ${tickets.length === 1 ? "request" : "requests"}`}
            {hydrated ? " · Every ticket you have opened." : ""}
          </p>
        </div>
        <Link to="/tickets/new" data-tour="new-ticket" className={primaryBtn}>
          <IconPlus className="size-4" />
          New ticket
        </Link>
      </div>

      <div className="mt-8 flex flex-col gap-4 border-b border-ink/10 pb-4 lg:flex-row lg:items-center lg:justify-between">
        <div data-tour="ticket-search" className="relative w-full lg:max-w-md">
          <IconSearch className="pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-mute" />
          <input
            id="ticket-search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search subject or number"
            aria-label="Search tickets"
            className={`${fieldClass} bg-mist py-2.5 pl-10 ${query ? "pr-16" : ""}`}
          />
          {query ? (
            <button type="button" className="absolute right-3 top-1/2 -translate-y-1/2 text-xs text-mute hover:text-ink" onClick={() => setQuery("")}>
              Clear
            </button>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 lg:justify-end">
          <ViewSwitch view={view} onView={onView} />
          <StatusFilter filters={filters} filter={filter} tickets={tickets} query={query} onFilter={onFilter} />
        </div>
      </div>

      {!hydrated ? (
        <p className="py-20 text-center text-sm text-mute">Loading tickets…</p>
      ) : filtered.length === 0 ? (
        <div data-tour="ticket-empty" className="py-20 text-center">
          <p className="font-medium">No tickets here</p>
          <p className="mt-1 text-sm text-mute">Try another filter, or open a new ticket.</p>
          <button
            type="button"
            className={`${primaryBtn} mt-5`}
            onClick={() => {
              setQuery("");
              onFilter("all");
            }}
          >
            Show every ticket
          </button>
        </div>
      ) : (
        view === "cards" ? (
          <ul data-tour="ticket-list" className="mt-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {filtered.map((ticket) => (
              <TicketCard key={ticket.id} ticket={ticket} now={now} />
            ))}
          </ul>
        ) : (
          <ul data-tour="ticket-list" className="border-b border-ink/10">
            {filtered.map((ticket) => (
              <TicketRow key={ticket.id} ticket={ticket} now={now} />
            ))}
          </ul>
        )
      )}

      <button type="button" data-tour="restore-samples" onClick={refreshTickets} className="mt-8 self-start text-xs text-mute transition hover:text-ink">
        Reload tickets
      </button>
    </PageFrame>
  );
}

function mediaPreview(ticket) {
  return ticket.attachments?.find((item) => item.kind === "image" || item.kind === "video") || null;
}

function ticketMeta(ticket) {
  return [ticket.category, ticket.subCategoryLabel || ticket.subCategory].filter(Boolean).join(" · ");
}

function TicketCard({ ticket, now }) {
  const status = ticket.status || ticket.erpStatus;
  const meta = ticketMeta(ticket);
  return (
    <li className="min-w-0">
      <Link to={`/tickets/${ticket.id}`} className="flex h-full flex-col rounded-2xl border border-ink/10 bg-surface p-5 transition hover:bg-mist">
        <span className="flex items-baseline justify-between gap-3">
          <span className="font-mono text-xs text-mute">{ticket.id}</span>
          <span className="shrink-0 text-xs text-mute">{formatWhen(ticket.updatedAt, now)}</span>
        </span>
        <span className="mt-3 line-clamp-2 text-lg font-medium leading-snug">{ticket.subject}</span>
        {meta ? <span className="mt-2 line-clamp-1 text-sm text-mute">{meta}</span> : null}
        {status || ticket.priority ? (
          <span className="mt-4 flex flex-wrap items-center gap-2">
            {status ? <StatusPill status={status} /> : null}
            {ticket.priority ? <PriorityPill priority={ticket.priority} /> : null}
          </span>
        ) : null}
      </Link>
    </li>
  );
}

function TicketRow({ ticket, now }) {
  const preview = mediaPreview(ticket);
  const status = ticket.status || ticket.erpStatus;
  return (
    <li className="border-b border-ink/10 last:border-b-0">
      <Link to={`/tickets/${ticket.id}`} className="-mx-3 flex items-start gap-4 rounded-xl px-3 py-5 transition hover:bg-mist">
        {preview ? <MediaThumb item={preview} /> : <IconTickets className="mt-1 size-4 shrink-0 text-mute" />}
        <span className="min-w-0 flex-1">
          <span className="flex items-baseline justify-between gap-4">
            <span className="font-mono text-xs text-mute">{ticket.id}</span>
            <span className="shrink-0 text-xs text-mute">{formatWhen(ticket.updatedAt, now)}</span>
          </span>
          <span className="mt-1 block truncate text-lg font-medium">{ticket.subject}</span>
          {status || ticket.priority ? (
            <span className="mt-2 flex flex-wrap items-center gap-2">
              {status ? <StatusPill status={status} /> : null}
              {ticket.priority ? <PriorityPill priority={ticket.priority} /> : null}
            </span>
          ) : null}
        </span>
      </Link>
    </li>
  );
}
