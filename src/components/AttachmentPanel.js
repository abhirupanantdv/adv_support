import { useState } from "react";
import { MediaLightbox } from "@/components/MediaPreview";
import { IconSearch, fieldClass } from "@/components/ui";

const FILTERS = [
  { id: "all", label: "All" },
  { id: "you", label: "Yours" },
  { id: "desk", label: "Desk" },
];

export default function AttachmentPanel({ items, hideHeader = false }) {
  const files = items || [];
  const [query, setQuery] = useState("");
  const [source, setSource] = useState("all");
  const [open, setOpen] = useState(null);
  const needle = query.trim().toLowerCase();

  const counts = {
    all: files.length,
    you: files.filter((item) => item.source === "you").length,
    desk: files.filter((item) => item.source !== "you").length,
  };

  const visible = files.filter((item) => {
    if (source === "you" && item.source !== "you") return false;
    if (source === "desk" && item.source === "you") return false;
    if (!needle) return true;
    return String(item.name || "").toLowerCase().includes(needle);
  });

  return (
    <div className="flex min-h-0 flex-col">
      {hideHeader ? null : (
        <>
          <div className="flex items-center justify-between gap-3">
            <h2 className="text-sm font-semibold">Files</h2>
            <span className="rounded-full bg-surface px-2.5 py-1 text-xs tabular-nums text-mute">
              {files.length === 1 ? "1 file" : `${files.length} files`}
            </span>
          </div>
          <p className="mt-1 text-xs leading-5 text-mute">Yours, and files the service desk sent.</p>
        </>
      )}

      {!files.length ? (
        <p className="mt-4 rounded-2xl border border-dashed border-ink/15 bg-surface/70 px-3 py-8 text-center text-sm leading-6 text-mute">
          Nothing attached yet.
        </p>
      ) : (
        <>
          <label className="relative mt-4 block">
            <span className="sr-only">Search files</span>
            <IconSearch className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-mute" />
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search files"
              className={`${fieldClass} bg-surface py-2 pl-9 text-sm`}
            />
          </label>
          <div className="mt-3 grid grid-cols-3 gap-1 rounded-xl bg-surface p-1" role="group" aria-label="Filter files">
            {FILTERS.map((filter) => {
              const active = source === filter.id;
              return (
                <button
                  key={filter.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setSource(filter.id)}
                  className={`rounded-lg px-1 py-1.5 text-center text-xs font-medium transition ${
                    active ? "bg-ink text-paper" : "text-mute hover:text-ink"
                  }`}
                >
                  <span className="block truncate">{filter.label}</span>
                  <span className={`tabular-nums ${active ? "text-paper/70" : "text-mute"}`}>{counts[filter.id]}</span>
                </button>
              );
            })}
          </div>

          {visible.length ? (
            <ul className="hide-scroll mt-3 space-y-2">
              {visible.map((item) => (
                <AttachmentRow key={item.id || item.url || item.name} item={item} onView={() => setOpen(item)} />
              ))}
            </ul>
          ) : (
            <p className="mt-3 rounded-2xl border border-dashed border-ink/15 bg-surface/70 px-3 py-8 text-center text-sm text-mute">
              {needle ? "No files match that search." : "No files in this group."}
            </p>
          )}
        </>
      )}

      {open ? <MediaLightbox item={open} onClose={() => setOpen(null)} /> : null}
    </div>
  );
}

function AttachmentRow({ item, onView }) {
  const yours = item.source === "you";
  const previewable = item.kind === "image" || item.kind === "video";
  const meta = [formatSize(item.size), formatWhen(item.createdAt)].filter(Boolean).join(" · ");

  return (
    <li className="rounded-xl border border-ink/10 bg-surface p-2.5">
      <div className="flex items-start gap-2.5">
        <FileMark item={item} />
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium" title={item.name || "File"}>
            {item.name || "File"}
          </p>
          <p className="mt-0.5 truncate text-xs text-mute">{[yours ? "You" : "Service desk", meta].filter(Boolean).join(" · ")}</p>
          <div className="mt-1.5 flex items-center gap-3">
            {previewable ? (
              <button type="button" className="text-xs text-mute underline-offset-2 hover:text-ink hover:underline" onClick={onView}>
                View
              </button>
            ) : null}
            {item.url ? (
              <a href={item.url} download={item.name || ""} className="text-xs text-mute underline-offset-2 hover:text-ink hover:underline">
                Download
              </a>
            ) : null}
          </div>
        </div>
      </div>
    </li>
  );
}

function FileMark({ item }) {
  if (item.kind === "image" && item.url) {
    return <img src={item.url} alt="" className="size-10 shrink-0 rounded-lg bg-mist object-cover" />;
  }
  if (item.kind === "video" && item.url) {
    return (
      <video src={previewSrc(item.url)} muted playsInline preload="metadata" className="size-10 shrink-0 rounded-lg bg-ink object-cover" />
    );
  }
  return (
    <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-mist px-1 text-[10px] font-semibold tracking-wide text-mute">
      {fileMark(item.name)}
    </span>
  );
}

function fileMark(name) {
  const base = String(name || "");
  const dot = base.lastIndexOf(".");
  if (dot <= 0 || dot === base.length - 1) return "FILE";
  return base.slice(dot + 1, dot + 5).toUpperCase();
}

function formatSize(bytes) {
  const size = Number(bytes) || 0;
  if (size <= 0) return "";
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${Math.max(1, Math.round(size / 1024))} KB`;
  const mb = size / (1024 * 1024);
  return mb >= 10 ? `${Math.round(mb)} MB` : `${mb.toFixed(1)} MB`;
}

function formatWhen(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", year: "numeric" }).format(date);
}

function previewSrc(url) {
  if (!url || url.startsWith("blob:") || url.includes("#")) return url;
  return `${url}#t=0.1`;
}
