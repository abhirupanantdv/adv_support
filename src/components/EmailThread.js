import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { MediaLightbox } from "@/components/MediaPreview";
import { ThreadNotices } from "@/components/ResolutionChoice";
import { IconClip, IconSend, pagePad } from "@/components/ui";
import { formatClock } from "@/lib/tickets";

const MAX_FILES = 4;
const PHOTO_LIMIT = 10 * 1024 * 1024;
const FILE_LIMIT = 25 * 1024 * 1024;

export default function EmailThread({ ticket, now, onSend, variant = "embedded", logTour, composeTour }) {
  const [draft, setDraft] = useState("");
  const [quote, setQuote] = useState(null);
  const [photos, setPhotos] = useState([]);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const [open, setOpen] = useState(null);
  const logRef = useRef(null);
  const photosRef = useRef(photos);
  photosRef.current = photos;

  const messages = presentMessages(ticket.messages);
  const tail = messages[messages.length - 1];
  const tailKey = `${ticket.id}:${messages.length}:${tail?.id || ""}:${ticket.status || ""}:${ticket.cancellationState || ""}`;

  useLayoutEffect(() => {
    const log = logRef.current;
    if (!log) return;
    log.scrollTop = log.scrollHeight;
  }, [tailKey]);

  useEffect(() => {
    setQuote(null);
    setDraft("");
    clearPhotos();
  }, [ticket.id]);

  useEffect(() => {
    return () => {
      photosRef.current.forEach((item) => URL.revokeObjectURL(item.url));
    };
  }, []);

  function addPhotos(list) {
    const problems = [];
    const next = [...photosRef.current];
    for (const file of Array.from(list || [])) {
      if (next.length >= MAX_FILES) {
        problems.push(`You can add up to ${MAX_FILES} files.`);
        break;
      }
      if (!file?.size) {
        problems.push("That file did not come through. Choose it again.");
        continue;
      }
      const kind = fileKind(file);
      if (!kind) {
        problems.push(`${file.name || "That file"} cannot be added.`);
        continue;
      }
      const limit = kind === "image" ? PHOTO_LIMIT : FILE_LIMIT;
      if (file.size > limit) {
        problems.push(`${file.name || "That file"} is too large. Photos must be under 10 MB. Other files must be under 25 MB.`);
        continue;
      }
      const duplicate = next.some((item) => item.file.name === file.name && item.file.size === file.size && item.file.lastModified === file.lastModified);
      if (duplicate) continue;
      next.push({ id: `${file.name}-${file.size}-${file.lastModified}-${next.length}`, file, url: URL.createObjectURL(file), kind });
    }
    photosRef.current = next;
    setPhotos(next);
    if (problems[0]) setError(problems[0]);
    else setError("");
  }

  function removePhoto(id) {
    const next = photosRef.current.filter((item) => {
      if (item.id !== id) return true;
      URL.revokeObjectURL(item.url);
      return false;
    });
    photosRef.current = next;
    setPhotos(next);
  }

  function clearPhotos() {
    photosRef.current.forEach((item) => URL.revokeObjectURL(item.url));
    photosRef.current = [];
    setPhotos([]);
  }

  async function submit(event) {
    event.preventDefault();
    const text = draft.trim();
    if ((!text && photos.length === 0) || sending) return;
    setSending(true);
    setError("");
    try {
      const quoted = quote ? `> [${quote.id}] ${quote.text.replace(/[\r\n]+/g, " ").trim().slice(0, 180) || "Message"}\n` : "";
      await onSend(ticket.id, `${quoted}${text}`.trim(), photos.map((item) => item.file), quote?.id || "");
      setDraft("");
      setQuote(null);
      clearPhotos();
    } catch (err) {
      setError(err?.message || "Could not send the reply.");
    } finally {
      setSending(false);
    }
  }

  const page = variant === "page";
  const desk = variant === "desk";
  const canSend = Boolean(draft.trim() || photos.length);
  const logClass = desk
    ? "thread-log flex min-h-0 flex-1 flex-col px-4 py-4"
    : page
      ? `${pagePad} thread-log flex min-h-0 flex-1 flex-col py-5`
      : "thread-log flex min-h-[22rem] max-h-[32rem] flex-col";

  return (
    <div className={page || desk ? "flex min-h-0 min-w-0 flex-1 flex-col" : ""}>
      <div ref={logRef} data-tour={logTour || undefined} role="log" aria-label="Conversation" className={logClass}>
        <div className="mt-auto flex flex-col">
          {messages.length ? (
            messages.map((message, index) => {
              if (message.kind === "alert") return <ThreadAlert key={message.id} message={message} />;
              const prev = messages[index - 1];
              const next = messages[index + 1];
              const mine = message.from === "you";
              const clustered = continuesCluster(message, next);
              const lastBubble = [...messages].reverse().find((item) => item.kind !== "alert");
              return (
                <div key={message.id} className={clustered ? "mb-0.5" : "mb-2"}>
                  {needsStamp(prev, message, now) ? <p className="py-2 text-center text-[11px] font-medium text-[#8E8E93]">{chatStamp(message.at)}</p> : null}
                  <ThreadMessage
                    message={message}
                    tail={!clustered}
                    onOpen={setOpen}
                    onReply={() => {
                      setQuote({
                        id: message.id,
                        text: quoteText(message),
                        author: message.from === "you" ? "You" : message.author?.trim() || "Service management",
                      });
                      document.getElementById(`reply-${ticket.id}`)?.focus();
                    }}
                    onImageLoad={() => pinLog(logRef.current, message.id === tail?.id)}
                  />
                  {message.id === lastBubble?.id ? (
                    <p className={`mt-1 px-2 text-[11px] text-[#8E8E93] ${mine ? "text-right" : "text-left"}`}>{formatClock(message.at, now)}</p>
                  ) : null}
                </div>
              );
            })
          ) : (
            <p className="py-8 text-center text-sm text-[#8E8E93]">No replies yet. Write the first one below.</p>
          )}
          <ThreadNotices ticket={ticket} />
        </div>
      </div>
      <form
        data-tour={composeTour || undefined}
        onSubmit={submit}
        className={page ? `${pagePad} shrink-0 py-2` : "shrink-0 px-2 py-2"}
      >
        {error ? <p className="mb-1 px-2 text-xs text-danger">{error}</p> : null}
        {photos.length ? (
          <div className="mb-1.5 flex gap-2 overflow-x-auto px-1">
            {photos.map((item) => (
              <PendingFile key={item.id} item={item} compact onRemove={() => removePhoto(item.id)} />
            ))}
          </div>
        ) : null}
        {quote ? <QuoteBar quote={quote} onClear={() => setQuote(null)} /> : null}
        <div className="flex items-center gap-2">
          <label className="grid size-8 shrink-0 cursor-pointer place-items-center rounded-full bg-[#E5E5EA] text-[#3A3A3C] hover:bg-[#D8D8DE]">
            <input
              type="file"
              multiple
              className="sr-only"
              disabled={sending}
              onChange={(event) => {
                const input = event.currentTarget;
                addPhotos(input.files);
                input.value = "";
              }}
            />
            <IconClip className="size-4" />
            <span className="sr-only">Add file</span>
          </label>
          <label className="sr-only" htmlFor={`reply-${ticket.id}`}>
            Reply about {ticket.subject}
          </label>
          <input
            id={`reply-${ticket.id}`}
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onPaste={(event) => {
              const files = pastedFiles(event.clipboardData);
              if (!files.length) return;
              event.preventDefault();
              addPhotos(files);
            }}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                event.currentTarget.form?.requestSubmit();
              }
            }}
            placeholder="Message"
            aria-invalid={error ? true : undefined}
            className="h-9 min-w-0 flex-1 rounded-full border border-[#D1D1D6] bg-white px-4 text-[15px] text-[#1C1C1E] outline-none placeholder:text-[#8E8E93]"
            disabled={sending}
          />
          <button
            type="submit"
            className="grid size-8 shrink-0 place-items-center rounded-full bg-[#007AFF] text-white disabled:opacity-40 max-lg:mr-14"
            disabled={sending || !canSend}
            aria-label={sending ? "Sending" : "Send"}
          >
            <IconSend className="size-4" />
          </button>
        </div>
      </form>
      {open ? <MediaLightbox item={open} onClose={() => setOpen(null)} /> : null}
    </div>
  );
}

function continuesCluster(current, next) {
  if (!next || next.kind === "alert" || next.from !== current.from) return false;
  const start = new Date(current.at).getTime();
  const end = new Date(next.at).getTime();
  if (Number.isNaN(start) || Number.isNaN(end)) return true;
  if (new Date(current.at).toDateString() !== new Date(next.at).toDateString()) return false;
  return end - start <= 20 * 60 * 1000;
}

function needsStamp(prev, message, now) {
  if (now && new Date(message.at).toDateString() === new Date(now).toDateString()) return false;
  if (!prev || prev.kind === "alert") return true;
  return new Date(prev.at).toDateString() !== new Date(message.at).toDateString();
}

function chatStamp(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric" }).format(date);
}

function ThreadAlert({ message }) {
  const text = message.text?.trim();
  if (!text) return null;
  return <p className="px-6 py-2 text-center text-[11px] leading-4 text-[#8E8E93]">{text}</p>;
}

function QuoteBar({ quote, onClear }) {
  return (
    <div className="mb-1.5 flex items-center gap-2 rounded-2xl bg-[#E5E5EA] px-3 py-1.5">
      <div className="min-w-0 flex-1 border-l-2 border-[#007AFF] pl-2">
        <p className="truncate text-[11px] font-semibold text-[#007AFF]">{quote.author || "Reply"}</p>
        <p className="truncate text-xs text-[#3A3A3C]">{quote.text}</p>
      </div>
      <button type="button" onClick={onClear} aria-label="Clear reply" className="grid size-6 shrink-0 place-items-center rounded-full text-sm text-[#3A3A3C] hover:bg-black/5">
        ×
      </button>
    </div>
  );
}

const REPLY_LINE = /^> \[([\w.-]{1,140})\] ([^\n]*)\n?/;

function presentMessages(raw) {
  const rows = (raw || [])
    .filter((message) => message.kind === "alert" || (message.from !== "system" && (message.text?.trim() || message.images?.length || message.replyTo?.id)))
    .slice()
    .sort((a, b) => new Date(a.at) - new Date(b.at));
  const byId = new Map(rows.map((message) => [message.id, message]));
  return rows.map((message) => {
    const match = REPLY_LINE.exec(message.text || "");
    let text = message.text || "";
    let replyTo = message.replyTo?.text || message.replyTo?.id ? { ...message.replyTo } : null;
    if (match) {
      text = text.slice(match[0].length);
      const target = byId.get(match[1]);
      const author = target ? (target.from === "you" ? "You" : target.author?.trim() || "Service management") : replyTo?.author || "";
      replyTo = {
        id: replyTo?.id || match[1],
        text: replyTo?.text || match[2].trim() || "Message",
        author: replyTo?.author || author,
      };
    } else if (replyTo?.id && !replyTo.author) {
      const target = byId.get(replyTo.id);
      if (target) replyTo.author = target.from === "you" ? "You" : target.author?.trim() || "Service management";
    }
    return { ...message, text, replyTo };
  });
}

function quoteText(message) {
  const text = message.text?.trim();
  if (text) return text;
  return message.images?.length ? "Attachment" : "Message";
}

function showQuoted(id) {
  document.getElementById(`thread-message-${id}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
}

function ThreadMessage({ message, tail, onOpen, onReply, onImageLoad }) {
  const mine = message.from === "you";
  const images = Array.isArray(message.images) ? message.images.filter((image) => image?.url || image?.id) : [];
  const quoted = message.replyTo?.id ? message.replyTo : null;
  const text = message.text?.trim() || "";
  const bubble = mine
    ? `bg-[#007AFF] text-white ${tail ? "rounded-br-md" : "rounded-br-[18px]"}`
    : `bg-[#E5E5EA] text-[#1C1C1E] ${tail ? "rounded-bl-md" : "rounded-bl-[18px]"}`;
  return (
    <article id={`thread-message-${message.id}`} className={`group flex items-end gap-1.5 ${mine ? "justify-end" : "justify-start"}`}>
      {mine ? (
        <button type="button" onClick={onReply} className="mb-1 shrink-0 text-[11px] text-[#8E8E93] opacity-0 transition hover:underline group-hover:opacity-100 [@media(hover:none)]:opacity-100">
          Reply
        </button>
      ) : null}
      <div className={`max-w-[min(100%,20rem)] rounded-[18px] px-3 py-1.5 ${bubble}`}>
        {quoted ? (
          <button
            type="button"
            onClick={() => showQuoted(quoted.id)}
            className={`mb-1 block w-full rounded-lg border-l-2 px-2 py-1 text-left ${mine ? "border-white/80 bg-black/15 text-white" : "border-[#007AFF] bg-white/70 text-[#1C1C1E]"}`}
          >
            {quoted.author ? <span className={`block text-[11px] font-semibold ${mine ? "text-white" : "text-[#007AFF]"}`}>{quoted.author}</span> : null}
            <span className="line-clamp-2 text-xs leading-4 opacity-80">{quoted.text || "Message"}</span>
          </button>
        ) : null}
        {text ? <p className="whitespace-pre-wrap text-[15px] leading-5">{text}</p> : null}
        {images.length ? (
          <div className={`flex flex-col gap-1.5 ${text || quoted ? "mt-1.5" : ""}`}>
            {images.map((image) =>
              image.kind === "video" ? (
                <video key={image.id || image.url} src={imageSrc(image)} controls playsInline onLoadedData={onImageLoad} className="max-h-48 max-w-full rounded-xl bg-black" />
              ) : image.kind === "file" ? (
                <a key={image.id || image.url} href={imageSrc(image)} download={image.name || ""} className={`truncate text-sm underline ${mine ? "text-white" : "text-[#007AFF]"}`}>
                  {image.name || "File"}
                </a>
              ) : (
                <button key={image.id || image.url} type="button" className="block" onClick={() => onOpen({ ...image, url: imageSrc(image), kind: "image" })}>
                  <img src={imageSrc(image)} alt={image.name || "Photo"} onLoad={onImageLoad} className="max-h-48 max-w-full rounded-xl object-contain" />
                </button>
              ),
            )}
          </div>
        ) : null}
      </div>
      {mine ? null : (
        <button type="button" onClick={onReply} className="mb-1 shrink-0 text-[11px] text-[#8E8E93] opacity-0 transition hover:underline group-hover:opacity-100 [@media(hover:none)]:opacity-100">
          Reply
        </button>
      )}
    </article>
  );
}

function pinLog(log, stick) {
  if (!log || !stick) return;
  log.scrollTop = log.scrollHeight;
}

function imageSrc(image) {
  if (!import.meta.env.PROD && image?.id) return `/api/erp/file?name=${encodeURIComponent(image.id)}`;
  return image?.url || "";
}

function PendingFile({ item, compact = false, onRemove }) {
  const name = item.file.name || "File";
  return (
    <span className="relative shrink-0">
      {item.kind === "image" ? (
        <img src={item.url} alt="" className={compact ? "size-10 rounded-lg object-cover" : "size-16 rounded-xl bg-mist object-cover"} />
      ) : (
        <span
          title={name}
          className={`flex items-center justify-center bg-mist font-semibold tracking-wide text-mute ${compact ? "size-10 rounded-lg px-1 text-[9px]" : "h-16 max-w-40 rounded-xl px-3 text-xs"}`}
        >
          <span className="truncate">{compact ? fileMark(name) : name}</span>
        </span>
      )}
      <button
        type="button"
        className={`absolute flex items-center justify-center rounded-full bg-ink text-paper ${compact ? "-right-1 -top-1 size-4 text-[10px]" : "-right-1.5 -top-1.5 size-5 text-[11px]"}`}
        onClick={onRemove}
        aria-label={`Remove ${name}`}
      >
        ×
      </button>
    </span>
  );
}

function fileKind(file) {
  const name = String(file.name || "").toLowerCase();
  const type = String(file.type || "").toLowerCase();
  if (type === "image/svg+xml" || name.endsWith(".svg")) return "";
  if (type.startsWith("image/") || /\.(png|jpe?g|gif|webp|bmp|heic|heif)$/.test(name)) return "image";
  if (type.startsWith("video/") || /\.(mp4|webm|mov|m4v|ogg|3gp|mkv|avi)$/.test(name)) return "video";
  return "file";
}

function fileMark(name) {
  const base = String(name || "");
  const dot = base.lastIndexOf(".");
  if (dot <= 0 || dot === base.length - 1) return "FILE";
  return base.slice(dot + 1, dot + 5).toUpperCase();
}

function pastedFiles(clipboard) {
  return Array.from(clipboard?.items || [])
    .filter((item) => item.kind === "file")
    .map((item) => item.getAsFile())
    .filter(Boolean);
}
