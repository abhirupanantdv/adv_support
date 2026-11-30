import { useEffect, useImperativeHandle, useRef, useState } from "react";

const PILL =
  "inline-flex cursor-pointer items-center rounded-full border border-ink/15 bg-paper px-3 py-1.5 text-xs font-medium hover:bg-ink/[0.04] disabled:cursor-not-allowed disabled:opacity-40";

const INSECURE_CAPTURE =
  "Screen capture is blocked on this address. Open the site with HTTPS and try again.";

function bridgeOrigin() {
  return window.location.origin;
}

export function ScreenCapture({ captureRef, disabled, maxBytes, onCapture, onError, children }) {
  const [phase, setPhase] = useState("");
  const [seconds, setSeconds] = useState(0);
  const [bridgeOpen, setBridgeOpen] = useState(false);
  const sessionRef = useRef(null);
  const bridgeRef = useRef(null);

  useImperativeHandle(captureRef, () => ({
    finish() {
      return bridgeRef.current?.stopAndWait() || sessionRef.current?.stopAndWait() || Promise.resolve();
    },
  }));

  useEffect(() => {
    return () => {
      sessionRef.current?.cancel();
      bridgeRef.current?.cancel();
    };
  }, []);

  useEffect(() => {
    if (disabled) sessionRef.current?.stopAndWait();
  }, [disabled]);

  function openBridge(mode) {
    const origin = bridgeOrigin();
    const popup = window.open(
      `${origin}/assets/ticket_system/capture.html?v=2`,
      "ticket-screen-capture",
      "popup=yes,width=460,height=360",
    );
    if (!popup) {
      onError("The screen capture window was blocked. Allow pop-ups for this site, then try again.");
      return;
    }
    setBridgeOpen(true);
    setPhase(mode === "record" ? "starting" : "photo");
    let settled = false;
    let resolveDone = () => {};
    const done = new Promise((resolve) => {
      resolveDone = resolve;
    });
    const ping = setInterval(() => {
      if (popup.closed) {
        finish(null, "Screen capture was cancelled.");
        return;
      }
      popup.postMessage({ type: "ticket-capture-start", mode, maxBytes }, origin);
    }, 400);

    function onMessage(event) {
      if (event.origin !== origin) return;
      clearInterval(ping);
      const data = event.data || {};
      if (data.type === "ticket-capture-recording") {
        setPhase("record");
        setSeconds(data.seconds || 0);
      }
      if (data.type === "ticket-capture-file" && data.buffer) {
        const file = new File([data.buffer], data.name || "screen.png", { type: data.mime || "", lastModified: Date.now() });
        finish(file, "");
      }
      if (data.type === "ticket-capture-error") finish(null, data.message || "Could not capture the screen. Try again.");
    }

    async function finish(file, message) {
      if (settled) return;
      settled = true;
      clearInterval(ping);
      window.removeEventListener("message", onMessage);
      bridgeRef.current = null;
      setBridgeOpen(false);
      setPhase("");
      setSeconds(0);
      if (!popup.closed) popup.close();
      try {
        if (file) await onCapture(file);
        else if (message) onError(message);
      } finally {
        resolveDone();
      }
    }

    window.addEventListener("message", onMessage);
    bridgeRef.current = {
      stopAndWait() {
        try {
          popup.postMessage({ type: "ticket-capture-stop" }, origin);
        } catch {
          /* The capture window is already gone. */
        }
        return Promise.race([done, wait(8000)]);
      },
      cancel() {
        finish(null, "");
      },
    };
  }

  async function capturePhoto() {
    if (disabled || phase) return;
    onError("");
    if (!navigator.mediaDevices?.getDisplayMedia) {
      if (!window.isSecureContext) {
        onError(INSECURE_CAPTURE);
        return;
      }
      openBridge("photo");
      return;
    }
    setPhase("photo");
    let stream;
    try {
      stream = await displayStream({ audio: false, frameRate: 1 });
      const file = await frameFile(stream);
      await onCapture(file);
    } catch (error) {
      onError(captureErrorMessage(error));
    } finally {
      stopStream(stream);
      setPhase("");
    }
  }

  async function startRecording() {
    if (disabled || phase) return;
    onError("");
    const chosen = recorderChoice();
    if (!navigator.mediaDevices?.getDisplayMedia) {
      if (!window.isSecureContext) {
        onError(INSECURE_CAPTURE);
        return;
      }
      openBridge("record");
      return;
    }
    if (!chosen) {
      onError("This browser cannot record the screen from this page.");
      return;
    }
    setPhase("starting");
    let stream;
    try {
      stream = await displayStream({ audio: true, frameRate: 30 });
      const session = beginRecording(stream, {
        maxBytes,
        mime: chosen.mime,
        ext: chosen.ext,
        onTick: setSeconds,
        onFinish: async (file) => {
          if (sessionRef.current === session) sessionRef.current = null;
          setPhase("");
          setSeconds(0);
          await onCapture(file);
        },
        onFail: (message) => {
          if (sessionRef.current === session) sessionRef.current = null;
          setPhase("");
          setSeconds(0);
          onError(message);
        },
      });
      sessionRef.current = session;
      setPhase("record");
    } catch (error) {
      stopStream(stream);
      setPhase("");
      onError(captureErrorMessage(error));
    }
  }

  const locked = disabled || !!phase;

  return (
    <div className="flex w-full flex-col items-center gap-3">
      <div className="flex flex-wrap items-center justify-center gap-2">
        {children}
        <button type="button" className={PILL} disabled={locked} onClick={capturePhoto}>
          {phase === "photo" ? "Capturing…" : "Capture screen"}
        </button>
        <button type="button" className={PILL} disabled={locked} onClick={startRecording}>
          {phase === "starting" ? "Starting…" : "Record screen"}
        </button>
      </div>
      {bridgeOpen && phase !== "record" ? <p className="text-xs text-mute">Choose the screen in the capture window that just opened.</p> : null}
      {phase === "record" ? (
        <div className="flex items-center gap-3 rounded-full border border-ink/15 bg-paper px-3 py-1.5" role="status" aria-live="polite">
          <span className="size-2 animate-pulse rounded-full bg-ink" aria-hidden="true" />
          <span className="text-xs font-medium">Recording {formatClock(seconds)}</span>
          <button
            type="button"
            className="text-xs font-medium underline-offset-2 hover:underline"
            onClick={() => {
              sessionRef.current?.stopAndWait();
              bridgeRef.current?.stopAndWait();
            }}
          >
            Stop and add
          </button>
        </div>
      ) : null}
    </div>
  );
}

function beginRecording(stream, { maxBytes, mime, ext, onTick, onFinish, onFail }) {
  const chunks = [];
  let bytes = 0;
  let discard = false;
  let settled = false;
  let resolveDone = () => {};
  const done = new Promise((resolve) => {
    resolveDone = () => {
      if (settled) return;
      settled = true;
      resolve();
    };
  });
  const options = { videoBitsPerSecond: 1_200_000 };
  if (mime) options.mimeType = mime;
  const recorder = new MediaRecorder(stream, options);
  const started = Date.now();
  const timer = setInterval(() => onTick(Math.floor((Date.now() - started) / 1000)), 500);

  function requestStop() {
    clearInterval(timer);
    if (recorder.state === "inactive") return;
    try {
      recorder.stop();
    } catch {
      resolveDone();
    }
  }

  recorder.ondataavailable = (event) => {
    if (!event.data?.size || discard) return;
    chunks.push(event.data);
    bytes += event.data.size;
    if (maxBytes && bytes >= maxBytes * 0.9) requestStop();
  };

  recorder.onstop = () => {
    clearInterval(timer);
    stopStream(stream);
    if (discard) {
      resolveDone();
      return;
    }
    const type = recorder.mimeType || mime || "video/webm";
    const blob = new Blob(chunks, { type });
    if (!blob.size) {
      onFail("The recording was empty. Try again.");
      resolveDone();
      return;
    }
    const file = new File([blob], `screen-${stamp()}.${ext}`, { type, lastModified: Date.now() });
    Promise.resolve(onFinish(file))
      .catch(() => onFail("Could not add the recording. Try again."))
      .finally(resolveDone);
  };

  recorder.onerror = () => requestStop();
  stream.getVideoTracks()[0]?.addEventListener("ended", requestStop);
  recorder.start(1000);

  return {
    stopAndWait() {
      requestStop();
      return Promise.race([done, wait(4000)]);
    },
    cancel() {
      discard = true;
      requestStop();
    },
  };
}

async function frameFile(stream) {
  const video = document.createElement("video");
  video.muted = true;
  video.playsInline = true;
  video.srcObject = stream;
  try {
    await video.play();
    await waitForFrame(video);
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d").drawImage(video, 0, 0);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
    if (!blob?.size) throw new Error("empty");
    return new File([blob], `screen-${stamp()}.png`, { type: "image/png", lastModified: Date.now() });
  } finally {
    video.pause();
    video.srcObject = null;
  }
}

function waitForFrame(video) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("timeout")), 8000);
    const ready = () => {
      if (!video.videoWidth) return;
      clearTimeout(timer);
      resolve();
    };
    if (typeof video.requestVideoFrameCallback === "function") {
      video.requestVideoFrameCallback(() => setTimeout(ready, 250));
      return;
    }
    video.addEventListener("loadeddata", () => setTimeout(ready, 250), { once: true });
  });
}

async function displayStream({ audio, frameRate }) {
  const video = { frameRate: { ideal: frameRate, max: Math.max(frameRate, 30) } };
  if (!audio) return navigator.mediaDevices.getDisplayMedia({ video, audio: false });
  try {
    return await navigator.mediaDevices.getDisplayMedia({ video, audio: true });
  } catch (error) {
    if (error?.name === "NotAllowedError" || error?.name === "AbortError" || error?.name === "NotFoundError") throw error;
    return navigator.mediaDevices.getDisplayMedia({ video, audio: false });
  }
}

function recorderChoice() {
  if (typeof MediaRecorder === "undefined") return null;
  const types = [
    ["video/webm;codecs=vp8,opus", "webm"],
    ["video/webm;codecs=vp9,opus", "webm"],
    ["video/webm", "webm"],
    ["video/mp4", "mp4"],
  ];
  for (const [mime, ext] of types) {
    if (MediaRecorder.isTypeSupported(mime)) return { mime, ext };
  }
  return { mime: "", ext: "webm" };
}

function captureErrorMessage(error) {
  const name = error?.name || "";
  if (name === "NotAllowedError" || name === "AbortError" || name === "NotFoundError") return "Screen capture was cancelled.";
  if (name === "NotSupportedError" || name === "SecurityError") return "This browser cannot capture the screen from this page.";
  return "Could not capture the screen. Try again.";
}

function stopStream(stream) {
  stream?.getTracks().forEach((track) => track.stop());
}

function stamp() {
  const date = new Date();
  const part = (value, width = 2) => String(value).padStart(width, "0");
  return `${date.getFullYear()}${part(date.getMonth() + 1)}${part(date.getDate())}-${part(date.getHours())}${part(date.getMinutes())}${part(date.getSeconds())}-${part(date.getMilliseconds(), 3)}`;
}

function formatClock(total) {
  const minutes = Math.floor(total / 60);
  const secs = total % 60;
  return `${minutes}:${String(secs).padStart(2, "0")}`;
}

function wait(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}
