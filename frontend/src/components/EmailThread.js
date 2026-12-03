import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { MediaLightbox } from "@/components/MediaPreview";
import { IconClip, IconSend, alertClass, fieldClass, fieldErrorClass, pagePad, primaryBtn } from "@/components/ui";
import { formatClock } from "@/lib/tickets";

const MAX_FILES = 4;
const PHOTO_LIMIT = 10 * 1024 * 1024;
const FILE_LIMIT = 25 * 1024 * 1024;

export default function EmailThread({ ticket, now, onSend, variant = "embedded", logTour, composeTour, preface = null }) {
  const [draft, setDraft] = useState("");
  const [photos, setPhotos] = useState([]);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const [open, setOpen] = useState(null);
  const logRef = useRef(null);
  const boxRef = useRef(null);
  const photosRef = useRef(photos);
  photosRef.current = photos;

  const messages = ticket.messages
    .filter((message) => message.from !== "system" && (message.text?.trim() || message.images?.length))
    .slice()
    .sort((a, b) => new Date(a.at) - new Date(b.at));
  const tail = messages[messages.length - 1];
  const tailKey = `${ticket.id}:${messages.length}:${tail?.id || ""}`;

  useLayoutEffect(() => {
    const log = logRef.current;
    if (!log) return;
    log.scrollTop = log.scrollHeight;
  }, [tailKey]);

  useEffect(() => {
    if (boxRef.current && draft === "") boxRef.current.style.height = "auto";
  }, [draft]);

  useEffect(() => {
    return () => {
      photosRef.current.forEach((item) => URL.revokeObjectURL(item.url));
    };
  }, []);

  function resize(event) {
    const el = event.currentTarget;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 128)}px`;
  }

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
      await onSend(ticket.id, text, photos.map((item) => item.file));
      setDraft("");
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
        {preface}
        <div className="mt-auto flex flex-col gap-3">
          {messages.length ? (
            messages.map((message) => (
              <ThreadMessage key={message.id} message={message} now={now} onOpen={setOpen} onImageLoad={() => pinLog(logRef.current, message.id === tail?.id)} />
            ))
          ) : (
            <p className="py-8 text-center text-sm text-mute">No replies yet. Write the first one below.</p>
          )}
        </div>
      </div>
      {desk ? (
        <form data-tour={composeTour || undefined} onSubmit={submit} className="hide-scroll flex h-[76px] shrink-0 items-center gap-2 overflow-x-auto border-t border-accent/35 bg-accent/[0.08] px-3">
          {photos.map((item) => (
            <PendingFile key={item.id} item={item} compact onRemove={() => removePhoto(item.id)} />
          ))}
          <label className="grid size-10 shrink-0 cursor-pointer place-items-center rounded-full text-mute hover:bg-mist hover:text-ink">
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
            placeholder={error || "Write a reply…"}
            aria-invalid={error ? true : undefined}
            className={`${fieldClass} h-11 min-w-0 flex-1 bg-white ${error ? fieldErrorClass : ""}`}
            disabled={sending}
          />
          <button type="submit" className={`${primaryBtn} h-11 shrink-0 px-3`} disabled={sending || !canSend} aria-label={sending ? "Sending" : "Send"}>
            <IconSend className="size-4" />
          </button>
          {error ? (
            <p role="alert" className="sr-only">
              {error}
            </p>
          ) : null}
        </form>
      ) : (
      <form
        data-tour={composeTour || undefined}
        onSubmit={submit}
        className={page ? `${pagePad} shrink-0 border-t border-ink/10 py-3` : "mt-5 border-t border-ink/10 pt-4"}
      >
        {photos.length ? (
          <ul className="mb-3 flex flex-wrap gap-2">
            {photos.map((item) => (
              <li key={item.id}>
                <PendingFile item={item} onRemove={() => removePhoto(item.id)} />
              </li>
            ))}
          </ul>
        ) : null}
        <label className="sr-only" htmlFor={`reply-${ticket.id}`}>
          Reply about {ticket.subject}
        </label>
        <textarea
          id={`reply-${ticket.id}`}
          ref={boxRef}
          rows={3}
          value={draft}
          onChange={(event) => {
            setDraft(event.target.value);
            resize(event);
          }}
          onPaste={(event) => {
            const files = pastedFiles(event.clipboardData);
            if (!files.length) return;
            event.preventDefault();
            addPhotos(files);
          }}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey && window.matchMedia("(min-width: 768px)").matches) {
              event.preventDefault();
              event.currentTarget.form?.requestSubmit();
            }
          }}
          placeholder="Write a reply…"
          className={`${fieldClass} max-h-32 resize-none bg-white`}
          disabled={sending}
        />
        <div className="mt-3 flex items-center justify-between gap-3">
          <div className="flex min-w-0 items-center gap-3">
            <label className="inline-flex shrink-0 cursor-pointer items-center gap-1.5 rounded-full border border-ink/15 bg-surface px-3 py-2 text-sm text-ink transition hover:bg-ink/[0.04]">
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
              File
            </label>
            {error ? (
              <p role="alert" className={`min-w-0 ${alertClass}`}>
                {error}
              </p>
            ) : (
              <p className="min-w-0 text-xs text-mute">Enter to send · Shift+Enter for a new line</p>
            )}
          </div>
          <button
            type="submit"
            className={`${primaryBtn} shrink-0`}
            disabled={sending || !canSend}
          >
            <IconSend className="size-4" />
            {sending ? "Sending" : "Send"}
          </button>
        </div>
      </form>
      )}
      {open ? <MediaLightbox item={open} onClose={() => setOpen(null)} /> : null}
    </div>
  );
}

function ThreadMessage({ message, now, onOpen, onImageLoad }) {
  const mine = message.from === "you";
  const agent = !mine && message.author?.trim() ? message.author.trim() : "";
  const images = Array.isArray(message.images) ? message.images.filter((image) => image?.url || image?.id) : [];
  return (
    <article className={`flex ${mine ? "justify-end" : "justify-start"}`}>
      <div className={`max-w-[min(100%,28rem)] rounded-2xl px-4 py-3 ${mine ? "rounded-br-md bg-accent text-white" : "rounded-bl-md bg-mist text-ink"}`}>
        <p className={`text-xs ${mine ? "text-white/75" : "text-mute"}`}>
          <span className={`font-medium ${mine ? "text-white" : "text-ink"}`}>{mine ? "You" : "Service management"}</span>
          {agent ? ` · ${agent}` : ""}
          {" · "}
          {formatClock(message.at, now)}
        </p>
        {message.text?.trim() ? <p className="mt-1.5 whitespace-pre-wrap text-sm leading-6">{message.text}</p> : null}
        {images.length ? (
          <div className={`mt-2 flex flex-wrap gap-2 ${mine ? "justify-end" : ""}`}>
            {images.map((image) =>
              image.kind === "video" ? (
                <video
                  key={image.id || image.url}
                  src={imageSrc(image)}
                  controls
                  playsInline
                  onLoadedData={onImageLoad}
                  className="max-h-48 max-w-full rounded-xl bg-ink"
                />
              ) : image.kind === "file" ? (
                <a
                  key={image.id || image.url}
                  href={imageSrc(image)}
                  download={image.name || ""}
                  className={`inline-flex max-w-full items-center rounded-xl px-3 py-2 text-sm underline-offset-2 hover:underline ${mine ? "bg-white/15 text-white" : "bg-white text-ink"}`}
                >
                  <span className="truncate">{image.name || "File"}</span>
                </a>
              ) : (
                <button key={image.id || image.url} type="button" className="block max-w-full" onClick={() => onOpen({ ...image, url: imageSrc(image), kind: "image" })}>
                  <img src={imageSrc(image)} alt={image.name || "Photo"} onLoad={onImageLoad} className="max-h-48 max-w-full rounded-xl bg-white object-contain" />
                </button>
              )
            )}
          </div>
        ) : null}
      </div>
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
