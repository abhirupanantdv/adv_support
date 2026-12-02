import { useMemo } from "react";
import { qrSvg, statusPageHref } from "@/lib/qr";

export default function TicketQr({ ticket, className = "" }) {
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
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className={`block overflow-hidden rounded-lg bg-white outline-none ring-ink/15 transition hover:ring-4 focus-visible:ring-4 ${className || "w-full max-w-40 sm:max-w-44"}`}
      aria-label={`Open the live status for ${ticket.id}`}
    >
      <span className="block aspect-square" dangerouslySetInnerHTML={{ __html: markup }} />
    </a>
  );
}
