import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { MediaLightbox } from "@/components/MediaPreview";
import { IconImage, IconSend, fieldClass, pagePad } from "@/components/ui";
import { formatClock } from "@/lib/tickets";

const MAX_PHOTOS = 4;
const PHOTO_LIMIT = 10 * 1024 * 1024;

export default function EmailThread({ ticket, now, onSend, variant = "embedded", logTour, composeTour }) {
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
      if (next.length >= MAX_PHOTOS) {
        problems.push(`You can add up to ${MAX_PHOTOS} photos.`);
        break;
      }
      if (!file?.size) {
        problems.push("That photo did not come through. Choose it again.");
        continue;
      }
      if (!isPhoto(file)) {
        problems.push(`${file.name || "That file"} is not a photo.`);
        continue;
      }
      if (file.size > PHOTO_LIMIT) {
        problems.push(`${file.name || "That photo"} is too large. Each photo must be under 10 MB.`);
        continue;
      }
      const duplicate = next.some((item) => item.file.name === file.name && item.file.size === file.size && item.file.lastModified === file.lastModified);
      if (duplicate) continue;
      next.push({ id: `${file.name}-${file.size}-${file.lastModified}-${next.length}`, file, url: URL.createObjectURL(file) });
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
  const canSend = Boolean(draft.trim() || photos.length);

  return (
    <div className={page ? "flex min-h-0 min-w-0 flex-1 flex-col" : ""}>
      <div
        ref={logRef}
        data-tour={logTour || undefined}
        role="log"
        aria-label="Conversation"
        className={page ? `${pagePad} thread-log flex min-h-0 flex-1 flex-col py-5` : "thread-log flex max-h-[min(28rem,60vh)] flex-col"}
      >
        <div className="mt-auto flex flex-col gap-3">
          {messages.length ? (
            messages.map((message) => (
              <ThreadMessage key={message.id} message={message} now={now} onOpen={setOpen} onImageLoad={() => pinLog(logRef.current, message.id === tail?.id)} />
            ))
          ) : (
            <p className="text-sm text-mute">No replies yet.</p>
          )}
        </div>
      </div>
      <form
        data-tour={composeTour || undefined}
        onSubmit={submit}
        className={page ? `${pagePad} shrink-0 border-t border-ink/10 py-3` : "mt-5 border-t border-ink/10 pt-4"}
      >
        {photos.length ? (
          <ul className="mb-3 flex flex-wrap gap-2">
            {photos.map((item) => (
              <li key={item.id} className="relative">
                <img src={item.url} alt={item.file.name || "Photo"} className="size-16 rounded-xl bg-mist object-cover" />
                <button
                  type="button"
                  className="absolute -right-1.5 -top-1.5 flex size-5 items-center justify-center rounded-full bg-ink text-[11px] text-paper"
                  onClick={() => removePhoto(item.id)}
                  aria-label={`Remove ${item.file.name || "photo"}`}
                >
                  ×
                </button>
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
            const files = pastedPhotos(event.clipboardData);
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
          className={`${fieldClass} max-h-32 resize-none bg-mist`}
          disabled={sending}
        />
        <div className="mt-3 flex items-center justify-between gap-3">
          <div className="flex min-w-0 items-center gap-3">
            <label className="inline-flex shrink-0 cursor-pointer items-center gap-1.5 rounded-full border border-ink/15 bg-surface px-3 py-2 text-sm text-ink transition hover:bg-ink/[0.04]">
              <input
                type="file"
                accept="image/png,image/jpeg,image/gif,image/webp,image/bmp,image/heic,image/heif"
                multiple
                className="sr-only"
                disabled={sending}
                onChange={(event) => {
                  const input = event.currentTarget;
                  addPhotos(input.files);
                  input.value = "";
                }}
              />
              <IconImage className="size-4" />
              Photo
            </label>
            <p className={`min-w-0 text-xs ${error ? "text-ink" : "text-mute"}`}>{error || "Enter to send · Shift+Enter for a new line"}</p>
          </div>
          <button
            type="submit"
            className="inline-flex shrink-0 items-center gap-2 rounded-full bg-ink px-4 py-2 text-sm font-medium text-paper transition hover:bg-ink-soft disabled:opacity-40"
            disabled={sending || !canSend}
          >
            <IconSend className="size-4" />
            {sending ? "Sending" : "Send"}
          </button>
        </div>
      </form>
      {open ? <MediaLightbox item={open} onClose={() => setOpen(null)} /> : null}
    </div>
  );
}

function ThreadMessage({ message, now, onOpen, onImageLoad }) {
  const mine = message.from === "you";
  const agent = !mine && message.author?.trim() ? message.author.trim() : "";
  const images = Array.isArray(message.images) ? message.images.filter((image) => image?.url || image?.id) : [];
  return (
    <article className={`rounded-2xl px-4 py-3.5 ${mine ? "bg-cyan/15" : "bg-amber/20"}`}>
      <p className="text-xs text-mute">
        <span className="font-medium text-ink">{mine ? "You" : "Service management"}</span>
        {agent ? ` · ${agent}` : ""}
        {" · "}
        {formatClock(message.at, now)}
      </p>
      {message.text?.trim() ? <p className="mt-2 max-w-3xl whitespace-pre-wrap text-sm leading-7 text-ink">{message.text}</p> : null}
      {images.length ? (
        <div className="mt-2 flex flex-wrap gap-2">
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
            ) : (
              <button key={image.id || image.url} type="button" className="block max-w-full" onClick={() => onOpen({ ...image, url: imageSrc(image), kind: "image" })}>
                <img src={imageSrc(image)} alt={image.name || "Photo"} onLoad={onImageLoad} className="max-h-48 max-w-full rounded-xl bg-mist object-contain" />
              </button>
            )
          )}
        </div>
      ) : null}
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

function isPhoto(file) {
  const type = String(file.type || "").toLowerCase();
  if (type === "image/svg+xml") return false;
  if (type.startsWith("image/")) return true;
  return /\.(png|jpe?g|gif|webp|bmp|heic|heif)$/i.test(file.name || "");
}

function pastedPhotos(clipboard) {
  return Array.from(clipboard?.items || [])
    .filter((item) => item.kind === "file")
    .map((item) => item.getAsFile())
    .filter((file) => file && isPhoto(file));
}
