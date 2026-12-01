import { useMemo } from "react";
import { qrSvg, statusPageHref } from "@/lib/qr";

export default function TicketQr({ ticket }) {
  const href = statusPageHref(ticket?.statusPass);
  const markup = useMemo(() => {
    if (!href) return "";
    try {
      return qrSvg(href);
    } catch {
      return "";
    }
  }, [href]);

  if (!href || !markup) return null;

  return (
    <aside className="w-40 shrink-0 sm:w-44">
      <div className="rounded-[1.25rem] border border-ink/10 bg-mist/80 px-3.5 py-3.5">
        <p className="text-xs font-medium uppercase tracking-[0.16em] text-mute">On a phone</p>
        <a
          href={href}
          target="_blank"
          rel="noreferrer"
          className="mt-3 block rounded-xl bg-white p-2 outline-none ring-ink/15 transition hover:ring-4 focus-visible:ring-4"
          aria-label={`Open the live status for ${ticket.id}`}
        >
          <span className="block aspect-square" dangerouslySetInnerHTML={{ __html: markup }} />
        </a>
        <p className="mt-2.5 text-center text-xs leading-5 text-mute">Scan for the live status and details.</p>
      </div>
    </aside>
  );
}
